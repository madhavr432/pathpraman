import json,re
from pathlib import Path
from ..common import now,uid,js,sid,safe_relative,path_in
from ..models import UploadedFile,Finding,Source,OfficerDecision,FindingResponse

class OperationalRepository:
    def __init__(self,conn,root,lock): self.conn,self.root,self.lock=conn,Path(root),lock
    def rows(self,sql,args=()):
        with self.lock: return [dict(r) for r in self.conn.execute(sql,args).fetchall()]
    def one(self,sql,args=()):
        rows=self.rows(sql,args)
        if not rows: raise ValueError('record not found in requested run')
        return rows[0]
    def insert(self,table,fields):
        self.conn.execute(f'INSERT INTO {table} ({",".join(fields)}) VALUES ({",".join("?" for _ in fields)})',tuple(fields.values()))
    def get_run(self,run_id): return self.one('SELECT * FROM runs WHERE run_id=?',(run_id,))
    def list_runs(self): return self.rows('SELECT * FROM runs ORDER BY created_at DESC,run_id')
    def run_root(self,run_id):
        self.get_run(run_id); return self.root/'runs'/run_id
    def create_run(self,project_name,package_mode='Unknown',revision_label='R1',parent_run_id=None):
        if not isinstance(project_name,str) or not project_name.strip(): raise ValueError('project name required')
        if package_mode not in ('HAM','EPC','Unknown'): raise ValueError('invalid mode')
        if parent_run_id: self.get_run(parent_run_id)
        r=uid(); t=now()
        for sub in ('uploads','extracted','evidence','exports'): (self.root/'runs'/r/sub).mkdir(parents=True,exist_ok=True)
        with self.lock,self.conn: self.insert('runs',dict(run_id=r,project_name=project_name,package_mode=package_mode,revision_label=revision_label or 'R1',parent_run_id=parent_run_id,status='queued',created_at=t,updated_at=t))
        return r
    def file(self,run_id,file_id): return self.one('SELECT * FROM files WHERE run_id=? AND file_id=?',(run_id,file_id))
    def register_uploaded_files(self,run_id,files):
        self.get_run(run_id); out=[]
        with self.lock,self.conn:
            for data in files:
                f=UploadedFile.model_validate(data); rel=safe_relative(f.relative_path)
                if not rel.startswith('uploads/'): raise ValueError('file must be under uploads/')
                path_in(self.run_root(run_id),rel)
                digest=f.sha256.lower(); fid=sid('FILE',run_id,rel,digest)
                existing=self.rows('SELECT * FROM files WHERE run_id=? AND relative_path=?',(run_id,rel))
                if existing:
                    if existing[0]['sha256']!=digest: raise ValueError('same path has different content; create a new run')
                else:
                    fields=f.model_dump(exclude={'metadata'}); fields.update(relative_path=rel,sha256=digest,metadata_json=js(f.metadata),file_id=fid,run_id=run_id,created_at=now()); self.insert('files',fields)
                out.append(fid)
        return out
    def list_files(self,run_id): self.get_run(run_id); return self.rows('SELECT * FROM files WHERE run_id=? ORDER BY relative_path',(run_id,))
    def update_file_status(self,run_id,file_id,status,error_message=None):
        with self.lock,self.conn:
            self.file(run_id,file_id); self.conn.execute('UPDATE files SET ingestion_status=?,error_message=? WHERE run_id=? AND file_id=?',(status,error_message,run_id,file_id))
    def update_run_stage(self,run_id,stage,status,error_summary=None):
        if not stage: raise ValueError('stage required')
        t=now()
        with self.lock,self.conn:
            self.get_run(run_id); self.conn.execute('UPDATE runs SET current_stage=?,status=?,updated_at=?,error_summary=? WHERE run_id=?',(stage,status,t,error_summary,run_id)); self.insert('pipeline_events',dict(event_id=uid(),run_id=run_id,stage=stage,level='error' if status=='failed' else 'warning' if status=='completed_with_warnings' else 'info',message=error_summary or status,created_at=t))
    def recover_orphaned_runs(self):
        """Mark runs left in 'processing' after an unclean shutdown as failed/interrupted."""
        stale=self.rows("SELECT run_id, current_stage FROM runs WHERE status='processing'")
        recovered=[]
        for row in stale:
            self.update_run_stage(row['run_id'],'interrupted','failed',error_summary='Pipeline interrupted by previous server shutdown/restart; re-run validation to complete.')
            recovered.append(row['run_id'])
        return recovered
    def log_event(self,run_id,stage,level,message,started_at=None,ended_at=None):
        with self.lock,self.conn: self.insert('pipeline_events',dict(event_id=uid(),run_id=run_id,stage=stage,level=level,message=message,started_at=started_at,ended_at=ended_at,created_at=now()))
    def save_completeness_items(self,run_id,items):
        self.get_run(run_id); out=[]
        with self.lock,self.conn:
            for i in items:
                cat,doc,status=i['category'],i['required_document'],i['status']; fid=i.get('source_file_id'); loc=i.get('source_locator')
                if status in ('present','blank') and not (fid and loc): raise ValueError('present/blank requires file and locator')
                if status in ('stage_exempt','required_pre_approval'): raise ValueError('use officer completeness decision')
                if fid: self.file(run_id,fid)
                iid=sid('COMP',run_id,cat,doc); self.conn.execute('INSERT INTO completeness_items VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(item_id) DO UPDATE SET status=excluded.status,source_file_id=excluded.source_file_id,source_locator=excluded.source_locator,notes=excluded.notes,updated_at=excluded.updated_at',(iid,run_id,cat,doc,status,fid,loc,i.get('notes'),now())); out.append(iid)
        return out
    def review_completeness(self,run_id,item_id,reviewer,decision,note=None):
        if not reviewer.strip(): raise ValueError('reviewer required')
        with self.lock,self.conn: self.insert('completeness_decisions',dict(decision_id=uid(),run_id=run_id,item_id=item_id,decision=decision,reviewer=reviewer,note=note,created_at=now()))
    def list_completeness(self,run_id):
        with self.lock:
            self.get_run(run_id); items=self.rows('SELECT * FROM completeness_items WHERE run_id=? ORDER BY category,required_document',(run_id,)); events=self.rows('SELECT * FROM completeness_decisions WHERE run_id=? ORDER BY created_at,rowid',(run_id,)); latest={e['item_id']:e for e in events}
            for i in items:
                i['officer_decision']=latest.get(i['item_id']); i['effective_status']=i['status'] if not i['officer_decision'] or i['officer_decision']['decision']=='pending' else i['officer_decision']['decision']
            return items
    def save_extracted_records(self,run_id,records):
        out=[]
        with self.lock,self.conn:
            for r in records:
                self.file(run_id,r['file_id']); loc=r['source_locator']; output=r.get('output_path'); conf=r.get('confidence')
                if not loc: raise ValueError('locator required')
                if conf is not None and not 0<=conf<=1: raise ValueError('invalid confidence')
                if output:
                    if not output.startswith('extracted/'): raise ValueError('expected extracted/ path')
                    path_in(self.run_root(run_id),output,exists=True)
                fields=dict(run_id=run_id,file_id=r['file_id'],extractor_name=r['extractor_name'],record_type=r['record_type'],source_locator=loc,output_path=output,status=r['status'],confidence=conf,error_message=r.get('error_message')); rid=sid('EXT',fields)
                if not self.rows('SELECT record_id FROM extraction_records WHERE record_id=?',(rid,)): self.insert('extraction_records',dict(record_id=rid,created_at=now(),**fields))
                out.append(rid)
        return out
    def add_requirement(self,run_id,requirement_id,standard_title,**kwargs):
        allowed={'edition_year','clause_ref','rule_logic','units','verification_status','applicability','authoritative_source','exception_source'}
        if set(kwargs)-allowed: raise ValueError('unknown requirement fields')
        if kwargs.get('verification_status')=='verified' and not all(kwargs.get(x) for x in ('edition_year','clause_ref','authoritative_source')): raise ValueError('verified rule needs authoritative citation')
        with self.lock,self.conn: self.insert('requirements',dict(run_id=run_id,requirement_id=requirement_id,standard_title=standard_title,edition_year=kwargs.get('edition_year'),clause_ref=kwargs.get('clause_ref'),rule_logic_json=js(kwargs.get('rule_logic',{})),units=kwargs.get('units'),verification_status=kwargs.get('verification_status','unverified'),applicability=kwargs.get('applicability','unknown'),authoritative_source=kwargs.get('authoritative_source'),exception_source=kwargs.get('exception_source')))
    def validate_source(self,run_id,s):
        f=self.file(run_id,s.file_id); meta=json.loads(f['metadata_json'])
        for val,count in ((s.page_number,f['page_count']),(s.slide_number,f['slide_count'])):
            if val is not None and count is not None and val>count: raise ValueError('locator outside document')
        if s.sheet_name and 'sheets' in meta and s.sheet_name not in meta['sheets']: raise ValueError('unknown worksheet')
        if s.cell_ref and not re.fullmatch(r'[A-Za-z]{1,3}[1-9]\d*(?::[A-Za-z]{1,3}[1-9]\d*)?',s.cell_ref): raise ValueError('invalid cell')
        if s.evidence_relative_path:
            if not s.evidence_relative_path.startswith('evidence/'): raise ValueError('crop must be under evidence/')
            path_in(self.run_root(run_id),s.evidence_relative_path,exists=True)
    def save_finding(self,finding,sources):
        f=Finding.model_validate(finding); ss=[Source.model_validate(s) for s in sources]; r=f.run_id
        with self.lock,self.conn:
            self.get_run(r)
            if not ss and f.status not in ('not_evaluated','evidence_pending','needs_review'): raise ValueError('evidence required')
            for s in ss: self.validate_source(r,s)
            if len({s.source_label for s in ss})!=len(ss): raise ValueError('duplicate source labels')
            if f.status=='confirmed_document_difference' and len({(s.file_id,s.page_number,s.sheet_name,s.cell_ref,s.slide_number,s.feature_id,s.source_locator) for s in ss})<2: raise ValueError('two distinct source locations required')
            if f.status in ('confirmed_document_difference','pass','fail','exception'):
                if f.tier!='tier_1' or not ss or any(s.extraction_status!='verified' for s in ss): raise ValueError('confirmed automated result requires verified tier_1 evidence')
            if f.requirement_id:
                rule=self.one('SELECT * FROM requirements WHERE run_id=? AND requirement_id=?',(r,f.requirement_id))
                if f.code_clause_ref and f.code_clause_ref!=rule['clause_ref']: raise ValueError('clause differs from registered rule')
                f.code_clause_ref=rule['clause_ref']
                if f.status in ('pass','fail','exception') and (rule['verification_status']!='verified' or rule['applicability']!='applicable'): raise ValueError('unverified/inapplicable rule')
            elif f.status in ('pass','fail','exception') or f.code_clause_ref: raise ValueError('registered requirement needed')
            fields=f.model_dump(); fid=sid('FIND',fields,[s.model_dump() for s in sorted(ss,key=lambda s:s.source_label)])
            if not self.rows('SELECT finding_id FROM findings WHERE finding_id=?',(fid,)):
                self.insert('findings',dict(finding_id=fid,review_status='pending',created_at=now(),**fields))
                for idx,s in enumerate(ss):
                    data=s.model_dump(exclude={'bbox'})
                    if data.get('source_role') is None:
                        data['source_role']='supporting_rule' if s.source_label=='supporting_rule' else 'source_a' if idx==0 else 'source_b'
                    if not data.get('sort_order'):
                        data['sort_order']=idx
                    self.insert('finding_sources',dict(source_id=sid('SRC',fid,s.source_label),run_id=r,finding_id=fid,bbox_json=js(s.bbox) if s.bbox else None,**data))
        return fid
    def list_findings(self,run_id,severity=None,domain=None,status=None,tier=None,review_status=None):
        with self.lock:
            self.get_run(run_id); sql='SELECT * FROM findings WHERE run_id=?'; args=[run_id]
            for k,v in [('severity',severity),('domain',domain),('status',status),('tier',tier),('review_status',review_status)]:
                if v is not None: sql+=' AND '+k+'=?'; args.append(v)
            rows=self.rows(sql+" ORDER BY CASE severity WHEN 'critical' THEN 1 WHEN 'major' THEN 2 WHEN 'minor' THEN 3 ELSE 4 END,finding_id",args)
            sources=self.rows('SELECT s.*,f.relative_path AS file FROM finding_sources s JOIN files f ON f.run_id=s.run_id AND f.file_id=s.file_id WHERE s.run_id=? ORDER BY s.sort_order,s.source_label',(run_id,)); groups={}
            for s in sources:
                crop=s['evidence_relative_path']
                if crop:
                    try: path_in(self.run_root(run_id),crop,exists=True)
                    except (ValueError,OSError): s['evidence_relative_path']=None
                s.update(page=s['page_number'],sheet=s['sheet_name'],cell=s['cell_ref'],slide=s['slide_number'],ref=s['source_locator']); groups.setdefault(s['finding_id'],[]).append(s)
            result=[]
            for f in rows:
                ss=groups.get(f['finding_id'],[]); a=ss[0] if ss else None; b=ss[1] if len(ss)>1 else None
                f.update(sources=ss,source_a=a,source_b=b,value_a=a['extracted_value'] if a else None,value_b=b['extracted_value'] if b else None,evidence_crop_path=next((s['evidence_relative_path'] for s in ss if s['evidence_relative_path']),None)); f.pop('requirement_id'); result.append(FindingResponse.model_validate(f).model_dump())
            return result
    def save_officer_decision(self,run_id,finding_id,decision):
        d=OfficerDecision.model_validate(decision); did=uid(); t=now()
        with self.lock,self.conn:
            self.one('SELECT * FROM findings WHERE run_id=? AND finding_id=?',(run_id,finding_id))
            if d.decision=='confirm' and self.rows('SELECT decision_id FROM revalidation_queue WHERE run_id=? AND finding_id=?',(run_id,finding_id)): raise ValueError('confirm the new revalidated finding')
            self.insert('officer_decisions',dict(decision_id=did,run_id=run_id,finding_id=finding_id,decided_at=t,**d.model_dump())); status={'confirm':'confirmed','dismiss':'dismissed','edit_digit':'edited','needs_info':'needs_info'}[d.decision]; self.conn.execute('UPDATE findings SET review_status=? WHERE run_id=? AND finding_id=?',(status,run_id,finding_id))
            if d.decision=='edit_digit': self.insert('revalidation_queue',dict(decision_id=did,run_id=run_id,finding_id=finding_id,status='pending',updated_at=t))
        return did
    def list_decisions(self,run_id): return self.rows('SELECT * FROM officer_decisions WHERE run_id=? ORDER BY decided_at,rowid',(run_id,))
    def list_revalidation(self,run_id): return self.rows('SELECT q.*,d.edited_value FROM revalidation_queue q JOIN officer_decisions d ON q.decision_id=d.decision_id WHERE q.run_id=? ORDER BY q.updated_at',(run_id,))
    def set_revalidation_status(self,run_id,decision_id,status,result_finding_id=None,note=None):
        with self.lock,self.conn:
            q=self.one('SELECT * FROM revalidation_queue WHERE run_id=? AND decision_id=?',(run_id,decision_id)); allowed={'pending':('running','failed'),'running':('completed','failed'),'failed':('running',),'completed':()}
            if status not in allowed[q['status']]: raise ValueError('invalid queue transition')
            if status=='completed':
                if not result_finding_id or result_finding_id==q['finding_id']: raise ValueError('new revalidated finding required')
                self.one('SELECT * FROM findings WHERE run_id=? AND finding_id=?',(run_id,result_finding_id))
            elif result_finding_id: raise ValueError('unexpected result ID')
            self.conn.execute('UPDATE revalidation_queue SET status=?,result_finding_id=?,note=?,updated_at=? WHERE run_id=? AND decision_id=?',(status,result_finding_id,note,now(),run_id,decision_id))
    def add_judgement_item(self,run_id,item_id,title,source_ref=None,category='general'):
        with self.lock,self.conn: self.conn.execute('INSERT INTO judgement_items(run_id,item_id,category,title,source_ref) VALUES (?,?,?,?,?) ON CONFLICT(run_id,item_id) DO NOTHING',(run_id,item_id,category or 'general',title,source_ref))
    def review_judgement(self,run_id,item_id,reviewer,decision,note=None):
        if not reviewer.strip(): raise ValueError('reviewer required')
        with self.lock,self.conn: self.insert('judgement_events',dict(event_id=uid(),run_id=run_id,item_id=item_id,decision=decision,reviewer=reviewer,note=note,created_at=now()))
    def list_judgement(self,run_id):
        items=self.rows('SELECT * FROM judgement_items WHERE run_id=? ORDER BY item_id',(run_id,)); events=self.rows('SELECT * FROM judgement_events WHERE run_id=? ORDER BY created_at,rowid',(run_id,)); latest={e['item_id']:e for e in events}
        for i in items: i['officer_decision']=latest.get(i['item_id'])
        return items
    def link_prior_finding(self,run_id,finding_id,prior_run_id,prior_finding_id,reviewer,note):
        with self.lock,self.conn:
            a,b=self.get_run(run_id),self.get_run(prior_run_id)
            if (a['project_name'],a['package_mode'])!=(b['project_name'],b['package_mode']) or b['created_at']>=a['created_at'] or not reviewer.strip() or not note.strip(): raise ValueError('invalid revision link')
            self.conn.execute('INSERT INTO revision_links VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING',(run_id,finding_id,prior_run_id,prior_finding_id,reviewer,note,now()))
    def get_run_summary(self,run_id):
        with self.lock:
            run=self.get_run(run_id); fs=self.list_files(run_id); cs=self.list_completeness(run_id); counts={s:0 for s in ('critical','major','minor','advisory')}
            for row in self.rows('SELECT severity,COUNT(*) AS n FROM findings WHERE run_id=? GROUP BY severity',(run_id,)): counts[row['severity']]=row['n']
            return dict(run=run,file_count=len(fs),missing_blank_count=sum(c['effective_status'] in ('missing','blank') for c in cs),findings_by_severity=counts,pipeline_events=self.rows('SELECT * FROM pipeline_events WHERE run_id=? ORDER BY created_at,rowid',(run_id,)))
    def export_findings_json(self,run_id):
        with self.lock: return dict(run=self.get_run(run_id),findings=self.list_findings(run_id),officer_decisions=self.list_decisions(run_id),completeness=self.list_completeness(run_id),judgement_checklist=self.list_judgement(run_id),revalidation_queue=self.list_revalidation(run_id),revision_links=self.rows('SELECT * FROM revision_links WHERE run_id=? ORDER BY created_at',(run_id,)))
    def create_chat_session(self,run_id=None,title='Officer Review Chat',language='en'):
        if language not in ('en','hi'): raise ValueError('unsupported chat language')
        if run_id is not None: self.get_run(run_id); scope='review'
        else: scope='home'
        clean_title=(title or '').strip()[:200] or ('Review Assistant' if scope=='review' else 'Home Standards Assistant')
        sess_id=sid('CHAT',scope,run_id or 'global',uid()); t=now()
        with self.lock,self.conn:
            self.insert('chat_sessions',dict(session_id=sess_id,run_id=run_id,scope_type=scope,title=clean_title,language=language,created_at=t,updated_at=t))
        return sess_id
    def get_chat_session(self,session_id):
        return self.one('SELECT * FROM chat_sessions WHERE session_id=?',(session_id,))
    def list_chat_sessions(self,run_id=None,scope_type=None):
        if scope_type is not None and scope_type not in ('home','review'): raise ValueError('invalid chat scope_type')
        if run_id is not None:
            self.get_run(run_id)
            return self.rows('SELECT * FROM chat_sessions WHERE run_id=? ORDER BY updated_at DESC,rowid DESC',(run_id,))
        if scope_type=='home':
            return self.rows("SELECT * FROM chat_sessions WHERE scope_type='home' AND run_id IS NULL ORDER BY updated_at DESC,rowid DESC")
        if scope_type=='review':
            return self.rows("SELECT * FROM chat_sessions WHERE scope_type='review' ORDER BY updated_at DESC,rowid DESC")
        return self.rows('SELECT * FROM chat_sessions ORDER BY updated_at DESC,rowid DESC')
    def add_chat_message(self,session_id,role,content,*,citations=None,mode='grounded_llm',llm_status='not_used'):
        if role not in ('user','assistant'): raise ValueError('invalid chat role')
        if not isinstance(content,str) or not content.strip(): raise ValueError('chat message content required')
        t=now(); mid=sid('MSG',session_id,uid())
        with self.lock,self.conn:
            sess=self.get_chat_session(session_id)
            self.insert('chat_messages',dict(message_id=mid,session_id=session_id,run_id=sess['run_id'],role=role,content=content.strip(),citations_json=js(list(citations or [])),mode=mode or 'grounded_llm',llm_status=llm_status or 'not_used',created_at=t))
            self.conn.execute('UPDATE chat_sessions SET updated_at=? WHERE session_id=?',(t,session_id))
        return mid
    def list_chat_messages(self,session_id,*,limit=100):
        with self.lock:
            self.get_chat_session(session_id)
            cap=max(1,min(int(limit),500))
            items=self.rows('SELECT * FROM chat_messages WHERE session_id=? ORDER BY created_at ASC,rowid ASC LIMIT ?',(session_id,cap))
            for item in items:
                try: item['citations']=json.loads(item.get('citations_json') or '[]')
                except Exception: item['citations']=[]
            return items
    def index_standard_document(self,body,standard_title,edition,sha256,pages_texts):
        if body not in ('IRC','MoRTH','NHAI','Other'): raise ValueError('invalid standard body')
        if not isinstance(standard_title,str) or not standard_title.strip(): raise ValueError('standard_title required')
        if not isinstance(edition,str) or not edition.strip(): raise ValueError('edition required')
        digest=str(sha256 or '').strip().lower()
        if not re.fullmatch(r'[a-f0-9]{64}',digest): raise ValueError('valid sha256 required')
        doc_id=sid('STD',body,digest); t=now(); chunks_inserted=0
        with self.lock,self.conn:
            existing=self.rows('SELECT * FROM standard_documents WHERE sha256=?',(digest,))
            if existing:
                old_id=existing[0]['doc_id']
                cnt=self.rows('SELECT COUNT(*) AS n FROM standard_doc_chunks WHERE doc_id=?',(old_id,))[0]['n']
                return dict(doc_id=old_id,status='existing',chunk_count=cnt)
            self.insert('standard_documents',dict(doc_id=doc_id,body=body,standard_title=standard_title.strip(),edition=edition.strip(),sha256=digest,page_count=len(pages_texts),created_at=t))
            for page_no,text in enumerate(pages_texts,1):
                clean=' '.join(str(text or '').split())
                if not clean: continue
                for idx in range(0,len(clean),1200):
                    snippet=clean[idx:idx+1200]
                    cid=sid('SCHK',doc_id,page_no,idx)
                    self.insert('standard_doc_chunks',dict(chunk_id=cid,doc_id=doc_id,page_number=page_no,locator=f"{standard_title.strip()} ({edition.strip()}): page {page_no}",text=snippet,created_at=t))
                    chunks_inserted+=1
        return dict(doc_id=doc_id,status='indexed',chunk_count=chunks_inserted)
    def search_standard_documents(self,query,*,body=None,top_k=5):
        if not isinstance(query,str) or not query.strip(): return []
        stop={'a','according','about','an','and','are','as','at','be','between','by','can','describe','detail','details','do','does','explain','for','from','give','how','in','is','it','me','mean','means','mention','of','on','or','per','please','provision','provisions','regarding','requirement','requirements','say','says','specify','specifies','state','states','tell','that','the','this','to','under','was','were','what','when','where','which','who','why','with'}
        raw=list(dict.fromkeys(re.findall(r'[^\W_]+',query.casefold())))
        words=[w for w in raw if w not in stop and (len(w)>=2 or w.isdigit())][:32]
        if not words: words=raw[:32]
        if not words: return []
        cap=max(1,min(int(top_k),20))
        def run_fts(expr,lim):
            sql='SELECT c.chunk_id,c.doc_id,c.page_number,c.locator,c.text,d.body,d.standard_title,d.edition,bm25(standard_doc_chunks_fts) AS rank FROM standard_doc_chunks_fts f JOIN standard_doc_chunks c ON c.id=f.rowid JOIN standard_documents d ON d.doc_id=c.doc_id WHERE standard_doc_chunks_fts MATCH ?'
            args=[expr]
            if body is not None:
                sql+=' AND d.body=?'; args.append(body)
            sql+=' ORDER BY rank,c.id LIMIT ?'; args.append(lim)
            return self.rows(sql,args)
        hits=[]; seen=set()
        def add_rows(rows):
            for row in rows:
                if row['chunk_id'] not in seen:
                    seen.add(row['chunk_id']); hits.append(row)
                    if len(hits)>=cap: return True
            return False
        # Prioritize numeric/clause codes and short technical acronyms alongside longest domain nouns.
        generic={'specifications','specification','standard','standards','manual','guidelines','guideline','revision','code','practice','highways','highway','road','roads','works','section','clause','minimum','maximum','irc','sp','morth','nhai'}
        priority=sorted(words,key=lambda w:(1 if w in generic else 0,0 if any(ch.isdigit() for ch in w) else 1,0 if len(w)<=5 else 1,-len(w),words.index(w)))
        for k in (5,4,3,2):
            if len(priority)>=k and len(hits)<cap:
                if add_rows(run_fts(' AND '.join(f'"{w}"' for w in priority[:k]),cap)): break
        if len(hits)<cap:
            fallback_words=[w for w in words if w not in generic] or words
            add_rows(run_fts(' OR '.join(f'"{w}"' for w in fallback_words),cap*2))
        return hits[:cap]

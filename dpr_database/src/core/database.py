"""Local database layer. No OCR, engineering validation or network calls."""
from __future__ import annotations
import hashlib
import json
import math
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent


def now():
    return datetime.now(timezone.utc).isoformat()


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def stable_id(prefix, *parts):
    return prefix + '-' + hashlib.sha256(json_text(parts).encode()).hexdigest()[:24]


def required(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name} must be nonempty text')
    return value


def number(value, name):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'{name} must be finite numeric data')
    return value


def confidence(value):
    value = number(value, 'confidence')
    if value is not None and not 0 <= value <= 1:
        raise ValueError('confidence must be between 0 and 1')
    return value


def chainage_metres(value):
    """Parse explicit km+metres notation, e.g. 116+670. No basis conversion."""
    match = re.fullmatch(r'\s*(?:KM\s*)?(\d+)\s*\+\s*(\d{1,3}(?:\.\d+)?)\s*', str(value), re.I)
    if not match or float(match[2]) >= 1000:
        raise ValueError('Expected km+metres chainage, e.g. 116+670')
    return int(match[1])*1000 + float(match[2])


class DPRDatabase:
    """Single owning process, serialized writes. Workers send results to this owner."""
    def __init__(self, directory='data', engine='duckdb'):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.engine = engine
        if engine == 'duckdb':
            try:
                import duckdb
            except ImportError as exc:
                raise RuntimeError('Install duckdb or explicitly select engine="sqlite"') from exc
            self.data = duckdb.connect(str(self.directory/'canonical.duckdb'))
        elif engine == 'sqlite':
            self.data = sqlite3.connect(self.directory/'canonical.sqlite3', check_same_thread=False, timeout=15)
            self.data.execute('PRAGMA foreign_keys=ON')
            self.data.execute('PRAGMA journal_mode=WAL')
        else:
            raise ValueError('engine must be duckdb or sqlite')
        self.state = sqlite3.connect(self.directory/'workflow.sqlite3', check_same_thread=False, timeout=15)
        self.state.execute('PRAGMA foreign_keys=ON')
        self.state.execute('PRAGMA journal_mode=WAL')
        if engine == 'duckdb': self.data.execute('BEGIN TRANSACTION')
        try:
            for stmt in (ROOT/'schema.sql').read_text(encoding='utf-8').split(';'):
                if stmt.strip(): self.data.execute(stmt)
            self.data.commit()
        except Exception:
            self.data.rollback()
            raise
        self.state.executescript((ROOT/'state.sql').read_text(encoding='utf-8'))
        self.state.commit()

    def __enter__(self): return self
    def __exit__(self, *args): self.close()
    def close(self):
        with self.lock:
            self.data.close(); self.state.close()

    def _rows(self, conn, sql, params=()):
        with self.lock:
            cursor = conn.execute(sql, params)
            names = [x[0] for x in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]

    def _write(self, conn, sql, params=()):
        with self.lock:
            try:
                if conn is self.data and self.engine == 'duckdb': conn.execute('BEGIN TRANSACTION')
                conn.execute(sql, params)
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def _insert(self, table, fields):
        # Table and field names are internal constants, all user values parameterized.
        self._write(self.data, f'INSERT INTO {table} ({",".join(fields)}) VALUES ({",".join("?" for _ in fields)})', tuple(fields.values()))

    def _run(self, run_id):
        if not self._rows(self.state, 'SELECT run_id FROM runs WHERE run_id=?', (run_id,)):
            raise ValueError('Unknown run_id')

    def _get(self, table, key, run_id, value):
        rows = self._rows(self.data, f'SELECT * FROM {table} WHERE run_id=? AND {key}=?', (run_id,value))
        if not rows: raise ValueError(f'Unknown {key} in this run: {value}')
        return rows[0]

    def create_run(self, project_name, contract_mode='Unknown'):
        run_id = str(uuid.uuid4())
        self._write(self.state, 'INSERT INTO runs VALUES (?,?,?,?,?)', (run_id,required(project_name,'project_name'),contract_mode,'pending',now()))
        return run_id

    def set_run_status(self, run_id, status):
        self._run(run_id)
        if status not in ('pending','running','completed','partial','failed'): raise ValueError('Invalid status')
        self._write(self.state, 'UPDATE runs SET status=? WHERE run_id=?', (status,run_id))

    def set_task(self, run_id, task_id, agent, status, error=None):
        self._run(run_id)
        if status not in ('pending','running','completed','failed','skipped'): raise ValueError('Invalid task status')
        self._write(self.state, 'INSERT INTO tasks VALUES (?,?,?,?,?,?) ON CONFLICT(run_id,task_id) DO UPDATE SET agent=excluded.agent,status=excluded.status,error=excluded.error,updated_at=excluded.updated_at', (run_id,task_id,agent,status,error,now()))

    def add_document(self, run_id, *, relative_path, sha256, size_bytes, format, category=None, revision=None, page_count=None, status='discovered', metadata=None):
        self._run(run_id)
        p = required(relative_path,'relative_path').replace('\\','/')
        if p.startswith('/') or ':' in p or '..' in p.split('/') or not p.split('/')[-1]: raise ValueError('Use a safe relative document path')
        if not re.fullmatch(r'[0-9a-fA-F]{64}',sha256): raise ValueError('Expected SHA-256 hex digest')
        if type(size_bytes) is not int or size_bytes < 0: raise ValueError('Invalid file size')
        if page_count is not None and (type(page_count) is not int or page_count < 1): raise ValueError('Invalid page_count')
        doc_id = stable_id('DOC',p,sha256.lower())
        fields = dict(run_id=run_id,document_id=doc_id,filename=p.split('/')[-1],relative_path=p,sha256=sha256.lower(),format=format.lower(),category=category,revision=revision,page_count=page_count,size_bytes=size_bytes,status=status,metadata_json=json_text(metadata or {}))
        with self.lock:
            if not self._rows(self.data,'SELECT document_id FROM documents WHERE run_id=? AND document_id=?',(run_id,doc_id)):
                self._insert('documents',fields)
        return doc_id

    def add_evidence(self, run_id, document_id, *, page=None, sheet=None, cell=None, slide=None, ref=None, bbox=None, crop_path=None, excerpt=None, extraction_method='native', extraction_status='unverified', confidence_score=None):
        doc=self._get('documents','document_id',run_id,document_id)
        meta=json.loads(doc['metadata_json'])
        if page is not None and (type(page) is not int or page < 1 or (doc['page_count'] is not None and page>doc['page_count'])): raise ValueError('Invalid evidence page')
        if cell and not sheet: raise ValueError('Cell requires sheet')
        if sheet and meta.get('sheets') is not None and sheet not in meta['sheets']: raise ValueError('Unknown worksheet')
        if cell and not re.fullmatch(r'[A-Za-z]{1,3}[1-9]\d*(?::[A-Za-z]{1,3}[1-9]\d*)?',cell): raise ValueError('Invalid cell/range')
        if slide is not None and (type(slide) is not int or slide<1 or (meta.get('slide_count') is not None and slide>meta['slide_count'])): raise ValueError('Invalid slide')
        if not any([page,sheet,slide,ref]): raise ValueError('Evidence needs a source location')
        if bbox is not None:
            if len(bbox)!=4: raise ValueError('bbox requires four coordinates')
            for v in bbox: number(v,'bbox')
            if not bbox[0]<bbox[2] or not bbox[1]<bbox[3]: raise ValueError('Invalid bbox')
        if crop_path:
            crop=Path(crop_path)
            if crop.is_absolute() or ':' in crop_path or '..' in crop_path.replace('\\','/').split('/'): raise ValueError('Crop path must be relative')
        fields=dict(run_id=run_id,document_id=document_id,page=page,sheet=sheet,cell=cell,slide=slide,ref=ref,bbox_json=json_text(bbox) if bbox is not None else None,crop_path=crop_path,excerpt=excerpt,extraction_method=extraction_method,extraction_status=extraction_status,confidence=confidence(confidence_score))
        evidence_id=stable_id('EV',fields)
        with self.lock:
            if not self._rows(self.data,'SELECT evidence_id FROM evidence WHERE run_id=? AND evidence_id=?',(run_id,evidence_id)):
                self._insert('evidence',dict(evidence_id=evidence_id,**fields))
        return evidence_id

    def add_record(self, run_id, *, domain, parameter, evidence_id, asset_id=None, raw_value=None, normalized_value=None, unit=None, numeric_value=None, chainage_basis='Unknown', alignment_id=None, start_m=None, end_m=None, revision=None, attributes=None):
        self._get('evidence','evidence_id',run_id,evidence_id)
        start_m=number(start_m,'start_m'); end_m=number(end_m,'end_m')
        if start_m is not None and start_m<0: raise ValueError('Negative chainage')
        fields=dict(run_id=run_id,domain=required(domain,'domain'),asset_id=asset_id,parameter=required(parameter,'parameter'),raw_value=None if raw_value is None else str(raw_value),normalized_value=None if normalized_value is None else str(normalized_value),unit=unit,numeric_value=number(numeric_value,'numeric_value'),chainage_basis=chainage_basis,alignment_id=alignment_id,start_m=start_m,end_m=end_m,revision=revision,evidence_id=evidence_id,attributes_json=json_text(attributes or {}))
        record_id=stable_id('REC',fields)
        with self.lock:
            if not self._rows(self.data,'SELECT record_id FROM records WHERE run_id=? AND record_id=?',(run_id,record_id)):
                self._insert('records',dict(record_id=record_id,**fields))
        return record_id

    def add_requirement(self, run_id, *, requirement_id, standard_title, edition_year=None, clause_ref=None, rule_logic=None, units=None, applicability='Unknown', verification_status='Unverified', authoritative_source=None, exception_source=None):
        self._run(run_id)
        if verification_status=='Verified' and not all([clause_ref,edition_year,authoritative_source]): raise ValueError('Verified requirements need edition, clause, source')
        self._insert('requirements',dict(run_id=run_id,requirement_id=requirement_id,standard_title=standard_title,edition_year=edition_year,clause_ref=clause_ref,rule_logic_json=json_text(rule_logic or {}),units=units,applicability=applicability,verification_status=verification_status,authoritative_source=authoritative_source,exception_source=exception_source))

    def set_completeness(self, run_id, category, status, evidence_id=None, notes=None):
        self._run(run_id)
        if status not in ('Present','Likely missing','Blank','Unreadable','Uncertain','Not applicable'): raise ValueError('Invalid completeness status')
        if status in ('Present','Blank') and not evidence_id: raise ValueError('Source evidence required')
        if evidence_id: self._get('evidence','evidence_id',run_id,evidence_id)
        self._write(self.data,'INSERT INTO completeness VALUES (?,?,?,?,?) ON CONFLICT(run_id,category) DO UPDATE SET status=excluded.status,evidence_id=excluded.evidence_id,notes=excluded.notes',(run_id,category,status,evidence_id,notes))

    def add_finding(self, run_id, *, domain,severity,status,title,rule_or_method,suggested_action,source_a_id=None,source_b_id=None,value_a=None,value_b=None,requirement_id=None,code_clause_ref=None,applicability_assumptions=None,extraction_status='unverified',confidence_score=None,tier=1):
        self._run(run_id)
        if tier not in (1,2,3): raise ValueError('Invalid tier')
        if status not in ('Potential discrepancy','Confirmed document difference','Needs review','Extraction uncertain','Evidence pending','Not evaluated','No issue detected','Pass','Fail','Exception'): raise ValueError('Invalid finding status')
        refs=[self._get('evidence','evidence_id',run_id,e) for e in (source_a_id,source_b_id) if e]
        if not refs and status not in ('Evidence pending','Not evaluated','Needs review'): raise ValueError('Source evidence required')
        if status=='Confirmed document difference' and (not source_a_id or not source_b_id or source_a_id==source_b_id): raise ValueError('Confirmed differences require two distinct sources')
        if tier!=1 and status in ('Confirmed document difference','Pass','Fail'): raise ValueError('Visual/manual findings require officer review before confirmation')
        if status in ('Confirmed document difference','Pass','Fail') and any(e['extraction_status']!='verified' for e in refs): raise ValueError('Confirmed checks need verified extraction status')
        if requirement_id:
            rule=self._get('requirements','requirement_id',run_id,requirement_id)
            if status in ('Pass','Fail','Exception') and (rule['verification_status']!='Verified' or rule['applicability']!='Applicable'): raise ValueError('Requirement not verified/applicable')
            if code_clause_ref and code_clause_ref!=rule['clause_ref']: raise ValueError('Clause differs from registry')
            code_clause_ref=rule['clause_ref']
        elif status in ('Pass','Fail','Exception') or code_clause_ref:
            raise ValueError('Standards checks/citations require a registered requirement')
        fields=dict(run_id=run_id,domain=required(domain,'domain'),severity=severity,status=status,title=required(title,'title'),source_a_id=source_a_id,source_b_id=source_b_id,value_a=None if value_a is None else str(value_a),value_b=None if value_b is None else str(value_b),requirement_id=requirement_id,code_clause_ref=code_clause_ref,rule_or_method=required(rule_or_method,'rule_or_method'),applicability_assumptions=applicability_assumptions,extraction_status=extraction_status,confidence=confidence(confidence_score),suggested_action=required(suggested_action,'suggested_action'),tier=tier)
        finding_id=stable_id('FIND',fields)
        with self.lock:
            if not self._rows(self.data,'SELECT finding_id FROM findings WHERE run_id=? AND finding_id=?',(run_id,finding_id)):
                self._insert('findings',dict(finding_id=finding_id,created_at=now(),**fields))
        return finding_id

    def review_finding(self, run_id, finding_id, reviewer, decision, note=None, corrected_value=None):
        self._get('findings','finding_id',run_id,finding_id)
        if decision not in ('Confirmed','Dismissed','Clarification required','Revision requested','Resolved','Pending'): raise ValueError('Invalid review decision')
        with self.lock:
            if corrected_value is not None:
                if decision != 'Clarification required': raise ValueError('Correction requires clarification')
                return self.queue_correction(run_id,finding_id,reviewer,corrected_value,note)
            if decision in ('Confirmed','Resolved') and any(q['finding_id']==finding_id for q in self.list_revalidation(run_id) ):
                raise ValueError('Confirm the new revalidated finding, not the original corrected finding')
            self._write(self.state,'INSERT INTO review_events(run_id,finding_id,reviewer,decision,note,corrected_value,created_at) VALUES (?,?,?,?,?,?,?)',(run_id,finding_id,required(reviewer,'reviewer'),decision,note,corrected_value,now()))

    def overlap_pairs(self, run_id, parameter):
        """Candidate pairs only: same known basis, alignment, revision and unit. No cross-basis mapping."""
        return self._rows(self.data, '''SELECT a.record_id AS record_a,b.record_id AS record_b,
          a.normalized_value AS value_a,b.normalized_value AS value_b,
          a.evidence_id AS source_a_id,b.evidence_id AS source_b_id,
          a.start_m AS start_a,a.end_m AS end_a,b.start_m AS start_b,b.end_m AS end_b
          FROM records a JOIN records b ON a.run_id=b.run_id AND a.record_id<b.record_id
          AND a.parameter=b.parameter AND a.chainage_basis=b.chainage_basis AND a.alignment_id=b.alignment_id
          AND a.revision=b.revision AND a.unit=b.unit
          AND a.start_m<b.end_m AND b.start_m<a.end_m
          JOIN evidence ea ON ea.run_id=a.run_id AND ea.evidence_id=a.evidence_id
          JOIN evidence eb ON eb.run_id=b.run_id AND eb.evidence_id=b.evidence_id
          WHERE a.run_id=? AND a.parameter=? AND a.chainage_basis IN ('Existing','Design','Reverse')
          AND ea.document_id<>eb.document_id''',(run_id,parameter))

    def list_documents(self, run_id): return self._rows(self.data,'SELECT * FROM documents WHERE run_id=? ORDER BY relative_path',(run_id,))
    def list_records(self, run_id): return self._rows(self.data,'SELECT * FROM records WHERE run_id=? ORDER BY record_id',(run_id,))
    def list_tasks(self, run_id): return self._rows(self.state,'SELECT * FROM tasks WHERE run_id=? ORDER BY task_id',(run_id,))
    def list_completeness(self, run_id): return self._rows(self.data,'SELECT * FROM completeness WHERE run_id=? ORDER BY category',(run_id,))

    def list_findings(self, run_id, severity=None, domain=None):
        sql='SELECT * FROM findings WHERE run_id=?'; args=[run_id]
        for col,val in [('severity',severity),('domain',domain)]:
            if val is not None: sql+=f' AND {col}=?'; args.append(val)
        sql+=" ORDER BY CASE severity WHEN 'Critical' THEN 1 WHEN 'Major' THEN 2 WHEN 'Minor' THEN 3 ELSE 4 END,finding_id"
        rows=self._rows(self.data,sql,args)
        events=self._rows(self.state,'SELECT * FROM review_events WHERE run_id=? ORDER BY event_id',(run_id,))
        latest={e['finding_id']:e for e in events}
        for row in rows:
            for side in ('a','b'):
                eid=row['source_'+side+'_id']
                ev=self._get('evidence','evidence_id',run_id,eid) if eid else None
                if ev: ev['file']=self._get('documents','document_id',run_id,ev['document_id'])['relative_path']
                row['source_'+side]=ev
            review=latest.get(row['finding_id'])
            row['review_status']=review['decision'] if review else 'Pending Officer Review'
            row['latest_review']=review
        return rows

    def export_json(self, run_id, path):
        self._run(run_id)
        payload={'run':self._rows(self.state,'SELECT * FROM runs WHERE run_id=?',(run_id,))[0], 'documents':self.list_documents(run_id),'completeness':self.list_completeness(run_id),'findings':self.list_findings(run_id),'tasks':self.list_tasks(run_id),'review_history':self._rows(self.state,'SELECT * FROM review_events WHERE run_id=? ORDER BY event_id',(run_id,))}
        path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(payload,indent=2,ensure_ascii=False),encoding='utf-8')
        return path

    def get_run(self, run_id):
        self._run(run_id)
        return self._rows(self.state,'SELECT * FROM runs WHERE run_id=?',(run_id,))[0]

    def list_runs(self):
        return self._rows(self.state,'SELECT * FROM runs ORDER BY created_at DESC')

    def set_telemetry(self, run_id, *, stage, completed_units=None, total_units=None,
                      ram_mb=None, vram_mb=None, model=None):
        self._run(run_id)
        for val in (completed_units,total_units):
            if val is not None and (type(val) is not int or val<0):
                raise ValueError('Invalid progress count')
        if completed_units is not None and total_units is not None and completed_units>total_units:
            raise ValueError('Completed count exceeds total')
        for val in (ram_mb,vram_mb):
            if val is not None and number(val,'memory')<0:
                raise ValueError('Negative memory')
        self._write(self.state,'''INSERT INTO run_telemetry VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(run_id) DO UPDATE SET stage=excluded.stage,completed_units=excluded.completed_units,
            total_units=excluded.total_units,ram_mb=excluded.ram_mb,vram_mb=excluded.vram_mb,
            model=excluded.model,updated_at=excluded.updated_at''',
            (run_id,required(stage,'stage'),completed_units,total_units,ram_mb,vram_mb,model,now()))

    def get_status(self, run_id):
        with self.lock:
            run=self.get_run(run_id)
            telemetry=self._rows(self.state,'SELECT * FROM run_telemetry WHERE run_id=?',(run_id,))
            return {'run':run,'tasks':self.list_tasks(run_id),'telemetry':telemetry[0] if telemetry else None}

    def review_completeness(self, run_id, category, reviewer, decision, note=None):
        if decision not in ('required_pre_approval','stage_exempt','pending'):
            raise ValueError('Invalid completeness decision')
        with self.lock:
            self._get('completeness','category',run_id,category)
            self._write(self.state,'''INSERT INTO completeness_events
                (run_id,category,reviewer,decision,note,created_at) VALUES (?,?,?,?,?,?)''',
                (run_id,category,required(reviewer,'reviewer'),decision,note,now()))

    def completeness_review(self, run_id):
        with self.lock:
            self._run(run_id)
            rows=self.list_completeness(run_id)
            events=self._rows(self.state,'SELECT * FROM completeness_events WHERE run_id=? ORDER BY event_id',(run_id,))
            latest={e['category']:e for e in events}
            for row in rows:
                row['officer_decision']=latest.get(row['category'])
            return rows

    def add_judgement_item(self, run_id, item_id, title, source_ref=None):
        self._run(run_id)
        self._write(self.state,'''INSERT INTO judgement_items VALUES (?,?,?,?)
            ON CONFLICT(run_id,item_id) DO NOTHING''',
            (run_id,required(item_id,'item_id'),required(title,'title'),source_ref))

    def review_judgement(self, run_id, item_id, reviewer, decision, note=None):
        if decision not in ('pending','reviewed','needs_info','not_applicable'):
            raise ValueError('Invalid judgement decision')
        self._write(self.state,'''INSERT INTO judgement_events
            (run_id,item_id,reviewer,decision,note,created_at) VALUES (?,?,?,?,?,?)''',
            (run_id,item_id,required(reviewer,'reviewer'),decision,note,now()))

    def list_judgement(self, run_id):
        with self.lock:
            self._run(run_id)
            items=self._rows(self.state,'SELECT * FROM judgement_items WHERE run_id=? ORDER BY item_id',(run_id,))
            events=self._rows(self.state,'SELECT * FROM judgement_events WHERE run_id=? ORDER BY event_id',(run_id,))
            latest={e['item_id']:e for e in events}
            for item in items: item['officer_decision']=latest.get(item['item_id'])
            return items

    def queue_correction(self, run_id, finding_id, reviewer, corrected_value, note=None):
        with self.lock:
            self._get('findings','finding_id',run_id,finding_id)
            value=required(str(corrected_value) if corrected_value is not None else '', 'corrected_value')
            reviewer=required(reviewer,'reviewer')
            try:
                cursor=self.state.execute('''INSERT INTO review_events
                    (run_id,finding_id,reviewer,decision,note,corrected_value,created_at)
                    VALUES (?,?,?,?,?,?,?)''',(run_id,finding_id,reviewer,'Clarification required',note,value,now()))
                event_id=cursor.lastrowid
                self.state.execute('INSERT INTO revalidation_queue VALUES (?,?,?,?,?,?,?)',
                    (event_id,run_id,finding_id,'pending',None,None,now()))
                self.state.commit()
                return event_id
            except Exception:
                self.state.rollback()
                raise

    def list_revalidation(self, run_id, status=None):
        self._run(run_id)
        sql='''SELECT q.*,e.corrected_value,e.reviewer FROM revalidation_queue q
               JOIN review_events e ON e.event_id=q.event_id WHERE q.run_id=?'''
        args=[run_id]
        if status is not None: sql+=' AND q.status=?'; args.append(status)
        return self._rows(self.state,sql+' ORDER BY q.event_id',args)

    def set_revalidation_status(self, run_id, event_id, status, *, result_finding_id=None, note=None):
        if status not in ('running','completed','failed'):
            raise ValueError('Invalid revalidation status')
        with self.lock:
            rows=self._rows(self.state,'SELECT * FROM revalidation_queue WHERE run_id=? AND event_id=?',(run_id,event_id))
            if not rows: raise ValueError('Unknown correction in this run')
            current=rows[0]
            allowed={'pending':('running','failed'),'running':('completed','failed'),'failed':('running',),'completed':()}
            if status not in allowed[current['status']]: raise ValueError('Invalid transition')
            if status=='completed':
                if not result_finding_id or result_finding_id==current['finding_id']:
                    raise ValueError('A new revalidated finding is required')
                self._get('findings','finding_id',run_id,result_finding_id)
            elif result_finding_id: raise ValueError('Result allowed only on completion')
            self._write(self.state,'''UPDATE revalidation_queue SET status=?,result_finding_id=?,note=?,updated_at=?
                WHERE run_id=? AND event_id=?''',(status,result_finding_id,note,now(),run_id,event_id))

    def link_prior_finding(self, run_id, finding_id, prior_run_id, prior_finding_id, reviewer, note):
        """Explicit officer-confirmed issue correspondence. Does not inherit a decision."""
        with self.lock:
            run=self.get_run(run_id)
            prior=self.get_run(prior_run_id)
            if run_id==prior_run_id or prior['created_at']>=run['created_at']:
                raise ValueError('Prior run must precede current run')
            if (run['project_name'],run['contract_mode'])!=(prior['project_name'],prior['contract_mode']):
                raise ValueError('Project or contract differs')
            self._get('findings','finding_id',run_id,finding_id)
            self._get('findings','finding_id',prior_run_id,prior_finding_id)
            self._write(self.state,'''INSERT INTO revision_links
                (run_id,finding_id,prior_run_id,prior_finding_id,reviewer,note,created_at)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(run_id,finding_id,prior_run_id,prior_finding_id) DO NOTHING''',
                (run_id,finding_id,prior_run_id,prior_finding_id,required(reviewer,'reviewer'),required(note,'note'),now()))

    def list_revision_links(self, run_id):
        self._run(run_id)
        return self._rows(self.state,'''SELECT l.*,
            (SELECT e.decision FROM review_events e WHERE e.run_id=l.prior_run_id
                AND e.finding_id=l.prior_finding_id ORDER BY event_id DESC LIMIT 1) AS prior_decision
            FROM revision_links l WHERE l.run_id=? ORDER BY l.link_id''',(run_id,))

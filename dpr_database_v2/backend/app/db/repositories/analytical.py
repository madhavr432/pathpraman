import math
from ..common import js,sid,now

TABLES={
 'schedule_rows':('schedule_name','row_key','chainage_start','chainage_end','length_m','item_code','chainage_basis','alignment_id','revision'),
 'tcs_rows':('tcs_id','chainage','road_element','width_m','side','chainage_basis','alignment_id','revision'),
 'cost_rows':('sheet_name','row_ref','item_code','description','quantity','rate','amount','formula_status'),
 'curve_rows':('curve_type','chainage','radius_m','design_speed_kmph','chainage_basis','alignment_id','revision'),
 'kmz_features':('feature_id','geometry_type','length_m','start_coord','end_coord','properties_json'),
}
NUMERIC={'chainage_start','chainage_end','length_m','chainage','width_m','quantity','rate','amount','radius_m','design_speed_kmph'}
BASIS={'Existing','Design','Reverse','Unknown','Not applicable'}
class AnalyticalRepository:
    def __init__(self,conn,op,lock,engine): self.conn,self.op,self.lock,self.engine=conn,op,lock,engine
    def rows(self,sql,args=()):
        with self.lock:
            cur=self.conn.execute(sql,args); keys=[c[0] for c in cur.description]; return [dict(zip(keys,r)) for r in cur.fetchall()]
    def insert(self,table,fields,key):
        self.conn.execute(f'INSERT INTO {table} ({",".join(fields)}) VALUES ({",".join("?" for _ in fields)}) ON CONFLICT({key}) DO NOTHING',tuple(fields.values()))
    def transaction(self,fn):
        with self.lock:
            if self.engine=='duckdb': self.conn.execute('BEGIN TRANSACTION')
            try: result=fn(); self.conn.commit(); return result
            except Exception: self.conn.rollback(); raise
    def save_rows(self,run_id,table,rows):
        if table not in TABLES: raise ValueError('unknown analytical table')
        cols=TABLES[table]; self.op.get_run(run_id)
        def work():
            out=[]
            for r in rows:
                extra=set(r)-set(cols)-{'file_id','source_locator','raw','units','extraction_status','properties'}
                if extra: raise ValueError(f'unknown columns: {extra}')
                self.op.file(run_id,r['file_id']); loc=r['source_locator']; raw=r.get('raw',{}); units=r.get('units',{}); status=r.get('extraction_status','uncertain')
                if not isinstance(loc,str) or not loc.strip() or status not in ('verified','unverified','uncertain'): raise ValueError('invalid provenance/status')
                fields={c:r.get(c) for c in cols}
                if 'chainage_basis' in cols:
                    fields['chainage_basis']=r.get('chainage_basis','Unknown')
                    if fields['chainage_basis'] not in BASIS: raise ValueError('unknown chainage basis')
                for k in NUMERIC.intersection(cols):
                    v=fields[k]
                    if v is None: continue
                    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v): raise ValueError('numeric value must be finite or null')
                    if not units.get(k): raise ValueError(f'unit required for {k}')
                    expected='m' if k in ('chainage','chainage_start','chainage_end','length_m','width_m','radius_m') else 'km/h' if k=='design_speed_kmph' else None
                    if expected and units[k]!=expected: raise ValueError(f'{k} requires normalized {expected}')
                    if k in ('chainage','chainage_start','chainage_end','length_m','width_m','radius_m','design_speed_kmph') and v<0: raise ValueError('negative geometry value')
                if 'properties_json' in cols: fields['properties_json']=js(r.get('properties',{}))
                for k in ('start_coord','end_coord'):
                    if k in cols and fields[k] is not None: fields[k]=js(fields[k])
                fields.update(run_id=run_id,file_id=r['file_id'],source_locator=loc,raw_json=js(raw),units_json=js(units),extraction_status=status)
                rid=sid('ROW',table,fields); self.insert(table,dict(record_id=rid,**fields),'record_id'); out.append(rid)
            return out
        return self.transaction(work)
    def list_rows(self,run_id,table):
        if table not in TABLES: raise ValueError('unknown table')
        self.op.get_run(run_id); return self.rows(f'SELECT * FROM {table} WHERE run_id=? ORDER BY record_id',(run_id,))
    def compare_schedules(self,run_id,left_file_id,right_file_id):
        self.op.file(run_id,left_file_id); self.op.file(run_id,right_file_id)
        if left_file_id==right_file_id: raise ValueError('distinct documents required')
        # Match only exact intervals on the same known chainage basis, alignment and revision.
        # Unmatched, duplicate, unknown or unverified rows are explicitly not evaluated.
        pairs=self.rows('''WITH l AS (SELECT * FROM schedule_rows WHERE run_id=? AND file_id=?),
        r AS (SELECT * FROM schedule_rows WHERE run_id=? AND file_id=?)
        SELECT l.record_id AS left_id,r.record_id AS right_id,l.source_locator AS left_locator,r.source_locator AS right_locator,
        l.item_code AS left_code,r.item_code AS right_code,l.length_m AS left_length,r.length_m AS right_length,
        l.extraction_status AS left_status,r.extraction_status AS right_status
        FROM l FULL OUTER JOIN r ON l.chainage_start=r.chainage_start AND l.chainage_end=r.chainage_end
        AND l.chainage_basis=r.chainage_basis AND l.chainage_basis IN ('Existing','Design','Reverse')
        AND l.alignment_id=r.alignment_id AND l.revision=r.revision
        AND l.schedule_name=r.schedule_name AND l.chainage_end>l.chainage_start
        ORDER BY l.record_id,r.record_id''',(run_id,left_file_id,run_id,right_file_id))
        from collections import Counter
        lc=Counter(p['left_id'] for p in pairs if p['left_id']); rc=Counter(p['right_id'] for p in pairs if p['right_id'])
        def work():
            out=[]
            for p in pairs:
                a,b=p['left_id'],p['right_id']; comparable=bool(a and b and lc[a]==rc[b]==1 and p['left_status']==p['right_status']=='verified' and p['left_code'] is not None and p['right_code'] is not None and p['left_length'] is not None and p['right_length'] is not None)
                delta=p['left_length']-p['right_length'] if comparable else None
                result='match' if comparable and delta==0 and p['left_code']==p['right_code'] else 'difference' if comparable else 'not_evaluated'
                fields=dict(run_id=run_id,check_id='schedule_exact_interval_v1',left_source=js(dict(file_id=left_file_id,record_id=a,locator=p['left_locator'])),right_source=js(dict(file_id=right_file_id,record_id=b,locator=p['right_locator'])),left_value=js(dict(code=p['left_code'],length_m=p['left_length'])) if a else None,right_value=js(dict(code=p['right_code'],length_m=p['right_length'])) if b else None,delta=delta,unit='m',result_status=result,method='Exact interval, same known basis/alignment/revision/schedule; compare code and stated length; not an approval')
                cid=sid('CMP',fields); self.insert('comparison_results',dict(comparison_id=cid,created_at=now(),**fields),'comparison_id'); out.append(dict(comparison_id=cid,**fields))
            return out
        return self.transaction(work)
    def list_comparisons(self,run_id): self.op.get_run(run_id); return self.rows('SELECT * FROM comparison_results WHERE run_id=? ORDER BY comparison_id',(run_id,))

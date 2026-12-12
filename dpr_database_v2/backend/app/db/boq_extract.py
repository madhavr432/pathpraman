"""Conservative BOQ candidate extraction; never assumes currency/unit or verification."""
import math,re
from openpyxl.utils import get_column_letter

def header(text):
    return re.sub(r"\s+"," ",str(text).strip().casefold()) if isinstance(text,str) else ""
def numeric(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def discover_headers(workbook,max_header_rows=35):
    for s in workbook:
        for row in s.iter_rows(min_row=1,max_row=min(max_header_rows,s.max_row)):
            labels={}
            for c in row:
                t=header(c.value)
                for k,pat in (("quantity",r"(quantity|qty\.?|qnty\.?)( \([^)]*\))?"),
                              ("rate",r"(unit rate|rate)( \([^)]*\))?"),
                              ("amount",r"(amount|total amount|cost)( \([^)]*\))?"),
                              ("unit",r"(unit|units|uom|unit of measurement)")):
                    if re.fullmatch(pat,t): labels.setdefault(k,[]).append(c.column)
            if all(len(labels.get(k,[]))==1 for k in ("quantity","rate","amount")) and len(labels.get("unit",[]))<=1:
                yield dict(sheet_name=s.title,header_row=row[0].row,columns={k:v[0] for k,v in labels.items()},sheet_state=s.sheet_state)
def candidates(formulas,cached,*,max_rows=50000):
    """Numeric triples and same-row multiplication signatures for review, not BOQ approval."""
    headers=list(discover_headers(cached)); grouped={}
    for h in headers: grouped.setdefault(h["sheet_name"],[]).append(h)
    emitted=0
    for sheet,hs in grouped.items():
        hs.sort(key=lambda h:h["header_row"]); src=formulas[sheet]; values=cached[sheet]
        for i,h in enumerate(hs):
            cols=h["columns"]; sparse_end=max((r for r,_ in values._cells),default=0) if values._cells else values.max_row
            end=min(hs[i+1]["header_row"]-1 if i+1<len(hs) else sparse_end, sparse_end)
            for row in range(h["header_row"]+1,end+1):
                if (row,cols["quantity"]) not in values._cells or (row,cols["rate"]) not in values._cells or (row,cols["amount"]) not in values._cells: continue
                q,r,a=(values.cell(row,cols[k]).value for k in ("quantity","rate","amount"))
                if not all(numeric(v) for v in (q,r,a)): continue
                loc={k:get_column_letter(c)+str(row) for k,c in cols.items()}
                f=src.cell(row,cols["amount"]); formula=f.value if f.data_type=="f" and isinstance(f.value,str) else None
                clean=re.sub(r"\s|\$","",formula.upper()) if formula else ""
                signature=clean in ("="+loc["quantity"]+"*"+loc["rate"],"="+loc["rate"]+"*"+loc["quantity"])
                yield dict(sheet_name=sheet,row_ref=str(row),source_locator=sheet+"!"+loc["amount"],
                    quantity=q,rate=r,amount=a,formula_status="cached_ok" if formula else "literal",
                    raw={"record_kind":"candidate_line_item","cells":loc,"same_row_multiply_formula":signature,
                         "header_row":h["header_row"],"unit_text":str(values.cell(row,cols["unit"]).value or "") if "unit" in cols else None,
                         "sheet_state":h["sheet_state"],"currency":"unknown"},
                    units={},extraction_status="unverified")
                emitted+=1
                if emitted>=max_rows: return

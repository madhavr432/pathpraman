"""Conservative offline Excel arithmetic subset. No eval, macros, links or formula execution."""
import re
from decimal import Decimal,localcontext,InvalidOperation
from openpyxl.utils.cell import range_boundaries
TOKEN=re.compile(r"\s*(\$?[A-Za-z]{1,3}\$?[1-9][0-9]*|[0-9]+(?:\.[0-9]*)?(?:[Ee][+-]?[0-9]+)?|\.[0-9]+|SUM\b|[+*/(),:\-])",re.I)
CELL=re.compile(r"\$?[A-Za-z]{1,3}\$?[1-9][0-9]*\Z")
class UnsupportedFormula(ValueError): pass
def number(v):
    if isinstance(v,bool) or not isinstance(v,(int,float,Decimal)): raise UnsupportedFormula("Non-numeric cell")
    v=Decimal(str(v))
    if not v.is_finite(): raise UnsupportedFormula("Nonfinite value")
    return v
class FormulaRecalculator:
    def __init__(self,workbook,max_cells=10000):
        self.wb=workbook; self.max_cells=max_cells; self.cache={}; self.active=set(); self.visits=0
    def cell(self,sheet,ref,*,blank_as_zero=False):
        ref=ref.replace("$","").upper()
        try: col,row,_,_=range_boundaries(ref)
        except ValueError: raise UnsupportedFormula("Invalid cell address")
        if not 1<=col<=16384 or not 1<=row<=1048576: raise UnsupportedFormula("Cell outside worksheet")
        key=(sheet,ref)
        if key in self.active or len(self.active)>=64: raise UnsupportedFormula("Cycle or dependency depth limit")
        if key in self.cache: return self.cache[key]
        self.visits+=1
        if self.visits>self.max_cells: raise UnsupportedFormula("Dependency budget exceeded")
        c=self.wb[sheet][ref]; v=c.value
        if v is None:
            if blank_as_zero: return Decimal(0)
            raise UnsupportedFormula("Blank direct reference")
        if c.data_type=="e": raise UnsupportedFormula("Referenced error cell")
        self.active.add(key)
        try:
            value=self.formula(sheet,v) if c.data_type=="f" else number(v)
            self.cache[key]=value
            return value
        finally: self.active.remove(key)
    def formula(self,sheet,formula):
        if not isinstance(formula,str) or not formula.startswith("=") or len(formula)>4096: raise UnsupportedFormula("Unsupported formula")
        source=formula[1:].strip(); tokens=[]; i=0
        while i<len(source):
            m=TOKEN.match(source,i)
            if not m: raise UnsupportedFormula("Unsupported syntax/function/reference")
            tokens.append(m.group(1).upper()); i=m.end()
        if len(tokens)>512: raise UnsupportedFormula("Formula token limit")
        pos=0
        def peek(): return tokens[pos] if pos<len(tokens) else None
        def take(expected=None):
            nonlocal pos
            t=peek()
            if t is None or expected is not None and t!=expected: raise UnsupportedFormula("Malformed expression")
            pos+=1; return t
        def factor(depth=0):
            if depth>64: raise UnsupportedFormula("Expression depth limit")
            t=take()
            if t in ("+","-"):
                x=factor(depth+1); return x if t=="+" else -x
            if t=="(":
                x=expr(depth+1); take(")"); return x
            if t=="SUM":
                take("("); total=Decimal(0)
                while True:
                    a=peek()
                    if a and CELL.fullmatch(a) and pos+1<len(tokens) and tokens[pos+1]==":":
                        first=take(); take(":"); last=take()
                        if not CELL.fullmatch(last): raise UnsupportedFormula("Invalid range")
                        c1,r1,c2,r2=range_boundaries((first+":"+last).replace("$",""))
                        if not (1<=c1<=c2<=16384 and 1<=r1<=r2<=1048576) or (c2-c1+1)*(r2-r1+1)>self.max_cells: raise UnsupportedFormula("Range exceeds budget")
                        from openpyxl.utils import get_column_letter
                        for row in range(r1,r2+1):
                            for col in range(c1,c2+1):
                                total+=self.cell(sheet,get_column_letter(col)+str(row),blank_as_zero=True)
                    else: total+=expr(depth+1)
                    if peek()!="," : break
                    take(",")
                take(")"); return total
            if CELL.fullmatch(t): return self.cell(sheet,t)
            try:
                v=Decimal(t)
                if not v.is_finite() or abs(v.adjusted())>300: raise UnsupportedFormula("Number out of range")
                return v
            except InvalidOperation: raise UnsupportedFormula("Invalid numeric token")
        def term(depth):
            x=factor(depth)
            while peek() in ("*","/"):
                op=take(); y=factor(depth); x=x*y if op=="*" else x/y
            return x
        def expr(depth):
            x=term(depth)
            while peek() in ("+","-"):
                op=take(); y=term(depth); x=x+y if op=="+" else x-y
            return x
        try:
            with localcontext() as ctx:
                ctx.prec=28; ctx.Emax=300; ctx.Emin=-300
                result=expr(0)
                if peek() is not None or not result.is_finite(): raise UnsupportedFormula("Invalid trailing expression")
                return result
        except (ArithmeticError,RecursionError): raise UnsupportedFormula("Arithmetic or recursion error")
    def evaluate(self,sheet,ref):
        self.visits=0
        try: return {"status":"recalculated_subset","value":str(self.cell(sheet,ref))}
        except UnsupportedFormula as exc: return {"status":"not_evaluated","reason":str(exc)}

"""Optional CPU-only OCR of explicitly selected PDF pages with local bundled models."""
import importlib.util,math,os
from pathlib import Path
from .common import js,path_in
from .local_ingestion import verified_bytes
class LocalOCR:
    def __init__(self,db):
        self.db=db
        spec=importlib.util.find_spec("rapidocr")
        if spec is None: raise RuntimeError("Local RapidOCR not installed")
        root=Path(spec.origin).parent/"models"
        models={"Det.model_path":root/"PP-OCRv6_det_small.onnx","Rec.model_path":root/"PP-OCRv6_rec_small.onnx","Cls.model_path":root/"ch_ppocr_mobile_v2.0_cls_mobile.onnx"}
        if not all(p.is_file() for p in models.values()): raise RuntimeError("Local OCR models unavailable; provision separately")
        from rapidocr import RapidOCR
        self.engine=RapidOCR(params={**{k:str(v) for k,v in models.items()},"Global.log_level":"error","EngineConfig.onnxruntime.intra_op_num_threads":2,"EngineConfig.onnxruntime.inter_op_num_threads":1,"Global.max_side_len":2000})
    def extract(self,run_id,file_id,pages):
        if not isinstance(pages,list) or not 1<=len(pages)<=10 or any(type(x) is not int or x<1 for x in pages) or len(set(pages))!=len(pages):raise ValueError("Select 1 to 10 distinct positive page numbers")
        import pymupdf
        from PIL import Image
        with self.db.lock:
            f,data=verified_bytes(self.db,run_id,file_id)
            if Path(f["relative_path"]).suffix.lower()!=".pdf":raise ValueError("OCR supports PDF only")
            summary=[]
            with pymupdf.open(stream=data,filetype="pdf") as doc:
                if doc.needs_pass:raise ValueError("Protected PDF")
                for n in pages:
                    if n>len(doc):raise ValueError("Page outside document")
                    p=doc[n-1]; longest=max(p.rect.width,p.rect.height)
                    if not math.isfinite(longest) or longest<=0:raise ValueError("Invalid page size")
                    scale=min(2.0,2000/longest)
                    pix=p.get_pixmap(matrix=pymupdf.Matrix(scale,scale),colorspace=pymupdf.csRGB,alpha=False)
                    image=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
                    result=self.engine(image)
                    lines=[]
                    if result.txts is not None:
                        for text,score,box in zip(result.txts,result.scores,result.boxes):
                            lines.append(dict(text=str(text),score=float(score),pixel_polygon=[[float(v) for v in point] for point in box]))
                    payload=dict(source_sha256=f["sha256"],page=n,method="RapidOCR-local",image_width=pix.width,image_height=pix.height,lines=lines,status="unverified")
                    rel=f"extracted/{file_id}-ocr-page-{n}.json"; dest=path_in(self.db.op.run_root(run_id),rel)
                    content=js(payload).encode("utf-8")
                    if dest.exists() and dest.read_bytes()!=content:raise ValueError("OCR output changed; use a new review run")
                    if not dest.exists():
                        tmp=dest.with_suffix(".tmp");tmp.write_bytes(content);os.replace(tmp,dest)
                    self.db.save_extracted_records(run_id,[dict(file_id=file_id,extractor_name="rapidocr-local",record_type="ocr_candidate",source_locator=f"page {n}",output_path=rel,status="uncertain")])
                    summary.append(dict(page=n,lines=len(lines),status="uncertain",artifact=rel))
            return dict(file_id=file_id,pages=summary,review_required=True)

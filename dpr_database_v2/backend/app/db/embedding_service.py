"""Offline-only CPU embeddings. Provision model separately before processing DPRs."""
from pathlib import Path
import os
import hashlib

class LocalEmbeddingService:
    dimension = 384
    def __init__(self, model_dir):
        model_dir = Path(model_dir).resolve()
        if not model_dir.is_dir():
            raise FileNotFoundError("Provision a local MiniLM model first")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(str(model_dir), device="cpu",
            local_files_only=True, trust_remote_code=False)
        if self.model.get_sentence_embedding_dimension() != self.dimension:
            raise ValueError("Expected a 384-dimensional model")
        digest = hashlib.sha256()
        for p in sorted(model_dir.rglob("*")):
            if p.is_file() and p.suffix in (".json",".safetensors",".bin",".txt",".model"):
                digest.update(p.relative_to(model_dir).as_posix().encode())
                with p.open("rb") as f:
                    for block in iter(lambda:f.read(1024*1024),b""): digest.update(block)
        self.model_id = "minilm-local-" + digest.hexdigest()
    def chunks(self,text, max_tokens=180, overlap=32):
        if not 0 <= overlap < max_tokens <= self.model.max_seq_length-2:
            raise ValueError("Invalid chunk token budget")
        offsets=self.model.tokenizer(text,add_special_tokens=False,return_offsets_mapping=True,
            truncation=False,verbose=False)["offset_mapping"]
        for i in range(0,len(offsets),max_tokens-overlap):
            end=min(i+max_tokens,len(offsets))
            if end>i:
                a,b=offsets[i][0],offsets[end-1][1]
                yield text[a:b],a,b
            if end==len(offsets): break
    def encode(self,texts):
        for t in texts:
            n=len(self.model.tokenizer(t,add_special_tokens=True,truncation=False,verbose=False)["input_ids"])
            if n>self.model.max_seq_length: raise ValueError("Chunk or query exceeds embedding token limit")
        return self.model.encode(texts,batch_size=8,show_progress_bar=False,
            normalize_embeddings=True,convert_to_numpy=True).tolist()

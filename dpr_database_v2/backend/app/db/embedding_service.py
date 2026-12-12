"""Offline-only CPU embeddings. Provision model separately before processing DPRs."""
from pathlib import Path
import hashlib
import os


class _TransformersMiniLMBackend:
    """Pure torch+transformers CPU fallback when sentence-transformers/sklearn DLLs are unavailable."""

    def __init__(self, model_dir: Path) -> None:
        import torch
        from transformers import AutoModel, AutoTokenizer

        self._torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(
            str(model_dir), local_files_only=True, trust_remote_code=False, use_fast=True
        )
        self._net = AutoModel.from_pretrained(
            str(model_dir), local_files_only=True, trust_remote_code=False
        ).to("cpu")
        self._net.eval()
        raw_max = int(getattr(self.tokenizer, "model_max_length", 256) or 256)
        cfg_file = model_dir / "sentence_bert_config.json"
        if cfg_file.is_file():
            import json

            try:
                sb_cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
                if isinstance(sb_cfg.get("max_seq_length"), int) and sb_cfg["max_seq_length"] > 0:
                    raw_max = sb_cfg["max_seq_length"]
            except Exception:
                pass
        self.max_seq_length = min(raw_max, 512) if raw_max > 0 else 256
        self._dim = int(getattr(self._net.config, "hidden_size", 0) or 0)

    def get_sentence_embedding_dimension(self) -> int:
        return self._dim

    def encode(
        self,
        texts,
        *,
        batch_size: int = 8,
        show_progress_bar: bool = False,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
    ):
        import numpy as np
        import torch.nn.functional as F

        if isinstance(texts, str):
            texts = [texts]
        if not texts:
            return np.zeros((0, self._dim), dtype=np.float32)

        batches = []
        with self._torch.no_grad():
            for start in range(0, len(texts), max(1, int(batch_size))):
                batch = list(texts[start : start + max(1, int(batch_size))])
                encoded = self.tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=self.max_seq_length,
                    return_tensors="pt",
                )
                out = self._net(**encoded)
                token_emb = out.last_hidden_state
                mask = encoded["attention_mask"].unsqueeze(-1).expand(token_emb.size()).float()
                pooled = (token_emb * mask).sum(dim=1) / self._torch.clamp(mask.sum(dim=1), min=1e-9)
                if normalize_embeddings:
                    pooled = F.normalize(pooled, p=2, dim=1)
                batches.append(pooled.cpu().numpy())
        stacked = np.vstack(batches)
        return stacked if convert_to_numpy else stacked.tolist()


class LocalEmbeddingService:
    dimension = 384

    def __init__(self, model_dir):
        model_dir = Path(model_dir).resolve()
        if not model_dir.is_dir():
            raise FileNotFoundError("Provision a local MiniLM model first")
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        try:
            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(
                str(model_dir), device="cpu", local_files_only=True, trust_remote_code=False
            )
        except (ImportError, OSError):
            self.model = _TransformersMiniLMBackend(model_dir)
        if self.model.get_sentence_embedding_dimension() != self.dimension:
            raise ValueError("Expected a 384-dimensional model")
        digest = hashlib.sha256()
        for p in sorted(model_dir.rglob("*")):
            if p.is_file() and p.suffix in (".json", ".safetensors", ".bin", ".txt", ".model"):
                digest.update(p.relative_to(model_dir).as_posix().encode())
                with p.open("rb") as f:
                    for block in iter(lambda: f.read(1024 * 1024), b""):
                        digest.update(block)
        self.model_id = "minilm-local-" + digest.hexdigest()

    def chunks(self, text, max_tokens=180, overlap=32):
        if not 0 <= overlap < max_tokens <= self.model.max_seq_length - 2:
            raise ValueError("Invalid chunk token budget")
        offsets = self.model.tokenizer(
            text, add_special_tokens=False, return_offsets_mapping=True, truncation=False
        )["offset_mapping"]
        for i in range(0, len(offsets), max_tokens - overlap):
            end = min(i + max_tokens, len(offsets))
            if end > i:
                a, b = offsets[i][0], offsets[end - 1][1]
                yield text[a:b], a, b
            if end == len(offsets):
                break

    def encode(self, texts):
        for t in texts:
            n = len(
                self.model.tokenizer(t, add_special_tokens=True, truncation=False)["input_ids"]
            )
            if n > self.model.max_seq_length:
                raise ValueError("Chunk or query exceeds embedding token limit")
        return self.model.encode(
            texts,
            batch_size=8,
            show_progress_bar=False,
            normalize_embeddings=True,
            convert_to_numpy=True,
        ).tolist()

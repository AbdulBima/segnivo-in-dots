"""all-MiniLM-L6-v2 on ONNX Runtime, so there is no PyTorch in the image."""
import hashlib
import os
import tarfile
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
SHA256 = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
FOLDER = Path(os.getenv("MODEL_DIR", Path.home() / ".cache/segnivo-concept"))


def fetch() -> Path:
    """Downloads the model once and checks it before unpacking."""
    model = FOLDER / "onnx"
    if (model / "model.onnx").exists():
        return model
    FOLDER.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=FOLDER) as tmp:
        archive = Path(tmp) / "onnx.tar.gz"
        urllib.request.urlretrieve(URL, archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
            raise RuntimeError("The model download does not match its checksum")
        with tarfile.open(archive) as tar:
            tar.extractall(tmp, filter="data")
        (Path(tmp) / "onnx").rename(model)
    return model


class MiniLM:
    def __init__(self):
        folder = fetch()
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(256)
        self.tokenizer.enable_padding()
        self.session = ort.InferenceSession(str(folder / "model.onnx"), providers=["CPUExecutionProvider"])

    def embed(self, texts: list[str]) -> list[list[float]]:
        batch = self.tokenizer.encode_batch(texts)
        ids = np.array([e.ids for e in batch], dtype=np.int64)
        mask = np.array([e.attention_mask for e in batch], dtype=np.int64)
        hidden = self.session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        weights = mask[..., None].astype(np.float32)
        mean = (hidden * weights).sum(1) / weights.sum(1)
        return (mean / np.linalg.norm(mean, axis=1, keepdims=True)).tolist()


if __name__ == "__main__":
    print("Model ready in", fetch())

"""Inference node server. Runs on the phone (Edge 1) and, later, in the Docker nodes.

    MODELS_DIR=~/models NODE_NAME=edge1 THREADS=4 \
        python -m uvicorn node.server:app --host 0.0.0.0 --port 8000

POST /infer?model=mobilenetv2     body = raw JPEG/PNG bytes
  -> {label, score, service_ms, infer_ms, wait_ms, model, runtime, precision, threads, node}
     service_ms = decode + preprocess + inference + postprocess (what the scheduler's
     EWMA tracks); infer_ms = the model call alone; wait_ms = time from receiving the
     body to getting the lock (queueing behind other requests).
GET  /health -> {node, models: {...}, busy}

One inference runs at a time (a lock), so the node behaves as the single-server
queue the scheduler's latency model assumes.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException, Request

NODE_NAME = os.environ.get("NODE_NAME", "edge1")
MODELS_DIR = Path(os.environ.get("MODELS_DIR", "~/models")).expanduser()
THREADS = int(os.environ.get("THREADS", "4"))

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def decode(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("body is not a decodable image")
    return img


class MobileNetV2:
    runtime, precision = "onnxruntime", "fp32"

    def __init__(self, path: Path, labels: Path | None) -> None:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = THREADS        # explicit: avoids the affinity errors in proot
        opts.inter_op_num_threads = 1
        self.sess = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self.input = self.sess.get_inputs()[0].name
        self.labels = labels.read_text().splitlines() if labels and labels.exists() else None

    def preprocess(self, img: np.ndarray) -> np.ndarray:
        h, w = img.shape[:2]
        s = 256 / min(h, w)
        img = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_LINEAR)
        h, w = img.shape[:2]
        y, x = (h - 224) // 2, (w - 224) // 2
        img = img[y:y + 224, x:x + 224, ::-1].astype(np.float32) / 255.0   # BGR -> RGB
        img = (img - IMAGENET_MEAN) / IMAGENET_STD
        return np.ascontiguousarray(img.transpose(2, 0, 1)[None])

    def infer(self, x: np.ndarray) -> np.ndarray:
        return self.sess.run(None, {self.input: x})[0][0]

    def postprocess(self, logits: np.ndarray) -> dict:
        p = np.exp(logits - logits.max())
        p /= p.sum()
        i = int(p.argmax())
        return {"label": self.labels[i] if self.labels else str(i), "score": float(p[i])}


class YoloNcnn:
    runtime, precision = "ncnn", "fp32"
    CONF = 0.25

    def __init__(self, model_dir: Path, size: int) -> None:
        import ncnn
        self.size = size
        self.net = ncnn.Net()
        self.net.opt.num_threads = THREADS
        self.net.load_param(str(model_dir / "model.ncnn.param"))
        self.net.load_model(str(model_dir / "model.ncnn.bin"))
        self.names = self._names(model_dir / "metadata.yaml")
        self._ncnn = ncnn

    @staticmethod
    def _names(meta: Path) -> dict[int, str]:
        names, inside = {}, False
        for line in meta.read_text().splitlines():
            if line.startswith("names:"):
                inside = True
            elif inside and line.startswith("  ") and ":" in line:
                k, v = line.strip().split(":", 1)
                names[int(k)] = v.strip()
            elif inside:
                break
        return names

    def preprocess(self, img: np.ndarray) -> np.ndarray:
        h, w = img.shape[:2]
        s = self.size / max(h, w)
        img = cv2.resize(img, (round(w * s), round(h * s)), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((self.size, self.size, 3), 114, np.uint8)                # letterbox
        canvas[: img.shape[0], : img.shape[1]] = img
        x = canvas[:, :, ::-1].astype(np.float32) / 255.0
        return np.ascontiguousarray(x.transpose(2, 0, 1))

    def infer(self, x: np.ndarray) -> np.ndarray:
        with self.net.create_extractor() as ex:
            ex.input("in0", self._ncnn.Mat(x).clone())
            _, out = ex.extract("out0")
        return np.array(out)                       # (4 + classes, anchors)

    def postprocess(self, out: np.ndarray) -> dict:
        scores = out[4:]
        best = scores.max(axis=0)
        n = int((best > self.CONF).sum())
        i = int(best.argmax())
        cls = int(scores[:, i].argmax())
        return {"label": self.names.get(cls, str(cls)) if n else "none",
                "score": float(best[i]), "detections": n}


def load_models() -> tuple[dict, dict]:
    loaders = {
        "mobilenetv2": lambda: MobileNetV2(MODELS_DIR / "mobilenetv2.onnx",
                                           MODELS_DIR / "imagenet_classes.txt"),
        "yolov8n_320": lambda: YoloNcnn(MODELS_DIR / "yolov8n_320_ncnn_model", 320),
        "yolov8n_640": lambda: YoloNcnn(MODELS_DIR / "yolov8n_640_ncnn_model", 640),
    }
    models, errors = {}, {}
    for name, load in loaders.items():
        try:
            models[name] = load()
        except Exception as e:                      # a missing model must not kill the node
            errors[name] = f"{type(e).__name__}: {e}"
    return models, errors


MODELS, LOAD_ERRORS = load_models()
_lock = threading.Lock()
app = FastAPI(title=f"EdgeAI node {NODE_NAME}")


@app.get("/health")
def health() -> dict:
    return {
        "node": NODE_NAME,
        "threads": THREADS,
        "busy": _lock.locked(),
        "models": {n: {"runtime": m.runtime, "precision": m.precision} for n, m in MODELS.items()},
        "load_errors": LOAD_ERRORS,
    }


@app.post("/infer")
async def infer(request: Request, model: str = "mobilenetv2") -> dict:
    m = MODELS.get(model)
    if m is None:
        raise HTTPException(404, f"model {model!r} not loaded on {NODE_NAME}")
    body = await request.body()
    arrival = time.perf_counter()   # after the upload: receiving the body is network time, not waiting
    return await _run_in_thread(m, model, body, arrival)


async def _run_in_thread(m, model: str, body: bytes, arrival: float) -> dict:
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(_run, m, model, body, arrival)


def _run(m, model: str, body: bytes, arrival: float) -> dict:
    with _lock:
        lock_acquired = time.perf_counter()
        t0 = time.perf_counter()
        try:
            x = m.preprocess(decode(body))
        except ValueError as e:
            raise HTTPException(400, str(e))
        t1 = time.perf_counter()
        out = m.infer(x)
        t2 = time.perf_counter()
        result = m.postprocess(out)
        t3 = time.perf_counter()
    return {
        **result,
        "service_ms": (t3 - t0) * 1000,
        "infer_ms": (t2 - t1) * 1000,
        # time between receiving the body and getting the lock (thread pool + lock wait);
        # the scheduler subtracts it from e2e so queueing is not learned as network time
        "wait_ms": (lock_acquired - arrival) * 1000,
        "model": model,
        "runtime": m.runtime,
        "precision": m.precision,
        "threads": THREADS,
        "node": NODE_NAME,
    }

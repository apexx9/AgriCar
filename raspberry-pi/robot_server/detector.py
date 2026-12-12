"""Pest / plant-disease detection running on its own thread.

The detector always grabs the newest frame, so the video stream never waits
for the model: if inference takes 80 ms, the app still sees 25-30 fps video
and the boxes update ~12 times a second.

Backends
  none    no model; video and controls still work
  tflite  TensorFlow Lite model. Classifiers (one output, e.g. a PlantVillage
          disease model) and SSD-style detectors (boxes/classes/scores/count)
          are both recognised from the output tensors.
  yolo    Ultralytics YOLO (.pt / .onnx / exported NCNN folder). Best choice on
          a Pi 5; train on a pest/disease dataset and export with
          `yolo export model=best.pt format=ncnn imgsz=320`.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

from .frames import FrameHub

log = logging.getLogger("detector")


@dataclass
class Detection:
    label: str
    score: float
    category: str  # pest | disease | healthy | other
    box: Optional[list[float]] = None  # [x1, y1, x2, y2] normalised 0..1

    def to_dict(self) -> dict:
        d = asdict(self)
        d["score"] = round(self.score, 3)
        if self.box is not None:
            d["box"] = [round(v, 4) for v in self.box]
        return d


@dataclass
class DetectionResult:
    frame_id: int
    timestamp: float  # unix time
    inference_ms: float
    items: list[Detection]

    def to_dict(self) -> dict:
        return {
            "frameId": self.frame_id,
            "timestamp": self.timestamp,
            "inferenceMs": round(self.inference_ms, 1),
            "items": [d.to_dict() for d in self.items],
        }


def categorize(label: str, categories: dict[str, list[str]]) -> str:
    low = label.lower()
    # "healthy" checked first so "Tomato___healthy" isn't caught by "tomato spot" rules
    for cat in ("healthy", "pest", "disease"):
        for kw in categories.get(cat, []):
            if kw.lower() in low:
                return cat
    for cat, kws in categories.items():
        if cat in ("healthy", "pest", "disease"):
            continue
        if any(kw.lower() in low for kw in kws):
            return cat
    return "other"


def load_labels(path: str | None) -> list[str]:
    if not path or not Path(path).exists():
        return []
    labels = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        # accept "0 aphid" / "0: aphid" / "aphid"
        parts = line.replace(":", " ").split(maxsplit=1)
        labels.append(parts[1] if len(parts) == 2 and parts[0].isdigit() else line)
    return labels


# ---------------------------------------------------------------------------
# Backends: each returns list[(label, score, box|None)] for a BGR image
# ---------------------------------------------------------------------------

class NoneBackend:
    def infer(self, image) -> list[tuple[str, float, Optional[list[float]]]]:
        return []


class TFLiteBackend:
    def __init__(self, model_path: str, labels: list[str], threads: int = 4) -> None:
        try:
            from tflite_runtime.interpreter import Interpreter  # type: ignore
        except ImportError:
            try:
                from ai_edge_litert.interpreter import Interpreter  # type: ignore
            except ImportError:
                from tensorflow.lite.python.interpreter import Interpreter  # type: ignore
        self.interp = Interpreter(model_path=model_path, num_threads=threads)
        self.interp.allocate_tensors()
        self.inp = self.interp.get_input_details()[0]
        self.outs = self.interp.get_output_details()
        _, self.h, self.w, _ = self.inp["shape"]
        self.labels = labels
        self.mode = "detect" if len(self.outs) >= 4 else "classify"
        log.info("tflite %s model, input %dx%d, %s", self.mode, self.w, self.h,
                 self.inp["dtype"].__name__)

    def _label(self, idx: int) -> str:
        return self.labels[idx] if 0 <= idx < len(self.labels) else f"class_{idx}"

    def _prepare(self, image):
        import cv2
        import numpy as np

        rgb = cv2.cvtColor(cv2.resize(image, (self.w, self.h)), cv2.COLOR_BGR2RGB)
        if self.inp["dtype"] == np.float32:
            return (rgb.astype(np.float32) / 255.0)[None, ...]
        return rgb.astype(self.inp["dtype"])[None, ...]

    def _output(self, detail):
        import numpy as np

        out = self.interp.get_tensor(detail["index"])
        scale, zero = detail.get("quantization", (0.0, 0))
        if scale:
            out = (out.astype(np.float32) - zero) * scale
        return out

    def infer(self, image):
        import numpy as np

        self.interp.set_tensor(self.inp["index"], self._prepare(image))
        self.interp.invoke()
        if self.mode == "classify":
            scores = self._output(self.outs[0]).reshape(-1).astype(np.float32)
            if scores.max() > 1.0 or scores.min() < 0.0:  # logits -> softmax
                e = np.exp(scores - scores.max())
                scores = e / e.sum()
            top = np.argsort(scores)[::-1][:3]
            return [(self._label(int(i)), float(scores[i]), None) for i in top]

        # SSD post-processed outputs; identify tensors by shape
        tensors = [self._output(d) for d in self.outs]
        boxes = next(t for t in tensors if t.ndim == 3 and t.shape[-1] == 4)[0]
        flat = [t.reshape(-1) for t in tensors if not (t.ndim == 3 and t.shape[-1] == 4)]
        count_t = next((t for t in flat if t.size == 1), None)
        rest = [t for t in flat if t.size > 1]
        scores, classes = _split_scores_classes(rest)
        n = int(count_t[0]) if count_t is not None else len(scores)
        out = []
        for i in range(min(n, len(scores))):
            y1, x1, y2, x2 = [float(v) for v in boxes[i]]
            out.append((self._label(int(classes[i])), float(scores[i]),
                        [max(0.0, x1), max(0.0, y1), min(1.0, x2), min(1.0, y2)]))
        return out


def _split_scores_classes(tensors):
    """Tell the SSD scores tensor from the classes tensor.

    Classes are whole numbers that usually exceed 1; scores sit in 0..1 and are
    fractional. If the two can't be told apart (all zeros, say), fall back to
    the TF1 Object Detection API order: classes first, scores second.
    """
    import numpy as np

    a, b = tensors[0], tensors[1]

    def looks_like_classes(t):
        return t.max() > 1.0 or (np.allclose(t, t.round()) and t.max() > 0)

    def looks_like_scores(t):
        return t.max() <= 1.0 and not np.allclose(t, t.round())

    if looks_like_scores(a) and not looks_like_scores(b):
        return a, b
    if looks_like_scores(b) and not looks_like_scores(a):
        return b, a
    if looks_like_classes(a) and not looks_like_classes(b):
        return b, a
    return b, a  # TF1 order: [boxes, classes, scores, count]


class YoloBackend:
    def __init__(self, model_path: str, imgsz: int = 320) -> None:
        from ultralytics import YOLO  # type: ignore

        self.model = YOLO(model_path, task="detect")
        self.imgsz = imgsz
        self.names = self.model.names

    def infer(self, image):
        res = self.model.predict(image, imgsz=self.imgsz, verbose=False)[0]
        out = []
        if res.boxes is None:
            return out
        for xyxyn, conf, cls in zip(res.boxes.xyxyn.tolist(), res.boxes.conf.tolist(),
                                    res.boxes.cls.tolist()):
            out.append((str(self.names[int(cls)]), float(conf), [float(v) for v in xyxyn]))
        return out


def build_backend(cfg: dict):
    backend = (cfg.get("backend") or "none").lower()
    if backend == "none":
        return NoneBackend()
    if backend == "tflite":
        return TFLiteBackend(cfg["model"], load_labels(cfg.get("labels")), int(cfg.get("threads", 4)))
    if backend == "yolo":
        return YoloBackend(cfg["model"])
    raise ValueError(f"unknown detector backend: {backend}")


class DetectorWorker(threading.Thread):
    def __init__(self, hub: FrameHub, cfg: dict,
                 on_result: Callable[[DetectionResult], None]) -> None:
        super().__init__(name="detector", daemon=True)
        self.hub = hub
        self.cfg = cfg
        self.on_result = on_result
        self.threshold = float(cfg.get("threshold", 0.5))
        self.min_period = 1.0 / max(0.1, float(cfg.get("max_fps", 10)))
        self.categories = cfg.get("categories", {})
        self.latest: Optional[DetectionResult] = None
        self.fps = 0.0
        self.enabled = True
        self._stop = threading.Event()
        try:
            self.backend = build_backend(cfg)
        except Exception as exc:
            log.error("detector disabled, could not load model: %s", exc)
            self.backend = NoneBackend()
        self.active = not isinstance(self.backend, NoneBackend)

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        if not self.active:
            log.info("no detector configured; streaming video only")
            return
        last_id = 0
        n, t0 = 0, time.monotonic()
        while not self._stop.is_set():
            frame = self.hub.wait_newer(last_id, timeout=1.0)
            if frame is None or not self.enabled:
                continue
            last_id = frame.id
            started = time.monotonic()
            try:
                image = frame.image()
                if image is None:
                    continue
                raw = self.backend.infer(image)
            except Exception as exc:
                log.exception("inference failed: %s", exc)
                time.sleep(0.5)
                continue
            elapsed = time.monotonic() - started
            items = [Detection(label=lbl, score=s, category=categorize(lbl, self.categories), box=b)
                     for (lbl, s, b) in raw if s >= self.threshold]
            items.sort(key=lambda d: d.score, reverse=True)
            result = DetectionResult(frame.id, time.time(), elapsed * 1000.0, items)
            self.latest = result
            self.on_result(result)

            n += 1
            now = time.monotonic()
            if now - t0 >= 1.0:
                self.fps, n, t0 = n / (now - t0), 0, now
            # respect max_fps so the model doesn't starve the motor/server threads
            spare = self.min_period - (time.monotonic() - started)
            if spare > 0:
                self._stop.wait(spare)

"""
OCR service for the lab box: the same EasyOCR as before, loaded once and kept warm.

POST /ocr    body = the image bytes (JPEG/PNG)  ->  {"text", "confidence", "angle", "ms"}
GET  /health ->  {"ok": true, "device": "gpu"|"cpu"}

On top of plain EasyOCR it
  * turns a sideways or upside-down page the right way up,
  * puts words back into their rows, so a table or receipt line stays one line,
  * tells a printed rupee sign from the digit 2 (the English model has no rupee sign and reads it as "2").

GPU memory is capped (OCR_VRAM_GB, default 2.5) so the main model keeps its budget. Start:
  setsid nohup /home/apps/miniconda3/envs/munimocr/bin/python ocr_service.py >> ~/munimai/logs/ocr_service.log 2>&1 &
"""

from __future__ import annotations

import json
import os
import re
import statistics
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("CUDA_DEVICE_ORDER", "PCI_BUS_ID")
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")

import cv2  # noqa: E402
import easyocr  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402

HOST = os.environ.get("OCR_HOST", "100.86.188.31")  # the Tailscale address only, never 0.0.0.0
PORT = int(os.environ.get("OCR_PORT", "8096"))
VRAM_GB = float(os.environ.get("OCR_VRAM_GB", "2.5"))
MAX_BYTES = 25 * 1024 * 1024
MAX_SIDE = 2400

GPU = torch.cuda.is_available() and os.environ.get("OCR_DEVICE", "gpu") != "cpu"
if GPU:
    total = torch.cuda.get_device_properties(0).total_memory
    torch.cuda.set_per_process_memory_fraction(min(1.0, VRAM_GB * 2**30 / total), 0)

reader = easyocr.Reader(["en"], gpu=GPU, verbose=False)
lock = threading.Lock()

_ROTATE = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
_AMOUNT_START = re.compile(r"^\s*[27]\d{0,3}(,\d{2,3})*(\.\d{1,2})?\s*/?-?$")


def _read(img):
    return reader.readtext(img, detail=1, paragraph=False, batch_size=16 if GPU else 1, canvas_size=2560)


def _score(results) -> float:
    """How much believable text a reading has. Used to choose between orientations."""
    return sum(float(c) ** 2 * len(t) for _, t, c in results)


def _mean_conf(results) -> float:
    n = sum(len(t) for _, t, _ in results)
    return sum(float(c) * len(t) for _, t, c in results) / n if n else 0.0


def _mostly_vertical(img) -> bool:
    horizontal, _ = reader.detect(img, canvas_size=1600)
    boxes = horizontal[0] if horizontal else []
    if not boxes:
        return False
    tall = sum((b[3] - b[2]) > 1.3 * (b[1] - b[0]) for b in boxes)
    return tall / len(boxes) > 0.4


def _upright(img):
    """(results, image, angle) for the orientation that reads best. Most pages are upright and cost one pass."""
    if _mostly_vertical(img):
        tries = [(a, cv2.rotate(img, _ROTATE[a])) for a in (90, 270)]
        scored = [(_read(im), im, a) for a, im in tries]
        return max(scored, key=lambda s: _score(s[0]))
    res = _read(img)
    if _mean_conf(res) >= 0.45:
        return res, img, 0
    scored = [(res, img, 0)]
    for a in (90, 180, 270):
        im = cv2.rotate(img, _ROTATE[a])
        scored.append((_read(im), im, a))
    best = max(scored, key=lambda s: _score(s[0]))
    return best if _score(best[0]) > 1.25 * _score(res) else scored[0]


def _is_rupee_sign(crop) -> bool:
    """Is the first glyph of this crop a rupee sign? A rupee sign has a flat bar across the top, a second bar below it,
    and ends in a narrow diagonal foot. A printed 2 has a flat bar across the bottom instead; a 7 has no second bar."""
    if crop.size == 0 or crop.shape[0] < 12:
        return False
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if np.count_nonzero(ink) > ink.size / 2:  # text is the minority colour, whether dark on light or light on dark
        ink = 255 - ink
    cols = np.where(ink.any(axis=0))[0]
    if cols.size == 0:
        return False
    start = end = int(cols[0])
    for c in cols[1:]:
        if c - end > 1:
            break
        end = int(c)
    glyph = ink[:, start:end + 1]
    rows = np.where(glyph.any(axis=1))[0]
    glyph = glyph[rows[0]:rows[-1] + 1]
    h, w = glyph.shape
    if h < 10 or w < 4 or w > h:
        return False
    band = max(1, h // 10)

    def span(part) -> float:
        xs = np.where(part.any(axis=0))[0]
        return (xs[-1] - xs[0] + 1) / w if xs.size else 0.0

    def fill(part) -> float:  # the best-filled row: a bar is near 1, a curve is not
        return float((part > 0).sum(axis=1).max()) / w

    second = glyph[int(h * 0.18):int(h * 0.48)]
    return fill(glyph[:band + 1]) > 0.8 and fill(second) > 0.7 and span(glyph[-band:]) < 0.7


def _fix_rupee(img, results):
    out = []
    for box, text, conf in results:
        if _AMOUNT_START.match(text):
            xs, ys = [int(p[0]) for p in box], [int(p[1]) for p in box]
            crop = img[max(0, min(ys)):max(ys), max(0, min(xs)):max(xs)]
            if _is_rupee_sign(crop):
                text = "₹" + text.lstrip()[1:]
        out.append((box, text, conf))
    return out


def _rows(results) -> str:
    """Words back into lines, top to bottom and left to right."""
    items = []
    for box, text, _ in results:
        ys, xs = [p[1] for p in box], [p[0] for p in box]
        items.append(((min(ys) + max(ys)) / 2, min(xs), max(ys) - min(ys), text))
    if not items:
        return ""
    tol = 0.6 * statistics.median(i[2] for i in items)
    lines: list[list] = []
    for item in sorted(items):
        if lines and abs(item[0] - sum(i[0] for i in lines[-1]) / len(lines[-1])) <= tol:
            lines[-1].append(item)
        else:
            lines.append([item])
    return "\n".join("  ".join(i[3] for i in sorted(line, key=lambda i: i[1])) for line in lines)


def recognise(data: bytes) -> dict:
    t0 = time.time()
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("not a readable image")
    scale = MAX_SIDE / max(img.shape[:2])
    if scale < 1:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    with lock:
        try:
            results, upright, angle = _upright(img)
        finally:
            if GPU:
                torch.cuda.empty_cache()  # hand the memory back between uploads
    results = _fix_rupee(upright, results)
    return {"text": _rows(results), "confidence": round(_mean_conf(results), 3), "angle": angle,
            "ms": int((time.time() - t0) * 1000)}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send(200, {"ok": True, "device": "gpu" if GPU else "cpu"})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/ocr":
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n <= MAX_BYTES:
                return self._send(413, {"error": "image missing or too large"})
            self._send(200, recognise(self.rfile.read(n)))
        except ValueError as exc:
            self._send(400, {"error": str(exc)})
        except Exception as exc:  # one bad upload must never take the service down
            self._send(500, {"error": repr(exc)[:300]})

    def log_message(self, *args) -> None:
        pass  # never log what was uploaded


if __name__ == "__main__":
    print(f"ocr service on {HOST}:{PORT}, {'gpu' if GPU else 'cpu'}", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()

"""
OCR backend: a bill photo -> text.

EasyOCR runs on the supercomputer as a small warm service (scripts/ocr_service.py) reached over Tailscale.
The photo is shrunk on this machine before it is sent, so the upload is quick. If the service is down it is
started once over SSH; if that fails too, the old one-shot SSH worker still reads the picture.

The LedgerAgent depends only on the OCRBackend protocol (read(path) -> str),
so this can be swapped for another engine later without touching the agent.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from pathlib import Path

REMOTE_HOST = "admin@100.86.188.31"
SERVICE_URL = os.environ.get("OCR_URL", "http://100.86.188.31:8096")
# The one-shot fallback. We feed ONLY the base64 image on stdin — the script itself is a file, so stdin stays
# free for the image. Call the env's python directly, NOT `conda run`, which does not pass stdin through reliably.
_PY = "/home/apps/miniconda3/envs/munimocr/bin/python"
_REMOTE_CMD = f"{_PY} /home/admin/munimai/scripts/ocr_worker.py"
_START_CMD = ("cd /home/admin/munimai && (setsid nohup " + _PY +
              " scripts/ocr_service.py >> logs/ocr_service.log 2>&1 < /dev/null &)")
MAX_SIDE = 2200      # long side sent for reading; phone photos are far larger than the text needs
_CACHE_MAX = 64


def prepare(data: bytes) -> bytes:
    """Upright (phone EXIF), flattened onto white, at most MAX_SIDE, as JPEG. Unreadable input is sent as it is."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as im:
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                flat = Image.new("RGB", im.size, "white")
                flat.paste(im, mask=im.getchannel("A"))
                im = flat
            else:
                im = im.convert("RGB")
            im.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=92)
            return out.getvalue()
    except Exception:
        return data


# ------------------------------------------------------------------ tidying what was read
# Numbers with a fixed shape: every position is known to be a letter or a digit, so the usual look-alike
# misreads (O for 0, I for 1) can be put right without guessing anything.
_TO_DIGIT = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6"})
_TO_ALPHA = str.maketrans({"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"})
_GSTIN_LIKE = re.compile(r"(?<![A-Za-z0-9])[0-9OQDIL]{2}[A-Za-z0-9]{13}(?![A-Za-z0-9])")
_PAN_LIKE = re.compile(r"(?<![A-Za-z0-9])[A-Z0-9]{5}[0-9OQDILZSBG]{4}[A-Z0-9](?![A-Za-z0-9])")


def _fix_gstin(m: re.Match) -> str:
    s = m.group(0).upper()
    if sum(c.isdigit() for c in s) < 4:
        return m.group(0)
    s = (s[:2].translate(_TO_DIGIT) + s[2:7].translate(_TO_ALPHA) + s[7:11].translate(_TO_DIGIT)
         + s[11].translate(_TO_ALPHA) + ("1" if s[12] in "IL" else s[12])
         + ("Z" if s[13] == "2" else s[13]) + s[14])
    return s if re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", s) else m.group(0)


def _fix_pan(m: re.Match) -> str:
    s = m.group(0)
    if sum(c.isdigit() for c in s[5:9]) < 2 or sum(c.isalpha() for c in s[:5]) < 3:
        return s
    fixed = s[:5].translate(_TO_ALPHA) + s[5:9].translate(_TO_DIGIT) + s[9].translate(_TO_ALPHA)
    return fixed if re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", fixed) else s


def _rupee_in_receipt(text: str) -> str:
    """Payment screenshots: "222,600" is not a way of writing a number in India (two lakh is 2,22,600), so
    the leading 2 (or 7) is the rupee sign. Backs up the picture check in the service and covers the SSH fallback."""
    low = text.lower()
    if "payment successful" not in low and "upi" not in low:
        return text
    return re.sub(r"(?<![\w,.₹])[27](\d{2},\d{3})(?![\d,])", "₹\\1", text)


def tidy(text: str) -> str:
    text = _GSTIN_LIKE.sub(_fix_gstin, text)
    text = _PAN_LIKE.sub(_fix_pan, text)
    return _rupee_in_receipt(text)


class RemoteEasyOCR:
    """Reads one image with EasyOCR on the supercomputer."""

    def __init__(self, host: str = REMOTE_HOST, timeout_s: int = 120, url: str = SERVICE_URL) -> None:
        self.host = host
        self.timeout_s = timeout_s
        self.url = url.rstrip("/")
        self._cache: "OrderedDict[str, str]" = OrderedDict()
        self._lock = threading.Lock()
        self._last_start = 0.0

    def read(self, image_path: str) -> str:
        data = prepare(Path(image_path).read_bytes())
        key = hashlib.sha256(data).hexdigest()
        with self._lock:
            if key in self._cache:  # the same picture again: answered at once
                self._cache.move_to_end(key)
                return self._cache[key]
        text = tidy(self._read(data).strip())
        if text:
            with self._lock:
                self._cache[key] = text
                while len(self._cache) > _CACHE_MAX:
                    self._cache.popitem(last=False)
        return text

    def _read(self, data: bytes) -> str:
        try:
            return self._post(data)
        except (urllib.error.URLError, OSError, ValueError):
            pass
        if self._start_service():
            try:
                return self._post(data)
            except (urllib.error.URLError, OSError, ValueError):
                pass
        return self._over_ssh(data)

    def _post(self, data: bytes) -> str:
        req = urllib.request.Request(self.url + "/ocr", data=data, headers={"Content-Type": "application/octet-stream"})
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
            return json.load(resp)["text"]

    def _healthy(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/health", timeout=3) as resp:
                return bool(json.load(resp).get("ok"))
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def _start_service(self) -> bool:
        """After a restart of the lab box the service is not running: start it, at most once in five minutes."""
        if self._healthy():
            return True
        with self._lock:
            if time.time() - self._last_start < 300:
                return False
            self._last_start = time.time()
        try:
            subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", self.host, _START_CMD],
                           capture_output=True, timeout=30)
        except (subprocess.TimeoutExpired, OSError):
            return False
        for _ in range(30):
            time.sleep(2)
            if self._healthy():
                return True
        return False

    def _over_ssh(self, data: bytes) -> str:
        try:
            proc = subprocess.run(
                ["ssh", "-o", "ConnectTimeout=15", self.host, _REMOTE_CMD],
                input=base64.b64encode(data).decode("ascii"), capture_output=True, text=True, timeout=self.timeout_s,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"OCR timed out after {self.timeout_s}s") from exc
        if proc.returncode != 0:
            raise RuntimeError(f"OCR failed: {proc.stderr[-400:]}")
        return proc.stdout.strip()


class StubOCR:
    """For tests / offline: returns preset text for a given path."""

    def __init__(self, mapping: dict[str, str]) -> None:
        self.mapping = mapping

    def read(self, image_path: str) -> str:
        return self.mapping.get(image_path, "")

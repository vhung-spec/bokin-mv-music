"""Tách nền ca sĩ: tạo mặt nạ người (alpha) từ ảnh nền, chạy ngay trên máy chủ (CPU, onnxruntime).

Mặt nạ dùng cho:
- chữ nằm SAU ca sĩ (tóc / vai che nhẹ chữ, kiểu bìa tạp chí);
- làm tối riêng nền, giữ ca sĩ sáng; viền sáng màu chữ quanh ca sĩ;
- ghép ca sĩ lên nền khác (ảnh "nền mới" tải lên);
- kiểm tra chữ đè người chính xác theo từng điểm ảnh (không chỉ khung mặt);
- cho Claude biết ca sĩ chiếm chỗ nào trên ảnh (khung + lưới 16×9) khi đề xuất bố cục.

Ảnh không rời máy chủ: không gọi dịch vụ ngoài. Model là tệp .onnx do dự án rembg (MIT) phát hành; trọng số ISNet
(DIS, Apache-2.0) và BiRefNet (MIT). Lần đầu dùng, app tự tải model từ GitHub releases của rembg vào data_dir/models
(kiểm md5), hoặc tải trước:   python -m anhbia.segment --download      (đổi model: --model birefnet-lite)

  isnet-general-use  (mặc định) 171 MB · ~1 giây / ảnh trên 4 nhân · RAM đỉnh ~0,9 GB
  birefnet-lite      214 MB · tóc / micro đẹp hơn · ~13 giây / ảnh · RAM đỉnh ~6,5 GB
  birefnet-portrait  928 MB · chuyên chân dung · chậm hơn nữa, cần máy mạnh (RAM ≥ 16 GB)
  birefnet-general   928 MB · như trên, ảnh tổng quát

Mỗi ảnh bìa: thumbnails/<id>/mask.png (PNG xám + alpha, alpha = độ che của người, rộng ≤ 2560) và cột `cutout`:
{status: pending | running | done | error, job, model, seconds, error, path, width, height, bbox, area, grid, at}.
Một luồng nền chạy lần lượt từng ảnh (model nạp một lần, nhả khỏi RAM sau `idle_unload` giây không dùng).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

from . import storage
from .config import APP_ROOT, get_settings
from .db import get_db, new_id, now
from .errors import BadRequest, NotFound

log = logging.getLogger("anhbia.segment")

BASE_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
IMAGENET = ((0.485, 0.456, 0.406), (0.229, 0.224, 0.225))
MODELS: dict[str, dict[str, Any]] = {
    "isnet-general-use": {"file": "isnet-general-use.onnx", "md5": "fc16ebd8b0c10d971d3513d564d01e29", "mb": 171,
                          "mean": (0.5, 0.5, 0.5), "std": (1.0, 1.0, 1.0), "sigmoid": False,
                          "label": "ISNet (nhanh, ~1 giây)"},
    "birefnet-lite": {"file": "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx", "md5": "4fab47adc4ff364be1713e97b7e66334",
                      "mb": 214, "mean": IMAGENET[0], "std": IMAGENET[1], "sigmoid": True,
                      "label": "BiRefNet lite (tóc đẹp hơn, ~13 giây)"},
    "birefnet-portrait": {"file": "BiRefNet-portrait-epoch_150.onnx", "md5": "c3a64a6abf20250d090cd055f12a3b67",
                          "mb": 928, "mean": IMAGENET[0], "std": IMAGENET[1], "sigmoid": True,
                          "label": "BiRefNet chân dung (cần máy mạnh)"},
    "birefnet-general": {"file": "BiRefNet-general-epoch_244.onnx", "md5": "7a35a0141cbbc80de11d9c9a28f52697",
                         "mb": 928, "mean": IMAGENET[0], "std": IMAGENET[1], "sigmoid": True,
                         "label": "BiRefNet đầy đủ (cần máy mạnh)"},
}
DEFAULTS: dict[str, Any] = {
    "enabled": True,          # tắt hẳn tính năng (thẻ "Ca sĩ" báo đang tắt)
    "auto": True,             # tự tách nền khi tạo ảnh bìa / đổi ảnh nền
    "ai": True,               # bấm "Gợi ý bố cục" khi ảnh chưa tách nền: tự tách trước rồi mới gửi Claude
    "model": "isnet-general-use",
    "models_dir": "",         # trống = data_dir/models; tương đối = so với thư mục anh-bia/
    "download": True,         # cho phép tự tải model khi chưa có
    "base_url": BASE_URL,
    "threads": 0,             # số luồng CPU cho model (0 = để onnxruntime tự chọn; -1 = nửa số lõi, chừa CPU cho
                              # trình duyệt khi app và trình duyệt chạy cùng một máy — bản Windows)
    "idle_unload": 600,       # giây rảnh trước khi nhả model khỏi RAM
}
SIZE = (1024, 1024)           # cỡ ảnh vào của cả ISNet và BiRefNet
MASK_MAX_W = 2560
GRID = (16, 9)

_Q: queue.Queue = queue.Queue()
_THREAD: threading.Thread | None = None
_START_LOCK = threading.Lock()
_DL_LOCK = threading.Lock()
_SESSION: dict[str, Any] = {}


class SegmentError(Exception):
    """Lỗi có lời nhắn cho người dùng (thiếu model, tải model lỗi…)."""


# ------------------------------------------------------------------ cấu hình, model

def cfg() -> dict:
    return {**DEFAULTS, **(get_settings().get("segment") or {})}


def model_name(c: dict | None = None) -> str:
    name = (c or cfg())["model"]
    if name not in MODELS:
        raise SegmentError(f"Model tách nền không có: {name} (chọn một trong {', '.join(MODELS)})")
    return name


def models_dir(c: dict | None = None) -> Path:
    raw = (c or cfg()).get("models_dir") or ""
    if not raw:
        return storage.data_dir() / "models"
    p = Path(raw)
    return p if p.is_absolute() else APP_ROOT / p


def model_path(name: str, c: dict | None = None) -> Path:
    return models_dir(c) / MODELS[name]["file"]


def status() -> dict:
    c = cfg()
    out: dict[str, Any] = {"enabled": bool(c["enabled"]), "auto": bool(c["auto"]), "model": c["model"]}
    if not c["enabled"]:
        return {**out, "ready": False, "status": "Tách nền đang tắt ([segment] enabled = false)"}
    try:
        name = model_name(c)
        import onnxruntime  # noqa: F401
    except SegmentError as e:
        return {**out, "ready": False, "status": str(e)}
    except ImportError:
        return {**out, "ready": False, "status": "Máy chủ chưa cài gói onnxruntime"}
    m = MODELS[name]
    have = model_path(name, c).is_file()
    msg = f"Sẵn sàng: {m['label']}" if have else (
        f"{m['label']}: lần đầu tách nền sẽ tự tải model (~{m['mb']} MB)" if c["download"]
        else f"Chưa có model {m['file']} trong {models_dir(c)}")
    return {**out, "label": m["label"], "downloaded": have, "ready": have or bool(c["download"]), "status": msg}


def _md5(p: Path) -> str:
    h = hashlib.md5()  # chỉ để kiểm tệp tải về đúng tệp rembg công bố
    with p.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def ensure_model(name: str, c: dict | None = None, progress=None) -> Path:
    """Đường dẫn model; chưa có thì tải (một luồng tải một lúc), kiểm md5, đổi tên khi xong (không để tệp dở)."""
    c = c or cfg()
    m = MODELS[name]
    dst = model_path(name, c)
    if dst.is_file():
        return dst
    if not c["download"]:
        raise SegmentError(f"Chưa có model {m['file']} trong {dst.parent} — chép tệp vào đó hoặc bật [segment] download")
    import httpx
    with _DL_LOCK:
        if dst.is_file():
            return dst
        dst.parent.mkdir(parents=True, exist_ok=True)
        for stale in dst.parent.glob(dst.name + ".*.part"):  # lần tải trước bị ngắt giữa chừng (tắt app)
            storage.remove_file(stale, quiet=True)
        tmp = dst.with_name(dst.name + f".{os.getpid()}.part")
        url = str(c["base_url"]).rstrip("/") + "/" + m["file"]
        log.info("Tải model tách nền %s (~%d MB) từ %s", name, m["mb"], url)
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, read=300)) as r:
                if r.status_code != 200:
                    raise SegmentError(f"Không tải được model tách nền ({r.status_code}) từ {url}")
                total = int(r.headers.get("content-length") or 0)
                done = 0
                with tmp.open("wb") as f:
                    for chunk in r.iter_bytes(1 << 20):
                        f.write(chunk)
                        done += len(chunk)
                        if progress:
                            progress(done, total)
            got = _md5(tmp)
            if got != m["md5"]:
                raise SegmentError(f"Model tải về bị lỗi (md5 {got}, cần {m['md5']}) — thử lại")
            os.replace(tmp, dst)
        except httpx.HTTPError as e:
            raise SegmentError(f"Không tải được model tách nền: {e}. Tải tay {url} vào {dst.parent}") from e
        finally:
            tmp.unlink(missing_ok=True)
    return dst


def threads(c: dict) -> int:
    """Số luồng cho onnxruntime: 0 = tự chọn (mọi lõi), -1 = nửa số lõi (tối thiểu 1)."""
    n = int(c.get("threads") or 0)
    return max(1, (os.cpu_count() or 2) // 2) if n < 0 else n


def _session(name: str, c: dict):
    s = _SESSION.get(name)
    if s is None:
        import onnxruntime as ort
        path = ensure_model(name, c)
        so = ort.SessionOptions()
        so.enable_cpu_mem_arena = False  # BiRefNet: RAM đỉnh 12 GB -> 6,5 GB; ISNet ~0,9 GB
        n = threads(c)
        if n > 0:
            so.intra_op_num_threads = n
        s = ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])
        _SESSION.clear()  # đổi model: nhả model cũ
        _SESSION[name] = s
    return s


def unload() -> None:
    _SESSION.clear()


# ------------------------------------------------------------------ tách nền

def preprocess(img: Image.Image, spec: dict):
    """Như rembg: thu về 1024×1024 (LANCZOS), chia cho giá trị lớn nhất, trừ mean / chia std, NCHW float32."""
    import numpy as np
    px = np.asarray(img.convert("RGB").resize(SIZE, Image.LANCZOS), dtype=np.float32)
    px = px / max(float(px.max()), 1e-6)
    x = (px - np.asarray(spec["mean"], np.float32)) / np.asarray(spec["std"], np.float32)
    return x.transpose(2, 0, 1)[None].astype(np.float32)


def postprocess(out, spec: dict, size: tuple[int, int]) -> Image.Image:
    import numpy as np
    p = np.asarray(out, dtype=np.float32).reshape(out.shape[-2], out.shape[-1])
    if spec["sigmoid"]:
        p = 1.0 / (1.0 + np.exp(-p))
    lo, hi = float(p.min()), float(p.max())
    p = (p - lo) / (hi - lo) if hi > lo else np.zeros_like(p)
    return Image.fromarray((p * 255).astype("uint8"), "L").resize(size, Image.LANCZOS)


def predict(img: Image.Image) -> Image.Image:
    """Mặt nạ người (L, 0–255) cùng cỡ với img."""
    c = cfg()
    name = model_name(c)
    spec = MODELS[name]
    s = _session(name, c)
    out = s.run(None, {s.get_inputs()[0].name: preprocess(img, spec)})[0]
    return postprocess(out, spec, img.size)


def mask_stats(mask: Image.Image) -> dict:
    """Khung người (0–1, alpha ≥ 50 %), tỉ lệ diện tích, lưới 16×9 (mỗi ô một chữ số 0–9 = độ che, hàng trên trước)."""
    import numpy as np
    small = mask.resize((min(mask.width, 640), max(1, round(mask.height * min(mask.width, 640) / mask.width))),
                        Image.BILINEAR)
    a = np.asarray(small) >= 128
    h, w = a.shape
    out: dict[str, Any] = {"area": round(float(a.mean()), 4), "bbox": None}
    if a.any():
        ys, xs = np.nonzero(a)
        out["bbox"] = {"x": round(xs.min() / w, 4), "y": round(ys.min() / h, 4),
                       "w": round((xs.max() + 1 - xs.min()) / w, 4), "h": round((ys.max() + 1 - ys.min()) / h, 4)}
    g = np.asarray(mask.resize(GRID, Image.BOX), dtype=np.float32) / 255
    out["grid"] = ["".join(str(min(9, int(round(v * 9)))) for v in row) for row in g]
    return out


def save_mask(mask: Image.Image, dst: Path) -> tuple[int, int]:
    """PNG xám + alpha (xám = 0, alpha = mặt nạ): trình duyệt dùng thẳng làm lớp cắt (destination-in)."""
    if mask.width > MASK_MAX_W:
        mask = mask.resize((MASK_MAX_W, max(1, round(mask.height * MASK_MAX_W / mask.width))), Image.LANCZOS)
    Image.merge("LA", (Image.new("L", mask.size, 0), mask)).save(dst, "PNG", compress_level=6)
    return mask.size


# ------------------------------------------------------------------ bản ghi

def _row(tid: str) -> dict:
    t = get_db().get("thumbnails", tid)
    if not t or t.get("deleted"):
        raise NotFound("Không có ảnh bìa này")
    return t


def _mask_file(tid: str) -> Path:
    return storage.data_dir() / "thumbnails" / tid / "mask.png"


def _set(tid: str, job: str, vals: dict) -> bool:
    """Ghi trạng thái nếu công việc vẫn là công việc mới nhất của ảnh bìa (đổi ảnh nền giữa chừng -> bỏ kết quả cũ)."""
    db = get_db()
    with db.lock:
        t = db.get("thumbnails", tid)
        cur = (t or {}).get("cutout") or {}
        if not t or cur.get("job") != job:
            return False
        db.update("thumbnails", tid, {"cutout": {**cur, **vals}})
        return True


def public(t: dict) -> dict:
    c = t.get("cutout") or {}
    if not c.get("status"):
        return {}
    out = {k: c.get(k) for k in ("status", "model", "seconds", "error", "width", "height", "bbox", "area", "at")}
    p = storage.abs_path(c.get("path")) if c.get("path") else None
    if p and p.is_file():
        out["url"] = f"{storage.media_url(c['path'])}?v={p.stat().st_mtime_ns // 1_000_000}"
    return {k: v for k, v in out.items() if v is not None}


def for_claude(t: dict) -> dict | None:
    c = t.get("cutout") or {}
    if c.get("status") != "done" or not c.get("bbox"):
        return None
    return {"khung": c["bbox"], "ti_le_dien_tich": c.get("area"), "luoi_16x9": c.get("grid")}


def schedule(tid: str, keep: bool = False) -> dict:
    """Đưa ảnh bìa vào hàng tách nền. keep: giữ mặt nạ cũ cho tới khi có mặt nạ mới (tách lại trên cùng ảnh nền)."""
    c = cfg()
    if not c["enabled"]:
        raise BadRequest("Tách nền đang tắt — quản trị bật ở [segment] trong config.toml")
    try:
        name = model_name(c)
    except SegmentError as e:
        raise BadRequest(str(e)) from e
    job = new_id("seg")
    if not keep:  # mặt nạ cũ không còn khớp ảnh nền (Windows: tệp đang mở thì bỏ qua, mặt nạ mới sẽ ghi đè)
        storage.remove_file(_mask_file(tid), quiet=True)
    db = get_db()
    with db.lock:
        t = _row(tid)
        old = t.get("cutout") or {}
        kept = {k: old[k] for k in ("path", "width", "height", "bbox", "area", "grid") if keep and k in old}
        db.update("thumbnails", tid, {"cutout": {**kept, "status": "pending", "job": job, "model": name, "at": now()}})
    _Q.put((tid, job))
    start()
    return _row(tid)


def ensure_for_ai(tid: str, on_wait=None, timeout: float = 240.0) -> None:
    """Trước khi nhờ Claude gợi ý: ảnh bìa chưa tách nền ca sĩ thì tự tách (nếu máy chủ bật [segment] ai) và chờ xong —
    có mặt nạ người Claude mới biết chính xác tóc / vai / micro ở đâu, và được đề xuất đổi nền, dời / phóng / lật ca sĩ.
    Đang tách (tự tách khi tạo ảnh) thì chờ cho xong. Tách lỗi lần trước / tắt / chưa có model: gửi Claude luôn, không tách.
    on_wait(): gọi một lần khi bắt đầu phải chờ (trang báo "Đang tách nền ca sĩ…")."""
    c = cfg()
    if not c["enabled"] or not c.get("ai", True):
        return
    cur = (_row(tid).get("cutout") or {}).get("status")
    if cur in ("done", "error"):
        return
    if cur not in ("pending", "running"):
        st = status()
        if not st.get("ready"):
            return
        try:
            schedule(tid)
        except BadRequest:
            return
    if on_wait:
        on_wait()
    end = time.time() + timeout
    while time.time() < end:
        if ((_row(tid).get("cutout") or {}).get("status")) not in ("pending", "running"):
            return
        time.sleep(0.3)
    log.warning("Tách nền %s quá %d giây — gửi Claude không có mặt nạ người", tid, timeout)


def background_changed(tid: str) -> None:
    """Ảnh nền mới: tự tách lại (nếu bật auto), không thì bỏ mặt nạ cũ (không còn khớp)."""
    c = cfg()
    if c["enabled"] and c["auto"]:
        schedule(tid)
        return
    get_db().update("thumbnails", tid, {"cutout": {}})
    storage.remove_file(_mask_file(tid), quiet=True)


def new_thumbnail(tid: str) -> None:
    c = cfg()
    if c["enabled"] and c["auto"]:
        schedule(tid)


def copy_to(src: dict, dst_dir: Path) -> dict:
    """Nhân bản ảnh bìa: chép mặt nạ đã xong; đang chạy / lỗi thì bản mới chưa có (tách lại sau)."""
    c = src.get("cutout") or {}
    p = storage.abs_path(c.get("path")) if c.get("path") else None
    if c.get("status") != "done" or not p or not p.is_file():
        return {}
    shutil.copy2(p, dst_dir / "mask.png")
    return {**c, "path": storage.rel(dst_dir / "mask.png"), "job": new_id("seg")}


def run_job(tid: str, job: str) -> None:
    t = get_db().get("thumbnails", tid)
    if not t or t.get("deleted") or (t.get("cutout") or {}).get("job") != job:
        return
    if not _set(tid, job, {"status": "running", "error": None}):
        return
    t0 = time.time()
    staging = _mask_file(tid).with_name(f"mask.{job}.png")
    try:
        src = storage.abs_path(t.get("background"))
        if not src or not src.is_file():
            raise SegmentError("Ảnh bìa thiếu ảnh nền")
        with Image.open(src) as im:
            img = im.convert("RGB")
        mask = predict(img)
        stats = mask_stats(mask)
        size = save_mask(mask, staging)
        db = get_db()
        with db.lock:
            cur = (db.get("thumbnails", tid) or {}).get("cutout") or {}
            if cur.get("job") != job:
                return
            storage.replace_file(staging, _mask_file(tid))
            _set(tid, job, {"status": "done", "path": storage.rel(_mask_file(tid)), "width": size[0],
                            "height": size[1], **stats, "seconds": round(time.time() - t0, 1), "error": None,
                            "model": cfg()["model"], "at": now()})
        log.info("Tách nền %s: %.1f giây, người chiếm %.0f %% ảnh", tid, time.time() - t0, stats["area"] * 100)
    except Exception as e:
        msg = str(e) if isinstance(e, SegmentError) else f"Lỗi tách nền: {type(e).__name__}: {str(e)[:200]}"
        log.warning("Tách nền %s lỗi: %s", tid, msg, exc_info=not isinstance(e, SegmentError))
        _set(tid, job, {"status": "error", "error": msg, "seconds": round(time.time() - t0, 1)})
    finally:
        storage.remove_file(staging, quiet=True)


# ------------------------------------------------------------------ luồng nền

def _worker() -> None:
    while True:
        try:
            tid, job = _Q.get(timeout=max(5.0, float(cfg().get("idle_unload") or 600)))
        except queue.Empty:
            if _SESSION:
                log.info("Tách nền: rảnh lâu, nhả model khỏi RAM")
                unload()
            continue
        try:
            run_job(tid, job)
        except Exception:  # luồng nền không được chết
            log.exception("Tách nền %s lỗi", tid)
        finally:
            _Q.task_done()


def start(requeue: bool = False) -> None:
    """Chạy luồng nền (một lần). requeue: đưa lại các ảnh đang chờ / đang chạy dở (máy chủ khởi động lại)."""
    global _THREAD
    with _START_LOCK:
        if _THREAD is None or not _THREAD.is_alive():
            _THREAD = threading.Thread(target=_worker, name="anhbia-segment", daemon=True)
            _THREAD.start()
    if requeue and cfg()["enabled"]:
        rows = get_db().execute("SELECT id, cutout FROM thumbnails WHERE deleted=0 AND "
                                "json_extract(cutout, '$.status') IN ('pending', 'running')")
        for r in rows:
            job = (json.loads(r["cutout"] or "{}") or {}).get("job")
            if job:
                _Q.put((r["id"], job))


def wait_idle(timeout: float = 30.0) -> bool:
    """Chờ hàng tách nền chạy hết (dùng trong test / công cụ dòng lệnh)."""
    end = time.time() + timeout
    while _Q.unfinished_tasks:
        if time.time() > end:
            return False
        time.sleep(0.02)
    return True


# ------------------------------------------------------------------ dòng lệnh

def _cli() -> None:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m anhbia.segment",
                                 description="Tải model tách nền, hoặc thử tách nền một ảnh.")
    ap.add_argument("--download", action="store_true", help="tải model (theo [segment] model hoặc --model)")
    ap.add_argument("--model", choices=list(MODELS), help="model (mặc định theo config.toml)")
    ap.add_argument("image", nargs="?", help="ảnh để thử tách nền")
    ap.add_argument("out", nargs="?", help="tệp PNG kết quả (người trên nền trong suốt)")
    a = ap.parse_args()
    s = get_settings()
    if a.model:
        s.data.setdefault("segment", {})["model"] = a.model
    c = cfg()
    name = model_name(c)
    if a.download:
        last = [0.0]

        def prog(done, total):
            if time.time() - last[0] > 1 or done == total:
                last[0] = time.time()
                print(f"\r{done / 1e6:.0f}/{total / 1e6:.0f} MB", end="", flush=True)
        p = ensure_model(name, c, prog)
        print(f"\nModel {name}: {p}")
    if a.image:
        with Image.open(a.image) as im:
            img = im.convert("RGB")
        t0 = time.time()
        mask = predict(img)
        print(f"Tách nền {a.image}: {time.time() - t0:.1f} giây ({name}); {mask_stats(mask)}")
        if a.out:
            rgba = img.copy()
            rgba.putalpha(mask)
            rgba.save(a.out)
            print(f"Đã lưu {a.out}")
    if not a.download and not a.image:
        ap.print_help()


if __name__ == "__main__":
    _cli()

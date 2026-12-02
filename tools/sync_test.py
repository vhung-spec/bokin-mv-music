"""Kiểm tra đồng bộ hình/nhạc với bài ~4 phút và media có sẵn (không cần AI).

- Mỗi cảnh dùng một ảnh màu khác nhau có số cảnh (media "có sẵn" tải lên qua API).
- Vài cảnh dùng clip có sẵn: clip dài hơn cảnh (cắt đoạn trích), ngắn hơn (giữ khung cuối /
  làm chậm), 30 fps, 4:3 (cắt vùng 16:9), và có tiếng (phải bị loại).
- Xuất MV, rồi kiểm tra:
  1) ffprobe: 1920x1080, 24 fps, H.264/AAC, lệch thời lượng hình-nhạc ≤ 1 khung;
  2) điểm cắt đầu/giữa/cuối: khung F-1 mang màu cảnh trước, khung F mang màu cảnh sau (đúng tới từng khung);
  3) tiếng: tương quan chéo giữa tiếng trong MP4 và nhạc gốc ở đầu/giữa/cuối -> độ lệch (ms).

Chạy: python tools/sync_test.py --base http://127.0.0.1:8000 --out docs/nghiem_thu/dong_bo_4phut.json
"""
from __future__ import annotations

import argparse
import colorsys
import json
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FPS = 24


def api(base, method, path, **kw):
    r = httpx.request(method, base + path, timeout=900, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"{path}: {r.status_code} {r.text[:300]}")
    return r.json()


def color(i: int) -> tuple[int, int, int]:
    h = (i * 0.137) % 1.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.85, 0.95)
    return int(r * 255), int(g * 255), int(b * 255)


def card(i: int, path: Path, size=(1920, 1080)):
    im = Image.new("RGB", size, color(i))
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 260)
    except OSError:
        f = ImageFont.load_default()
    d.text((size[0] // 2 - 200, size[1] // 2 - 150), f"{i:02d}", font=f, fill=(255, 255, 255))
    im.save(path)


def make_clip(path: Path, seconds: float, w: int, h: int, fps: int, with_audio: bool, hue: int):
    c = "#%02x%02x%02x" % color(hue)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={c}:s={w}x{h}:r={fps}:d={seconds}",
           "-f", "lavfi", "-i", f"testsrc2=s={w // 3}x{h // 3}:r={fps}:d={seconds}"]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=1000:duration={seconds}"]
    cmd += ["-filter_complex", "[0:v][1:v]overlay=20:20[v]", "-map", "[v]"]
    if with_audio:
        cmd += ["-map", "2:a", "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)


def frame_rgb(video: Path, n: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"select=eq(n\\,{n}),scale=64:36",
                          "-vframes", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(36, 64, 3).astype(float)
    return a[18:36, 32:64].reshape(-1, 3).mean(0)  # góc dưới phải (tránh chữ số)


def decode(path: Path, sr=8000) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "a:0", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def lag_ms(a: np.ndarray, b: np.ndarray, t: float, sr=8000, win=6.0, maxlag=0.25) -> float:
    s = int(t * sr)
    x = a[s:s + int(win * sr)]
    m = int(maxlag * sr)
    best, arg = -1e9, 0
    for L in range(-m, m + 1):
        y = b[s + L:s + L + len(x)]
        if len(y) < len(x):
            continue
        v = float(np.dot(x, y) / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9))
        if v > best:
            best, arg = v, L
    return round(arg / sr * 1000, 2), round(best, 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default=str(ROOT / "docs" / "nghiem_thu" / "dong_bo_4phut.json"))
    a = ap.parse_args()
    B = a.base.rstrip("/")
    rep: dict = {}
    T = time.time()
    st = api(B, "POST", "/api/projects", json={"name": "Kiểm tra đồng bộ 4 phút", "brief": {"idea": "Bài dài, media có sẵn", "mv_type": "Phong cảnh"}})
    pid = st["project"]["id"]
    with open(ROOT / "samples" / "que_nha_4phut.mp3", "rb") as f:
        st = api(B, "POST", f"/api/projects/{pid}/audio", files={"file": ("que_nha_4phut.mp3", f, "audio/mpeg")})
    api(B, "PUT", f"/api/projects/{pid}/lyrics", json={"raw": (ROOT / "samples" / "que_nha_4phut.lrc").read_text(encoding="utf-8")})
    st = api(B, "POST", f"/api/projects/{pid}/scenes/segment", json={})
    scenes = st["scenes"]
    dur = st["project"]["audio"]["duration"]
    rep["thoi_luong_nhac"] = dur
    rep["so_canh"] = len(scenes)
    tmp = Path(tempfile.mkdtemp())
    for s in scenes:
        p = tmp / f"c{s['index']:02d}.png"
        card(s["index"], p)
        with open(p, "rb") as f:
            st = api(B, "POST", f"/api/projects/{pid}/scenes/{s['id']}/images/upload", files={"file": (p.name, f, "image/png")})
        sc = next(x for x in st["scenes"] if x["id"] == s["id"])
        api(B, "POST", f"/api/projects/{pid}/scenes/{s['id']}/images/{sc['images'][0]['id']}/approve")
    # clip có sẵn ở vài cảnh (không nằm cạnh các điểm cắt dùng để đo)
    n = len(scenes)
    probe_cuts = [1, n // 2, n - 1]  # đo điểm cắt giữa cảnh k và k+1 (chỉ số 0)
    avoid = {k for c in probe_cuts for k in (c - 1, c)}
    clip_cases = [("dai_hon_canh_30fps_co_tieng", 1.6, 1280, 720, 30, True, {"source_in": 0.5}),
                  ("ngan_hon_giu_khung_cuoi", 0.5, 1280, 720, 24, False, {"mode": "freeze"}),
                  ("ngan_hon_lam_cham", 0.6, 1920, 1080, 25, False, {"mode": "slow"}),
                  ("ti_le_4_3_cat_vung", 1.2, 1440, 1080, 24, False, {}),]
    targets = [i for i in range(3, n - 3) if i not in avoid][::max(1, (n - 6) // 6)][:len(clip_cases)]
    rep["canh_dung_clip"] = []
    for (name, ratio, w, h, fps, aud, fit), i in zip(clip_cases, targets):
        s = scenes[i]
        secs = round((s["end"] - s["start"]) * ratio, 2)
        cp = tmp / f"{name}.mp4"
        make_clip(cp, secs, w, h, fps, aud, s["index"])
        with open(cp, "rb") as f:
            st = api(B, "POST", f"/api/projects/{pid}/scenes/{s['id']}/clips/upload", files={"file": (cp.name, f, "video/mp4")})
        sc = next(x for x in st["scenes"] if x["id"] == s["id"])
        api(B, "POST", f"/api/projects/{pid}/scenes/{s['id']}/clips/approve", json={"clip_id": sc["clips"][0]["id"]})
        data = {"fit": fit} if fit else {}
        if name.startswith("ti_le_4_3"):
            data["crop"] = {"x": 0.0, "y": 0.0, "w": 1.0}  # giữ phần trên
        if data:
            api(B, "PATCH", f"/api/projects/{pid}/scenes/{s['id']}", json={"data": data})
        rep["canh_dung_clip"].append({"canh": s["number"], "loai": name, "clip_giay": secs, "canh_giay": round(s["end"] - s["start"], 3)})
    t0 = time.time()
    j = api(B, "POST", f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": uuid.uuid4().hex})
    while True:
        jj = api(B, "GET", f"/api/jobs/{j['id']}")
        if jj["status"] in ("succeeded", "failed"):
            break
        time.sleep(2)
    if jj["status"] != "succeeded":
        raise SystemExit(jj.get("error"))
    st = api(B, "GET", f"/api/projects/{pid}")
    ex = st["exports"][0]
    rep["file"] = ex["path"]
    rep["thoi_gian_xuat_giay"] = round(time.time() - t0, 1)
    rep["ffprobe"] = ex["report"]["checks"]
    rep["ffprobe_dat"] = ex["report"]["ok"]
    out_mp4 = Path(st["project"]["audio"]["path"]).parent  # chỉ để lấy data dir
    data_dir = Path(httpx.get(B + "/api/settings").json()["data_dir"])
    mp4 = data_dir / ex["path"]
    cuts = []
    for k in probe_cuts:
        a_, b_ = scenes[k - 1], scenes[k]
        F = int(round(b_["start"] * FPS))
        before, at = frame_rgb(mp4, F - 1), frame_rgb(mp4, F)
        ca, cb = np.array(color(a_["index"])), np.array(color(b_["index"]))
        ok = np.linalg.norm(before - ca) < 40 and np.linalg.norm(at - cb) < 40
        cuts.append({"giua_canh": f"{a_['number']}→{b_['number']}", "thoi_diem_s": b_["start"], "khung_du_kien": F,
                     "khung_F-1_dung_mau_canh_truoc": bool(np.linalg.norm(before - ca) < 40),
                     "khung_F_dung_mau_canh_sau": bool(np.linalg.norm(at - cb) < 40), "dat": bool(ok)})
    rep["diem_cat"] = cuts
    orig = decode(data_dir / st["project"]["audio"]["path"])
    expo = decode(mp4)
    rep["do_lech_tieng"] = []
    for t in (5.0, dur / 2, dur - 12):
        lag, corr = lag_ms(orig, expo, t)
        rep["do_lech_tieng"].append({"tai_giay": round(t, 1), "lech_ms": lag, "tuong_quan": corr})
    rep["tieng_lien_tuc_dat"] = all(abs(x["lech_ms"]) <= 1000 / FPS and x["tuong_quan"] > 0.9 for x in rep["do_lech_tieng"])
    rep["tong_dat"] = rep["ffprobe_dat"] and all(c["dat"] for c in cuts) and rep["tieng_lien_tuc_dat"]
    rep["tong_giay"] = round(time.time() - T, 1)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

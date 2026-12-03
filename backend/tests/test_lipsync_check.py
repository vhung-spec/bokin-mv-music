"""Kiểm tra hát nhép tự động trên media TỔNG HỢP (tạo ngay trong test bằng numpy + OpenCV + FFmpeg).

- Audio: các "âm tiết" là chuỗi xung âm điều hòa 200–300 Hz, nhịp không đều, có đoạn hát nhanh
  và 1 giây im lặng (~8 giây).
- Video 24 khung/giây: mặt vẽ đơn giản (đầu elip, hai mắt), miệng elip có độ cao theo đường bao
  audio trễ một số khung đã biết. Bộ dò Haar không nhận ra hình vẽ nên test truyền face_box.
"""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from bokin import lipsync_check as L

FPS = 24
SR = 16000
DUR = 8.0
W, H = 320, 240
CX, CY = 160.0, 118.0
PRE_ROLL = 1.0            # audio có 1 giây đầu không thuộc clip → kiểm tra audio_start
FACE_BOX = ((CX - 70) / W, (CY - 80) / H, 140 / W, 160 / H)
SKIN, DARK, BG = 185, 40, 95


def _syllables(rng) -> list[tuple[float, float, float]]:
    """(bắt đầu, độ dài, biên độ) của các âm tiết trong 8 giây clip."""
    out, t = [], 0.3
    while t < 3.0:                       # hát bình thường, nhịp không đều
        d = rng.uniform(0.15, 0.45)
        out.append((t, d, rng.uniform(0.55, 1.0)))
        t += d + rng.uniform(0.05, 0.22)
    t = max(t, 3.05)
    while t < 4.3:                       # đoạn hát nhanh
        d = rng.uniform(0.07, 0.11)
        out.append((t, d, rng.uniform(0.5, 1.0)))
        t += d + rng.uniform(0.04, 0.07)
    t = max(t, 4.3) + 1.0                # 1 giây im lặng
    while t < DUR - 0.3:
        d = rng.uniform(0.15, 0.4)
        out.append((t, d, rng.uniform(0.55, 1.0)))
        t += d + rng.uniform(0.05, 0.2)
    return out


def _envelope(sylls, t: np.ndarray) -> np.ndarray:
    env = np.zeros_like(t)
    for s, d, a in sylls:
        att, rel = min(0.03, d / 3), min(0.05, d / 3)
        x = t - s
        e = np.where((x >= 0) & (x < d), 1.0, 0.0)
        up = (x >= 0) & (x < att)
        e[up] = np.sin(0.5 * np.pi * x[up] / att) ** 2
        dn = (x >= d - rel) & (x < d)
        e[dn] = np.sin(0.5 * np.pi * (d - x[dn]) / rel) ** 2
        env = np.maximum(env, a * e)
    return env


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    root = tmp_path_factory.mktemp("lipsync")
    rng = np.random.default_rng(7)
    sylls = _syllables(rng)
    # audio: 1 giây "nhạc dạo" (âm tiết khác) + 8 giây đoạn clip
    pre = [(s, d, a) for s, d, a in _syllables(np.random.default_rng(99)) if s + d < PRE_ROLL - 0.05]
    total = PRE_ROLL + DUR + 0.5
    ta = np.arange(int(total * SR)) / SR
    env_a = np.maximum(_envelope(pre, ta), _envelope(sylls, ta - PRE_ROLL))
    f0 = np.full_like(ta, 220.0)
    for s, d, _ in sylls:
        f0[(ta - PRE_ROLL >= s) & (ta - PRE_ROLL < s + d)] = rng.uniform(200, 300)
    ph = 2 * np.pi * np.cumsum(f0) / SR
    tone = sum(amp * np.sin(h * ph) for h, amp in ((1, 1.0), (2, 0.5), (3, 0.3), (4, 0.2)))
    y = 0.25 * env_a * tone + 0.002 * rng.standard_normal(len(ta))
    wav = root / "giong.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    def env_fn(t):
        return _envelope(sylls, np.atleast_1d(np.asarray(t, float)))
    return {"root": root, "wav": wav, "env": env_fn}


def _encode(frames, path: Path):
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}",
                        "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-pix_fmt", "yuv420p", str(path)], input=np.ascontiguousarray(frames).tobytes(),
                       capture_output=True)
    assert p.returncode == 0, p.stderr.decode()[-400:]
    return path


def _ell(img, cx, cy, ax, ay, color):
    s = 16      # tọa độ lẻ điểm ảnh (shift=4) để chuyển động mượt
    cv2.ellipse(img, (int(round(cx * s)), int(round(cy * s))), (int(round(ax * s)), int(round(ay * s))),
                0, 0, 360, color, -1, cv2.LINE_AA, 4)


def _face_video(media, name, lag_of=lambda i: 0.0, mouth=True, bob=0.0, static=False, seed=1, env=None):
    """Vẽ clip mặt. lag_of(i) = số khung miệng trễ sau tiếng tại khung i (dương = hình chậm hơn tiếng).
    env: đường bao điều khiển miệng (mặc định = đường bao của chính audio)."""
    path = media["root"] / f"{name}.mp4"
    if path.exists():           # cùng tên = cùng cấu hình → dùng lại giữa các test
        return path
    rng = np.random.default_rng(seed)
    mouth_env = env or media["env"]
    n = int(DUR * FPS)
    yy, xx = np.mgrid[0:H, 0:W]
    bg = (BG + 25 * np.sin(xx / 37.0) * np.cos(yy / 29.0)).astype(np.float32)
    frames = np.empty((n, H, W), np.uint8)
    for i in range(n):
        env_now = float(media["env"](i / FPS)[0])
        h = 0.6 if static else float(mouth_env((i - lag_of(i)) / FPS)[0])
        dx, dy = (4.0 * bob * env_now, -9.0 * bob * env_now)
        img = bg.copy()
        _ell(img, CX + dx, CY + dy, 66, 84, SKIN)                       # đầu
        for ex in (-27, 27):                                               # mắt + lông mày
            _ell(img, CX + ex + dx, CY - 26 + dy, 10, 6, DARK)
            _ell(img, CX + ex + dx, CY - 40 + dy, 13, 2.5, 70)
        _ell(img, CX + dx, CY + 8 + dy, 5, 9, 150)                        # mũi
        mh = (2.5 + 17.0 * h) if mouth else 2.0
        _ell(img, CX + dx, CY + 42 + dy, 26, mh, DARK)                     # miệng
        img += rng.normal(0, 2.0, img.shape).astype(np.float32)           # nhiễu cảm biến nhẹ
        frames[i] = np.clip(img, 0, 255).astype(np.uint8)
    return _encode(frames, media["root"] / f"{name}.mp4")


def _run(media, video, **kw):
    return L.analyze_clip(video, media["wav"], audio_start=PRE_ROLL, face_box=FACE_BOX, **kw)


def test_lag_video_cham_hon_tieng(media):
    r = _run(media, _face_video(media, "lag3", lag_of=lambda i: 3.0))
    assert r["fps"] == pytest.approx(24.0)
    assert r["frames"] == 192
    assert abs(r["lag_frames"] - 3) <= 1, r
    assert r["lag_ms"] == pytest.approx(125.0, abs=45.0)
    assert r["verdict"] == "lech_deu", r
    assert r["corr"] > r["corr_at_zero"] and r["corr"] > 0.5
    assert "SỚM LÊN" in r["message"] and str(r["lag_frames"]) in r["message"]


def test_lag_video_nhanh_hon_tieng(media):
    r = _run(media, _face_video(media, "lead3", lag_of=lambda i: -3.0))
    assert abs(r["lag_frames"] + 3) <= 1, r
    assert r["verdict"] == "lech_deu", r
    assert "MUỘN LẠI" in r["message"]


def test_khop_moi(media):
    r = _run(media, _face_video(media, "sync0"))
    assert abs(r["lag_frames"]) <= 1, r
    assert r["verdict"] == "ok", r
    assert r["corr"] > 0.6 and r["mouth_activity"] >= L.ACTIVITY_MIN
    # face_box dạng dict cũng được; audio_start vượt quá cuối bài → không có giọng → không kết luận lệch
    r2 = L.analyze_clip(media["root"] / "sync0.mp4", media["wav"], audio_start=30.0,
                        face_box=dict(zip("xywh", FACE_BOX)))
    assert r2["verdict"] == "khong_khop" and r2["lag_frames"] is None, r2
    assert "không có giọng" in r2["message"]


def test_hat_bai_khac(media):
    """Miệng mấp máy rõ nhưng theo một câu hát khác → tương quan thấp → "khong_khop", không gợi ý dịch."""
    other = _syllables(np.random.default_rng(2024))
    r = _run(media, _face_video(media, "other", env=lambda t: _envelope(other, np.atleast_1d(np.asarray(t, float)))))
    assert r["mouth_activity"] >= L.ACTIVITY_MIN, r
    assert r["verdict"] == "khong_khop", r
    assert r["lag_frames"] is None and r["corr"] < L.CORR_MIN


def test_chi_lac_dau(media):
    """Đầu nhấp nhô theo nhạc nhưng miệng ngậm → không coi là hát nhép."""
    r = _run(media, _face_video(media, "bob", mouth=False, bob=1.0))
    assert r["head_motion"] > 0.5, r
    assert r["verdict"] == "chi_chuyen_dong_dau", r


def test_hat_kem_lac_dau(media):
    """Vừa hát vừa nhấp nhô đầu: bù chuyển động đầu xong vẫn đo đúng độ lệch."""
    r = _run(media, _face_video(media, "bob_lag2", lag_of=lambda i: 2.0, bob=1.0))
    assert abs(r["lag_frames"] - 2) <= 1, r
    assert r["verdict"] in ("lech_deu", "ok"), r


def test_clip_dung_yen(media):
    """Clip tĩnh (miệng hé cố định, không chuyển động) → "chi_chuyen_dong_dau" (không có cử động miệng)."""
    r = _run(media, _face_video(media, "static", static=True))
    assert r["verdict"] == "chi_chuyen_dong_dau", r
    assert r["mouth_activity"] < L.ACTIVITY_MIN and r["lag_frames"] is None


def test_troi_dan(media):
    """Lệch tăng tuyến tính 0 → 4 khung. Mỗi đoạn đo được độ lệch TRUNG BÌNH của đoạn (~0,7 / 2 / 3,3) nên
    drift_frames (lớn nhất − nhỏ nhất) ≈ 2,7; drift_end_to_end_frames (ngoại suy ra cả clip) ≈ 4."""
    n = int(DUR * FPS)
    video = _face_video(media, "drift", lag_of=lambda i: 4.0 * i / (n - 1))
    d = L.check_drift(video, media["wav"], audio_start=PRE_ROLL, face_box=FACE_BOX)
    assert len(d["windows"]) == 3
    lags = [w["lag_exact"] for w in d["windows"]]
    assert lags[0] < lags[1] < lags[2], d
    assert d["drift_end_to_end_frames"] >= 3.0, d
    assert d["drift_frames"] >= L.DRIFT_WARN, d
    assert d["verdict"] == "troi_dan", d


def test_khong_troi(media):
    d = L.check_drift(_face_video(media, "lag3", lag_of=lambda i: 3.0), media["wav"], audio_start=PRE_ROLL,
                      face_box=FACE_BOX)
    assert d["verdict"] == "on_dinh", d
    assert d["drift_frames"] < L.DRIFT_WARN
    assert all(abs(w["lag_frames"] - 3) <= 1 for w in d["windows"]), d


def test_khong_thay_mat(media):
    n = int(DUR * FPS)
    yy, xx = np.mgrid[0:H, 0:W]
    frames = np.empty((n, H, W), np.uint8)
    for i in range(n):
        img = (110 + 50 * np.sin((xx + 3 * i) / 23.0) * np.cos(yy / 31.0)).astype(np.float32)
        cv2.rectangle(img, (40 + i % 60, 50), (120 + i % 60, 110), 200, -1)
        frames[i] = np.clip(img, 0, 255).astype(np.uint8)
    video = _encode(frames, media["root"] / "noface.mp4")
    r = L.analyze_clip(video, media["wav"], audio_start=PRE_ROLL)
    assert r["verdict"] == "khong_thay_mat" and r["face_box"] is None and r["lag_frames"] is None
    d = L.check_drift(video, media["wav"], audio_start=PRE_ROLL)
    assert d["verdict"] == "khong_thay_mat"

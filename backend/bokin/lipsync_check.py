"""Kiểm tra hát nhép (lip-sync) tự động — chỉ là GỢI Ý cho người duyệt, không phải phán quyết cuối.

Ý tưởng: so khẩu hình (vùng miệng trong video) với đường bao năng lượng giọng hát (audio gốc),
tìm độ lệch thời gian cho tương quan cao nhất.

- analyze_clip(): ước lượng độ lệch đều giữa hình và tiếng (tính bằng KHUNG HÌNH) để người dựng dịch
  clip hát nhép; phát hiện clip chỉ có đầu/máy quay chuyển động mà miệng không mấp máy.
- check_drift(): đo độ lệch ở từng đoạn (đầu/giữa/cuối) để phát hiện lệch trôi dần (drift).

Cách làm (chỉ cần FFmpeg + numpy + OpenCV, không dùng mô hình học sâu):
1. Tìm mặt: dùng face_box người dùng đưa (tọa độ tương đối 0..1) hoặc bộ dò Haar mặt nhìn thẳng của
   OpenCV trên vài khung đầu clip, lấy trung vị.
2. Giải mã cả clip nhưng chỉ cắt vùng quanh mặt (ảnh xám, mặt ~120 px) để đủ chi tiết vùng miệng.
3. Bám chuyển động đầu/máy quay bằng tương quan pha (phase correlation) trên vùng trên của mặt
   (trán, mắt); vùng miệng (35% dưới, 60% giữa của khung mặt) được dời theo trước khi so sánh, nên
   đầu lắc lư hay máy quay lia không bị tính là "miệng mấp máy".
4. Tín hiệu miệng mỗi khung:
   - độ mở miệng: "khối lượng tối" trong vùng miệng (khoang miệng tối hơn da);
   - chuyển động miệng: trung bình |hiệu khung| vùng miệng TRỪ đi |hiệu khung| vùng trán/mắt
     (phần chuyển động còn sót của đầu, nhiễu nén, đổi sáng).
5. Tiếng: năng lượng dải 150–4000 Hz theo từng khung hình (cửa sổ Hann 2 khung, tâm tại thời điểm
   khung), chuẩn hóa. Nên đưa giọng hát đã tách (vocal stem) nếu có; dùng bản mix đầy đủ vẫn chạy
   nhưng trống/nhạc cụ làm tương quan thấp hơn.
6. Tương quan chéo (đã chuẩn hóa z) giữa độ mở miệng ↔ năng lượng tiếng và chuyển động miệng ↔ biến
   thiên năng lượng tiếng, lấy trung bình hai đường, tìm đỉnh trong [-max_lag_frames, +max_lag_frames]
   rồi nội suy parabol để có độ lệch lẻ khung (lag_ms).
7. Mức "ăn may": xoay vòng tín hiệu hình đi xa rồi tương quan lại; đỉnh thật phải vượt mức này
   (clip ngắn, nhịp hát đều dễ cho tương quan cao giả).

Kết luận (verdict):
    "ok"                  khớp, |lệch| < 2 khung — không cần dịch;
    "lech_deu"            khớp rõ nhưng lệch đều ≥ 2 khung — message ghi số khung nên dịch;
    "khong_khop"          tương quan thấp (miệng hát câu khác, hát sai, đoạn không có giọng);
    "chi_chuyen_dong_dau" miệng không cử động riêng (chỉ đầu/máy quay chuyển động, hoặc clip tĩnh);
    "khong_thay_mat"      không dò được mặt nhìn thẳng (truyền face_box để chỉ định tay).
Khi verdict không phải "ok"/"lech_deu", lag_frames/lag_ms = None (đỉnh tương quan không đáng tin).

QUY ƯỚC DẤU của lag_frames (sign convention):
    lag_frames > 0  ⇔ HÌNH CHẬM HƠN TIẾNG (video lags audio: miệng cử động sau giọng hát lag_frames khung)
                    ⇒ cách sửa: dịch clip video SỚM LÊN lag_frames khung (hoặc dời tiếng muộn lại).
    lag_frames < 0  ⇔ HÌNH NHANH HƠN TIẾNG (video leads audio: miệng cử động trước giọng hát)
                    ⇒ cách sửa: dịch clip video MUỘN LẠI |lag_frames| khung.
Cụ thể: khung hình thứ t khớp nhất với tiếng tại thời điểm audio_start + (t - lag_frames) / fps.
"""
from __future__ import annotations

import json
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np

try:  # OpenCV chỉ cần cho dò mặt / bám chuyển động; import lười để module vẫn nạp được khi thiếu
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

SR = 16000                 # tần số mẫu khi giải mã audio để tính đường bao
BAND_HZ = (150.0, 4000.0)  # dải giọng hát (bớt ảnh hưởng của bass/trống khi dùng bản mix)
FACE_PX = 120              # độ rộng khuôn mặt sau khi cắt/thu phóng để phân tích
DETECT_WIDTH = 640         # độ rộng khung khi dò mặt bằng Haar
DETECT_SAMPLES = 8         # số khung đầu clip dùng để dò mặt

# Vùng trên khuôn mặt (tỉ lệ theo khung mặt x, y, w, h)
MOUTH_ROI = (0.20, 0.65, 0.60, 0.35)    # 35% dưới, 60% giữa: môi + cằm
REF_ROI = (0.15, 0.15, 0.70, 0.30)      # dải trán/mắt: chuyển động "không phải miệng"
TRACK_ROI = (0.10, 0.05, 0.80, 0.55)    # vùng nửa trên mặt dùng để bám chuyển động đầu/máy quay

# Ngưỡng phán đoán (hiệu chỉnh trên dữ liệu tổng hợp; là gợi ý, người duyệt quyết định)
CORR_MIN = 0.40            # tương quan tối thiểu để coi là khẩu hình khớp giọng
CHANCE_MARGIN = 0.15       # ... và phải vượt mức "ăn may" (xoay vòng tín hiệu) ít nhất chừng này
LAG_WARN = 2               # |lag| >= 2 khung → đề nghị dịch clip
ACTIVITY_MIN = 1.5         # chuyển động miệng phải gấp ≥1,5 lần vùng trán/mắt mới coi là "mấp máy"
NOISE_FLOOR = 0.75         # mức nhiễu (mức xám/điểm ảnh/khung) dùng làm mẫu số tối thiểu
DRIFT_WARN = 2.0           # lệch trôi ≥ 2 khung giữa các đoạn → cảnh báo
VOICE_MIN_DB = -50.0       # dải giọng nhỏ hơn mức này (dBFS) → coi như đoạn không có giọng hát

VERDICTS = ("ok", "lech_deu", "khong_khop", "chi_chuyen_dong_dau", "khong_thay_mat")


class LipSyncError(RuntimeError):
    pass


# ---------------------------------------------------------------- đọc media

def _need_cv2():
    if cv2 is None:
        raise LipSyncError("Thiếu thư viện OpenCV (opencv-python-headless) để kiểm tra hát nhép.")


def _probe_video(path: Path) -> dict:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
                              "-show_format", "-of", "json", str(path)],
                             capture_output=True, text=True, check=True, timeout=120).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        raise LipSyncError(f"Không đọc được video: {getattr(e, 'stderr', '') or e}"[:300]) from e
    info = json.loads(out or "{}")
    streams = info.get("streams") or []
    if not streams:
        raise LipSyncError("File không có luồng hình.")
    s = streams[0]
    w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    rot = 0
    for sd in s.get("side_data_list") or []:
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    rot = int(float((s.get("tags") or {}).get("rotate", rot)))
    if abs(rot) % 180 == 90:      # FFmpeg tự xoay khi giải mã → đổi chiều rộng/cao
        w, h = h, w
    rate = None
    for key in ("avg_frame_rate", "r_frame_rate"):
        v = s.get(key) or "0/0"
        try:
            fr = Fraction(v)
        except (ValueError, ZeroDivisionError):
            continue
        if fr > 0:
            rate = fr
            break
    dur = float(s.get("duration") or (info.get("format") or {}).get("duration") or 0)
    if w <= 0 or h <= 0:
        raise LipSyncError("Không xác định được kích thước khung hình.")
    return {"width": w, "height": h, "rate": rate, "duration": dur}


def _decode_gray(path: Path, vf: str, ow: int, oh: int, extra: list[str] | None = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), *(extra or []), "-an", "-vf", f"{vf},format=gray",
           "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    p = subprocess.run(cmd, capture_output=True, timeout=900)
    if p.returncode != 0:
        raise LipSyncError(f"FFmpeg không giải mã được video: {p.stderr.decode(errors='ignore')[-300:]}")
    n = len(p.stdout) // (ow * oh)
    return np.frombuffer(p.stdout[: n * ow * oh], dtype=np.uint8).reshape(n, oh, ow)


def _decode_audio(path: Path, start: float, dur: float, sr: int = SR) -> np.ndarray:
    """Đoạn audio mono [start, start+dur) (start có thể âm → đệm im lặng)."""
    pre = max(0.0, -start)
    s0 = max(0.0, start)
    want = int(round(dur * sr))
    y = np.zeros(0, dtype=np.float32)
    if dur - pre > 0:
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{s0:.6f}", "-i", str(path), "-t", f"{dur - pre:.6f}",
                            "-vn", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"], capture_output=True, timeout=600)
        if p.returncode != 0:
            raise LipSyncError(f"Không đọc được file âm thanh: {p.stderr.decode(errors='ignore')[-300:]}")
        y = np.frombuffer(p.stdout, dtype=np.float32)
    y = np.concatenate([np.zeros(int(round(pre * sr)), np.float32), y])
    if len(y) < want:
        y = np.concatenate([y, np.zeros(want - len(y), np.float32)])
    return y[:want]


# ---------------------------------------------------------------- tìm mặt

def _detect_face(path: Path, meta: dict) -> tuple[float, float, float, float] | None:
    """Dò mặt nhìn thẳng (Haar) trên vài khung đầu clip; trả khung mặt tương đối (x, y, w, h) hoặc None."""
    _need_cv2()
    W, H = meta["width"], meta["height"]
    dw = min(DETECT_WIDTH, W) // 2 * 2
    dh = max(2, int(round(H * dw / W / 2)) * 2)
    span = min(max(meta["duration"], 0.5), 6.0)
    frames = _decode_gray(path, f"fps={DETECT_SAMPLES / span:.4f},scale={dw}:{dh}", dw, dh,
                          extra=["-t", f"{span:.3f}"])
    if len(frames) == 0:
        return None
    casc = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"))
    boxes = []
    min_side = max(24, dw // 16)
    for f in frames[:DETECT_SAMPLES + 2]:
        found = casc.detectMultiScale(cv2.equalizeHist(f), scaleFactor=1.1, minNeighbors=5,
                                      minSize=(min_side, min_side))
        if len(found):
            x, y, w, h = max(found, key=lambda b: b[2] * b[3])
            boxes.append((x / dw, y / dh, w / dw, h / dh))
    if len(boxes) < max(2, len(frames) // 4):
        return None
    b = np.median(np.array(boxes), axis=0)
    return tuple(float(v) for v in b)


# ---------------------------------------------------------------- xử lý tín hiệu

def _smooth(x: np.ndarray) -> np.ndarray:
    if len(x) < 3:
        return x.astype(float)
    xp = np.pad(x.astype(float), 1, mode="edge")
    return 0.25 * xp[:-2] + 0.5 * xp[1:-1] + 0.25 * xp[2:]


def _highpass(x: np.ndarray, win: int) -> np.ndarray:
    """Bỏ thành phần chậm (đổi sáng, quay đầu dần) bằng trừ trung bình trượt đối xứng (không làm lệch pha)."""
    win = int(win) | 1               # cửa sổ lẻ → trung bình trượt đúng tâm
    if win < 3 or len(x) < 3:
        return x - x.mean()
    k = np.ones(win)
    num = np.convolve(x, k, mode="same")
    den = np.convolve(np.ones_like(x), k, mode="same")
    return x - num / den


def _xcorr(v: np.ndarray, a: np.ndarray, off: int, lags: np.ndarray) -> np.ndarray:
    """Tương quan Pearson giữa v[t] và a[off + t - lag] cho từng lag (a đã được đệm đủ hai đầu)."""
    n = len(v)
    vz = v - v.mean()
    vs = np.sqrt((vz ** 2).sum())
    out = np.zeros(len(lags))
    if vs < 1e-12:
        return out
    for i, lag in enumerate(lags):
        seg = a[off - lag: off - lag + n]
        sz = seg - seg.mean()
        ss = np.sqrt((sz ** 2).sum())
        out[i] = float((vz * sz).sum() / (vs * ss)) if ss > 1e-12 else 0.0
    return out


def _chance_level(v_open, a_open, v_mot, a_mot, off: int, lags: np.ndarray, k: int = 24) -> float:
    """Mức tương quan "ăn may": xoay vòng tín hiệu hình đi xa (hình và tiếng chắc chắn lệch nhau) rồi lấy
    đỉnh tương quan như bình thường; trả phân vị 95% của các đỉnh đó. Clip ngắn / nhịp đều → mức này cao."""
    n = len(v_open)
    lo, hi = 2 * int(lags.max()) + 2, n - 2 * int(lags.max()) - 2
    if hi <= lo:
        return 1.0
    peaks = []
    for sft in np.unique(np.linspace(lo, hi, k).round().astype(int)):
        c = 0.5 * (_xcorr(np.roll(v_open, sft), a_open, off, lags) + _xcorr(np.roll(v_mot, sft), a_mot, off, lags))
        peaks.append(float(c.max()))
    return float(np.percentile(peaks, 95))


def _audio_envelope(audio_path: Path, audio_start: float, fps: float, n: int,
                    pad: int) -> tuple[np.ndarray, float]:
    """Năng lượng dải giọng (150–4000 Hz) cho các khung k = -pad .. n+pad-1, cửa sổ Hann 2 khung tâm tại k/fps.
    Trả (đường bao đã chuẩn hóa ~0..1, mức to của đoạn tính bằng dBFS — phân vị 95% của RMS dải giọng)."""
    win = int(round(2 * SR / fps)) // 2 * 2
    half = win // 2
    seg_start = audio_start + (-pad) / fps - half / SR
    total = (n + 2 * pad) / fps + win / SR
    y = _decode_audio(audio_path, seg_start, total).astype(np.float64)
    w = np.hanning(win)
    nfft = 1 << int(np.ceil(np.log2(win)))
    freqs = np.fft.rfftfreq(nfft, 1.0 / SR)
    band = (freqs >= BAND_HZ[0]) & (freqs <= BAND_HZ[1])
    env = np.zeros(n + 2 * pad)
    for i in range(n + 2 * pad):
        c = int(round((i / fps) * SR)) + half      # tâm cửa sổ của khung (i - pad) trong bộ đệm
        chunk = y[c - half: c + half]
        if len(chunk) < win:
            chunk = np.pad(chunk, (0, win - len(chunk)))
        spec = np.abs(np.fft.rfft(chunk * w, nfft)) ** 2
        env[i] = np.sqrt(2.0 * spec[band].sum() / (nfft * (w ** 2).sum()))   # ≈ RMS của dải giọng
    ref = float(np.percentile(env, 95))
    level_db = 20 * np.log10(max(ref, 1e-9))
    if ref <= 1e-9:
        return np.zeros_like(env), level_db
    return np.minimum(env / ref, 1.5), level_db


def _roi(box, frac):
    fx, fy, fw, fh = box
    rx, ry, rw, rh = frac
    w = max(4, int(round(fw * rw)))
    h = max(4, int(round(fh * rh)))
    cx = fx + fw * (rx + rw / 2)
    cy = fy + fh * (ry + rh / 2)
    return (w, h), (cx, cy)


def _face_signals(frames: np.ndarray, box: tuple[float, float, float, float]) -> dict:
    """Tín hiệu miệng mỗi khung trên ảnh đã cắt quanh mặt. box tính theo điểm ảnh của ảnh cắt."""
    _need_cv2()
    n = len(frames)
    (mw, mh), mc = _roi(box, MOUTH_ROI)
    (rw, rh), rc = _roi(box, REF_ROI)
    (tw, th), tc = _roi(box, TRACK_ROI)
    tw, th = max(16, tw // 2 * 2), max(16, th // 2 * 2)
    hann = cv2.createHanningWindow((tw, th), cv2.CV_32F)
    pos = np.zeros((n, 2))            # dịch chuyển tích lũy của mặt so với khung 0 (điểm ảnh)
    step = np.zeros(n)                # độ lớn dịch chuyển giữa hai khung liên tiếp
    M = np.empty((n, mh, mw), np.float32)
    R = np.empty((n, rh, rw), np.float32)
    prev = None
    for t in range(n):                # đổi kiểu từng khung để không tốn bộ nhớ với clip dài
        cur = frames[t].astype(np.float32)
        if prev is not None:
            c = (tc[0] + pos[t - 1, 0], tc[1] + pos[t - 1, 1])
            a = cv2.getRectSubPix(prev, (tw, th), c)
            b = cv2.getRectSubPix(cur, (tw, th), c)
            (dx, dy), resp = cv2.phaseCorrelate(a, b, hann)
            if not np.isfinite(dx) or not np.isfinite(dy) or max(abs(dx), abs(dy)) > tw / 4 or resp < 0.05:
                dx, dy = 0.0, 0.0     # không tin được (cắt cảnh, nhòe mạnh) → coi như đứng yên
            pos[t] = pos[t - 1] + (dx, dy)
            step[t] = np.hypot(dx, dy)
        M[t] = cv2.getRectSubPix(cur, (mw, mh), (mc[0] + pos[t, 0], mc[1] + pos[t, 1]))
        R[t] = cv2.getRectSubPix(cur, (rw, rh), (rc[0] + pos[t, 0], rc[1] + pos[t, 1]))
        prev = cur
    # cân bằng độ sáng theo vùng trán/mắt (đèn sân khấu nhấp nháy không bị tính là cử động)
    bright = R.reshape(n, -1).mean(axis=1) + 1.0
    gain = (bright.mean() / bright).astype(np.float32)
    M *= gain[:, None, None]
    R *= gain[:, None, None]

    m = np.zeros(n)
    r = np.zeros(n)
    if n > 1:
        m[1:] = np.abs(np.diff(M, axis=0)).reshape(n - 1, -1).mean(axis=1)
        r[1:] = np.abs(np.diff(R, axis=0)).reshape(n - 1, -1).mean(axis=1)
        m[0], r[0] = m[1], r[1]
    skin = float(np.percentile(M, 70))
    opening = np.clip(skin - M, 0, None).reshape(n, -1).mean(axis=1) / max(skin, 1.0)
    return {"motion": m, "ref_motion": r, "opening": opening, "head_step": step, "pos": pos}


# ---------------------------------------------------------------- phân tích

def _prepare(video_path: Path, fps: float | None, face_box) -> dict:
    """Giải mã một lần: dò mặt, cắt vùng quanh mặt, trả khung ảnh + thông tin chung."""
    _need_cv2()
    video_path = Path(video_path)
    meta = _probe_video(video_path)
    if fps:
        rate = Fraction(float(fps)).limit_denominator(1001)
    elif meta["rate"]:
        rate = meta["rate"]
    else:
        raise LipSyncError("Không xác định được số khung hình/giây của video.")
    fps_f = float(rate)
    if face_box is None:
        box = _detect_face(video_path, meta)
        if box is None:
            return {"fps": fps_f, "frames": None, "face_box": None, "meta": meta}
    else:
        box = _norm_box(face_box)
    W, H = meta["width"], meta["height"]
    fx, fy, fw, fh = box[0] * W, box[1] * H, box[2] * W, box[3] * H
    # cắt rộng quanh mặt (thêm phía dưới cho cằm hạ khi hát) rồi thu phóng để mặt ~FACE_PX
    x0 = max(0, int(np.floor(fx - 0.35 * fw)))
    y0 = max(0, int(np.floor(fy - 0.30 * fh)))
    x1 = min(W, int(np.ceil(fx + 1.35 * fw)))
    y1 = min(H, int(np.ceil(fy + 1.45 * fh)))
    cw, ch = max(2, x1 - x0), max(2, y1 - y0)
    scale = min(4.0, FACE_PX / max(fw, 1.0))
    ow, oh = max(16, int(round(cw * scale / 2)) * 2), max(16, int(round(ch * scale / 2)) * 2)
    sx, sy = ow / cw, oh / ch
    vf = f"fps={rate.numerator}/{rate.denominator},crop={cw}:{ch}:{x0}:{y0},scale={ow}:{oh}:flags=area"
    frames = _decode_gray(video_path, vf, ow, oh)
    crop_box = ((fx - x0) * sx, (fy - y0) * sy, fw * sx, fh * sy)
    return {"fps": fps_f, "frames": frames, "face_box": [round(v, 4) for v in box], "crop_box": crop_box,
            "meta": meta}


def _norm_box(face_box) -> tuple[float, float, float, float]:
    """face_box: (x, y, w, h) hoặc {"x","y","w","h"} tương đối 0..1 → bộ 4 số đã kẹp trong khung hình."""
    try:
        if isinstance(face_box, dict):
            face_box = (face_box["x"], face_box["y"], face_box["w"], face_box["h"])
        x, y, w, h = (float(v) for v in face_box)
    except (KeyError, TypeError, ValueError) as e:
        raise LipSyncError("face_box phải là (x, y, w, h) tương đối trong khoảng 0..1.") from e
    x, y = min(max(x, 0.0), 0.95), min(max(y, 0.0), 0.95)
    w, h = min(w, 1.0 - x), min(h, 1.0 - y)
    if w <= 0.01 or h <= 0.01:
        raise LipSyncError("face_box quá nhỏ hoặc nằm ngoài khung hình.")
    return x, y, w, h


def _no_face(fps: float, n: int | None) -> dict:
    return {"fps": round(fps, 3), "frames": n or 0, "face_box": None, "lag_frames": None, "lag_ms": None,
            "corr": None, "corr_at_zero": None, "mouth_activity": None, "head_motion": None,
            "verdict": "khong_thay_mat",
            "message": "Không tìm thấy khuôn mặt nhìn thẳng trong clip — hãy chọn vùng mặt thủ công (face_box) "
                       "hoặc kiểm tra bằng mắt."}


def _analyze_frames(frames: np.ndarray, crop_box, face_box, fps: float, audio_path: Path,
                    audio_start: float, max_lag: int) -> dict:
    n = len(frames)
    base = {"fps": round(fps, 3), "frames": int(n), "face_box": face_box}
    if n < 16:
        return {**base, "lag_frames": None, "lag_ms": None, "corr": None, "corr_at_zero": None,
                "mouth_activity": None, "head_motion": None, "verdict": "khong_khop",
                "message": f"Clip quá ngắn ({n} khung) để kiểm tra hát nhép."}
    max_lag = int(max(1, min(max_lag, (n - 8) // 3)))
    sig = _face_signals(frames, crop_box)
    m, r, o = sig["motion"], sig["ref_motion"], sig["opening"]
    face_w = crop_box[2]
    mouth_activity = float(m.mean() / max(r.mean(), NOISE_FLOOR))
    head_motion = float(sig["head_step"][1:].mean() / face_w * 100.0)   # % bề rộng mặt mỗi khung
    pad = max_lag + 1
    env, level_db = _audio_envelope(Path(audio_path), audio_start, fps, n, pad)
    hp = max(3, int(round(fps)))       # bỏ thành phần chậm hơn ~1 giây
    # độ mở miệng ↔ năng lượng giọng
    v_open = _smooth(_highpass(o, hp))
    a_open = _smooth(_highpass(env, hp))
    # chuyển động miệng (đã trừ vùng trán/mắt) ↔ biến thiên năng lượng giữa hai khung liên tiếp
    v_mot = _smooth(m - r)[1:]
    da = np.abs(np.diff(env))          # da[j] = |env[j+1] - env[j]| ↔ khung (j + 1 - pad)
    a_mot = _smooth(da)
    lags = np.arange(-max_lag, max_lag + 1)
    c_open = _xcorr(v_open, a_open, pad, lags)
    c_mot = _xcorr(v_mot, a_mot, pad, lags)      # v_mot[t-1] ↔ khung t ↔ da[t + pad - 1]
    curve = 0.5 * (c_open + c_mot)
    chance = _chance_level(v_open, a_open, v_mot, a_mot, pad, lags)
    voice = float(np.std(env[pad:pad + n]))
    i = int(np.argmax(curve))
    lag_f = float(lags[i])
    if 0 < i < len(lags) - 1:          # nội suy parabol quanh đỉnh → độ lệch lẻ khung
        y0, y1, y2 = curve[i - 1], curve[i], curve[i + 1]
        den = y0 - 2 * y1 + y2
        if den < 0:
            lag_f += float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5))
    corr = float(curve[i])
    corr0 = float(curve[max_lag])
    lag = int(round(lag_f))
    lag_ms = lag_f * 1000.0 / fps
    # đầu/máy quay có giải thích được tiếng tốt hơn miệng không?
    head = _smooth(sig["head_step"])[1:]
    c_head = float(np.max(_xcorr(head, a_mot, pad, lags))) if head.std() > 1e-6 else 0.0
    out = {**base, "lag_frames": lag, "lag_ms": round(lag_ms, 1), "corr": round(corr, 3),
           "corr_at_zero": round(corr0, 3), "mouth_activity": round(mouth_activity, 3),
           "head_motion": round(head_motion, 3),
           "details": {"corr_opening": round(float(c_open[i]), 3), "corr_motion": round(float(c_mot[i]), 3),
                       "corr_head": round(c_head, 3), "lag_frames_exact": round(lag_f, 2),
                       "mouth_motion": round(float(m.mean()), 3), "ref_motion": round(float(r.mean()), 3),
                       "corr_chance": round(chance, 3), "voice_level_db": round(level_db, 1),
                       "max_lag_frames": int(max_lag)}}
    edge = abs(lags[i]) == max_lag
    need = max(CORR_MIN, chance + CHANCE_MARGIN)   # ngưỡng tương quan cho clip này
    if voice < 0.03 or level_db < VOICE_MIN_DB:
        out.update(verdict="khong_khop", message="Đoạn nhạc tương ứng gần như không có giọng hát — "
                                                 "không đủ căn cứ để so khẩu hình.")
    elif mouth_activity < ACTIVITY_MIN:
        if head_motion > 0.5 or r.mean() > NOISE_FLOOR:
            msg = (f"Miệng hầu như không mấp máy, chỉ có đầu/máy quay chuyển động (cử động vùng miệng chỉ gấp "
                   f"{mouth_activity:.1f} lần vùng trán/mắt) — clip có thể không hát nhép, cần người duyệt xem lại.")
        else:
            msg = "Vùng miệng gần như đứng yên — không thấy khẩu hình hát trong clip."
        out.update(verdict="chi_chuyen_dong_dau", message=msg)
    elif c_head > corr + 0.1 and c_head > need and mouth_activity < 2 * ACTIVITY_MIN:
        out.update(verdict="chi_chuyen_dong_dau",
                   message=(f"Chuyển động đầu khớp với nhạc ({c_head:.2f}) hơn khẩu hình ({corr:.2f}) — "
                            "khó phân biệt miệng hát với lắc đầu, cần người duyệt xem lại."))
    elif corr < need:
        out.update(verdict="khong_khop",
                   message=(f"Khẩu hình không khớp rõ với giọng hát (tương quan {corr:.2f}, cần ≥ {need:.2f}) — "
                            "cần người duyệt xem lại."))
    elif abs(lag) >= LAG_WARN:
        if lag > 0:
            msg = (f"Miệng chậm hơn tiếng {lag} khung (~{lag_ms:.0f} ms): nên dịch clip SỚM LÊN {lag} khung "
                   f"(tương quan {corr:.2f}, nếu không dịch chỉ {corr0:.2f}).")
        else:
            msg = (f"Miệng nhanh hơn tiếng {-lag} khung (~{-lag_ms:.0f} ms): nên dịch clip MUỘN LẠI {-lag} khung "
                   f"(tương quan {corr:.2f}, nếu không dịch chỉ {corr0:.2f}).")
        if edge:
            msg += f" Đỉnh nằm ở biên phạm vi tìm (±{max_lag} khung) — độ lệch thật có thể còn lớn hơn."
        out.update(verdict="lech_deu", message=msg)
    else:
        out.update(verdict="ok", message=(f"Khớp môi tốt (tương quan {corr:.2f}, lệch {lag_ms:+.0f} ms ≈ {lag} khung) "
                                          "— không cần dịch clip."))
    if out["verdict"] not in ("ok", "lech_deu"):
        # đỉnh tương quan không đáng tin → không đưa số khung để tránh người dựng dịch theo
        out["lag_frames"] = None
        out["lag_ms"] = None
    return out


def analyze_clip(video_path, audio_path, audio_start: float = 0.0, fps: float | None = None,
                 face_box=None, max_lag_frames: int = 12) -> dict:
    """Ước lượng độ lệch hát nhép giữa clip video và audio gốc.

    Tham số:
      video_path: clip hát nhép (tiếng trong clip bị bỏ qua).
      audio_path: audio gốc (tốt nhất là giọng hát đã tách); audio_start = giây trong audio ứng với khung 0.
      fps: số khung/giây; None → đọc bằng ffprobe.
      face_box: (x, y, w, h) tương đối 0..1 của khuôn mặt; None → tự dò bằng Haar.
      max_lag_frames: tìm độ lệch trong [-max_lag_frames, +max_lag_frames] khung.

    Trả về dict:
      fps, frames, face_box,
      lag_frames: số nguyên. > 0 = HÌNH CHẬM HƠN TIẾNG → dịch video SỚM LÊN lag_frames khung;
                  < 0 = HÌNH NHANH HƠN TIẾNG → dịch video MUỘN LẠI |lag_frames| khung.
      lag_ms: độ lệch (có phần lẻ khung, nội suy parabol) tính bằng mili-giây, cùng dấu với lag_frames.
      corr: tương quan tại độ lệch tốt nhất (-1..1); corr_at_zero: tương quan khi không dịch.
      mouth_activity: chuyển động vùng miệng / chuyển động vùng trán-mắt (sau khi bù chuyển động đầu);
                      ≈1 nghĩa là miệng không cử động riêng.
      head_motion: dịch chuyển đầu/máy quay trung bình mỗi khung, tính bằng % bề rộng mặt.
      verdict: "ok" | "lech_deu" | "khong_khop" | "chi_chuyen_dong_dau" | "khong_thay_mat".
      message: giải thích ngắn bằng tiếng Việt kèm số khung nên dịch.
      details: các số đo phụ để gỡ lỗi/hiệu chỉnh.
    """
    prep = _prepare(Path(video_path), fps, face_box)
    if prep["frames"] is None:
        return _no_face(prep["fps"], int(round(prep["meta"]["duration"] * prep["fps"])))
    return _analyze_frames(prep["frames"], prep["crop_box"], prep["face_box"], prep["fps"], Path(audio_path),
                           float(audio_start), int(max_lag_frames))


def check_drift(video_path, audio_path, audio_start: float = 0.0, windows: int = 3, face_box=None,
                max_lag_frames: int = 12) -> dict:
    """Đo độ lệch ở `windows` đoạn bằng nhau (đầu/giữa/cuối) để phát hiện lệch trôi dần.

    Trả về dict: fps, frames, face_box,
      windows: [{index, start, end (giây trong clip), lag_frames, lag_ms, corr, verdict}],
      drift_frames: lệch lớn nhất − nhỏ nhất (khung, có phần lẻ) giữa các đoạn có tương quan đạt;
      drift_end_to_end_frames: độ trôi ngoại suy từ đầu đến cuối clip (độ dốc lệch theo thời gian × thời lượng);
      overall: kết quả analyze_clip cho cả clip;
      verdict: "on_dinh" | "troi_dan" | "khong_du_du_lieu" | "khong_thay_mat"; message: tiếng Việt.
    Quy ước dấu của lag giống analyze_clip (> 0 = hình chậm hơn tiếng).
    """
    prep = _prepare(Path(video_path), None, face_box)
    fps = prep["fps"]
    if prep["frames"] is None:
        r = _no_face(fps, int(round(prep["meta"]["duration"] * fps)))
        return {"fps": r["fps"], "frames": r["frames"], "face_box": None, "windows": [], "drift_frames": None,
                "drift_end_to_end_frames": None, "overall": r, "verdict": "khong_thay_mat", "message": r["message"]}
    frames = prep["frames"]
    n = len(frames)
    windows = max(1, int(windows))
    edges = np.linspace(0, n, windows + 1).round().astype(int)
    res = []
    for k in range(windows):
        a, b = int(edges[k]), int(edges[k + 1])
        wl = min(int(max_lag_frames), max(2, (b - a) // 5))
        r = _analyze_frames(frames[a:b], prep["crop_box"], prep["face_box"], fps, Path(audio_path),
                            float(audio_start) + a / fps, wl)
        exact = (r.get("details") or {}).get("lag_frames_exact")
        res.append({"index": k, "start": round(a / fps, 3), "end": round(b / fps, 3),
                    "lag_frames": r["lag_frames"], "lag_exact": exact, "lag_ms": r["lag_ms"], "corr": r["corr"],
                    "verdict": r["verdict"]})
    overall = _analyze_frames(frames, prep["crop_box"], prep["face_box"], fps, Path(audio_path),
                              float(audio_start), int(max_lag_frames))
    good = [w for w in res if w["verdict"] in ("ok", "lech_deu")]
    out = {"fps": round(fps, 3), "frames": int(n), "face_box": prep["face_box"], "windows": res,
           "drift_frames": None, "drift_end_to_end_frames": None, "overall": overall}
    if len(good) < 2:
        out.update(verdict="khong_du_du_lieu",
                   message=f"Chỉ {len(good)}/{windows} đoạn có khẩu hình khớp rõ — không đủ để đo lệch trôi.")
        return out
    lags = np.array([w["lag_exact"] for w in good], float)
    mids = np.array([(w["start"] + w["end"]) / 2 for w in good], float)
    drift = float(lags.max() - lags.min())
    slope = float(np.polyfit(mids, lags, 1)[0]) if np.ptp(mids) > 0 else 0.0
    total = slope * n / fps
    out.update(drift_frames=round(drift, 2), drift_end_to_end_frames=round(total, 2))
    desc = ", ".join(f"{w['lag_exact']:+.1f}" for w in good)
    if drift >= DRIFT_WARN:
        out.update(verdict="troi_dan",
                   message=(f"Lệch trôi dần: độ lệch các đoạn {desc} khung (chênh {drift:.1f} khung, "
                            f"ước tính đầu→cuối clip {total:+.1f} khung). Dịch đều một lần không sửa hết — "
                            "nên kiểm tra tốc độ khung hình hoặc cắt clip thành nhiều đoạn."))
    else:
        out.update(verdict="on_dinh",
                   message=(f"Độ lệch ổn định giữa các đoạn ({desc} khung, chênh {drift:.1f} khung) — "
                            "chỉ cần dịch đều nếu có."))
    return out

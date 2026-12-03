"""Phân tích giọng hát cho chế độ "một ca sĩ hát nhép theo bản thu gốc".

Bản phối cuối (mix) là đồng hồ chuẩn. Khẩu hình phải theo GIỌNG THẬT (vào trễ,
hát khác lời...), không theo mốc LRC. Module này chỉ phân tích (hàm thuần,
không đụng cơ sở dữ liệu), dùng numpy + FFmpeg qua subprocess:

- load_mono():            giải mã về mono float32 (FFmpeg -> s16le).
- check_stem_alignment(): giọng tách (stem) có khớp bản phối không (lệch ms, thời lượng, tương quan).
- align_stem():           dịch + đệm/cắt giọng tách cho khớp đúng từng mẫu với bản phối.
- vocal_activity():       đoạn có giọng, đoạn nghỉ, chữ ngân, đoạn hát nhanh, điểm vào âm tiết.
- snap_lines():           gắn từng câu LRC vào giọng thật (voice_start / voice_end).
- split_points():         điểm cắt cảnh dài cho hát nhép, ưu tiên rơi vào chỗ nghỉ.

Đơn vị thời gian: giây (trừ offset_ms). Phân tích ở 16 kHz, bước 5 ms.
"""
from __future__ import annotations

import json
import math
import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 16000
HOP = 0.005                 # bước khung phân tích (giây)
VOCAL_BAND = (300.0, 3400.0)
MIX_CORE_BAND = (500.0, 3400.0)   # dải "lõi" giọng khi chỉ có bản phối (tránh pad/bass ở dưới 500 Hz)
ALIGN_HOP = 0.002           # bước đường bao khi đo lệch stem/mix (2 ms)
ALIGN_MAX_LAG = 2.0         # tìm lệch trong ±2 s
MIN_CORRELATION = 0.3       # dưới ngưỡng này coi như stem không phải của bài / tách quá kém
DURATION_TOL = 0.1          # chênh thời lượng cho phép (giây)
MIX_ON_DB, MIX_OFF_DB = 7.0, 4.0   # chỉ có bản phối: giọng nổi trên nền nhạc (bật / tắt)
MIX_GLOBAL_DB = 15.0        # chỉ có bản phối: không thấp hơn mức giọng điển hình quá 15 dB

MERGE_GAP = 0.20            # gộp hai đoạn có giọng cách nhau < 200 ms (đã bao gồm hangover ~120 ms)
MIN_REGION = 0.15           # bỏ đoạn có giọng ngắn hơn 150 ms
MIN_PAUSE = 0.25            # khoảng lặng >= 0,25 s giữa hai đoạn là một chỗ nghỉ
MIN_SUSTAIN = 0.8           # chữ ngân: liền mạch >= 0,8 s, năng lượng và phổ ổn định
SUSTAIN_FLUX = 3.0          # dB: độ biến đổi phổ tối đa của một âm đang ngân
FAST_RATE = 5.0             # hát nhanh: >= 5 âm tiết/giây
LATE_THRESHOLD = 0.25       # câu vào trễ hơn mốc LRC > 0,25 s thì đánh dấu late


class VocalError(RuntimeError):
    pass


# ---------------------------------------------------------------- đọc audio

def load_mono(path: str | Path, sr: int = SR) -> np.ndarray:
    """Giải mã file bất kỳ FFmpeg đọc được về mono float32 [-1, 1] ở tần số sr."""
    try:
        raw = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-vn", "-f", "s16le", "-acodec", "pcm_s16le",
             "-ac", "1", "-ar", str(int(sr)), "-"],
            capture_output=True, check=True).stdout
    except FileNotFoundError as e:
        raise VocalError("Không tìm thấy FFmpeg trên máy.") from e
    except subprocess.CalledProcessError as e:
        msg = e.stderr.decode("utf-8", "replace").strip()[:300]
        raise VocalError(f"Không đọc được file âm thanh {Path(path).name}: {msg}") from e
    return (np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0)


def _probe(path: str | Path) -> tuple[int, int]:
    """(tần số mẫu, số kênh) của luồng âm thanh đầu tiên."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                              "stream=sample_rate,channels", "-of", "json", str(path)],
                             capture_output=True, text=True, check=True).stdout
        st = json.loads(out)["streams"][0]
        return int(st["sample_rate"]), int(st["channels"])
    except (subprocess.CalledProcessError, KeyError, IndexError, ValueError) as e:
        raise VocalError(f"Không đọc được thông tin âm thanh của {Path(path).name}.") from e


# ---------------------------------------------------------------- lọc + đường bao

def _bandpass_fir(sr: int, lo: float, hi: float, taps: int = 401) -> np.ndarray:
    """Bộ lọc thông dải FIR pha tuyến tính (sinc cửa sổ Blackman)."""
    m = np.arange(taps) - (taps - 1) / 2
    def lowpass(fc: float) -> np.ndarray:
        return 2 * fc / sr * np.sinc(2 * fc / sr * m)
    h = (lowpass(hi) - lowpass(lo)) * np.blackman(taps)
    return h.astype(np.float64)


def _filter_same(x: np.ndarray, h: np.ndarray, block: int = 1 << 16) -> np.ndarray:
    """Tích chập FFT chồng-cộng theo khối, bù trễ để kết quả cùng pha với tín hiệu gốc."""
    n, m = len(x), len(h)
    if n == 0:
        return np.zeros(0)
    nfft = 1 << int(math.ceil(math.log2(block + m - 1)))
    H = np.fft.rfft(h, nfft)
    full = np.zeros(n + m - 1)
    for i in range(0, n, block):
        seg = x[i:i + block].astype(np.float64)
        y = np.fft.irfft(np.fft.rfft(seg, nfft) * H, nfft)[: len(seg) + m - 1]
        full[i:i + len(y)] += y
    d = (m - 1) // 2
    return full[d:d + n]


def _frame_power(x: np.ndarray, sr: int, hop: float, win: float) -> np.ndarray:
    """Công suất trung bình trong cửa sổ win (giây) đặt GIỮA mỗi mốc k*hop."""
    hs = hop * sr
    nfr = int(len(x) / hs) + 1
    cs = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    centers = np.round(np.arange(nfr) * hs).astype(np.int64)
    half = int(round(win * sr / 2))
    a = np.clip(centers - half, 0, len(x))
    b = np.clip(centers + half, 0, len(x))
    width = np.maximum(b - a, 1)
    return (cs[b] - cs[a]) / width


def _db(p: np.ndarray) -> np.ndarray:
    return 10 * np.log10(np.maximum(p, 1e-12))


def _stft_power(y: np.ndarray, sr: int, hop: float, n_fft: int = 512, chunk: int = 4096) -> np.ndarray:
    """Phổ công suất (khung x bin), khung đặt giữa mốc k*hop."""
    hs = int(round(hop * sr))
    pad = np.pad(y.astype(np.float32), (n_fft // 2, n_fft // 2))
    nfr = int(len(y) / hs) + 1
    win = np.hanning(n_fft).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(pad, n_fft)[::hs][:nfr]
    out = np.empty((len(frames), n_fft // 2 + 1), dtype=np.float32)
    for i in range(0, len(frames), chunk):
        f = frames[i:i + chunk] * win
        out[i:i + chunk] = np.abs(np.fft.rfft(f, axis=1)) ** 2
    if len(out) < nfr:
        out = np.vstack([out, np.zeros((nfr - len(out), out.shape[1]), dtype=np.float32)])
    return out


def _smooth(x: np.ndarray, n: int) -> np.ndarray:
    if n <= 1:
        return x
    k = np.ones(n) / n
    return np.convolve(np.pad(x, (n // 2, n - 1 - n // 2), mode="edge"), k, mode="valid")


def _moving_mean(a: np.ndarray, n: int) -> np.ndarray:
    """Trung bình trượt (căn giữa) theo trục thời gian cho mảng 2 chiều (khung x dải)."""
    if n <= 1:
        return a
    pad = np.pad(a.astype(np.float64), ((n // 2, n - 1 - n // 2), (0, 0)), mode="edge")
    cs = np.vstack([np.zeros((1, a.shape[1])), np.cumsum(pad, axis=0)])
    return (cs[n:] - cs[:-n]) / n


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Các đoạn True liên tiếp [a, b) theo chỉ số khung."""
    if not len(mask):
        return []
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


# ---------------------------------------------------------------- 1. kiểm tra lệch stem / mix

def _align_envelope(y: np.ndarray, sr: int) -> np.ndarray:
    """Đường bao dải giọng (căn bậc hai công suất), bỏ xu hướng chậm, bước 2 ms."""
    band = _filter_same(y, _bandpass_fir(sr, *VOCAL_BAND))
    env = np.sqrt(_frame_power(band, sr, ALIGN_HOP, 0.010))
    trend = _smooth(env, int(0.4 / ALIGN_HOP))
    return env - trend


def _xcorr(a: np.ndarray, b: np.ndarray, max_lag: int) -> tuple[np.ndarray, np.ndarray]:
    """Tương quan chéo chuẩn hóa c[l] = sum a[t] * b[t + l] / (|a| |b|), l trong ±max_lag."""
    a = a - a.mean()
    b = b - b.mean()
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    lags = np.arange(-max_lag, max_lag + 1)
    if na == 0 or nb == 0:
        return lags, np.zeros(len(lags))
    n = len(a) + len(b) - 1
    nfft = 1 << int(math.ceil(math.log2(n)))
    c = np.fft.irfft(np.conj(np.fft.rfft(a, nfft)) * np.fft.rfft(b, nfft), nfft)
    return lags, c[lags % nfft] / (na * nb)


def check_stem_alignment(mix_path: str | Path, stem_path: str | Path, fps: float = 24) -> dict:
    """So giọng tách với bản phối.

    Trả về {mix_duration, stem_duration, duration_diff (stem - mix, giây),
    offset_ms (dương = stem TRỄ so với mix), correlation (0..1), ok, message}.
    ok khi |offset| <= nửa khung hình ở fps, |chênh thời lượng| <= 0,1 s và tương quan đủ cao.
    Cách đo: đường bao năng lượng dải 300–3400 Hz (bước 2 ms) của hai file, tương quan chéo
    chuẩn hóa trong ±2 s, tinh chỉnh đỉnh bằng nội suy parabol.
    """
    mix = load_mono(mix_path)
    stem = load_mono(stem_path)
    mix_dur, stem_dur = len(mix) / SR, len(stem) / SR
    a, b = _align_envelope(mix, SR), _align_envelope(stem, SR)
    max_lag = int(ALIGN_MAX_LAG / ALIGN_HOP)
    lags, c = _xcorr(a, b, max_lag)
    i = int(np.argmax(c))
    peak = float(c[i])
    frac = 0.0
    if 0 < i < len(c) - 1:
        y0, y1, y2 = c[i - 1], c[i], c[i + 1]
        den = y0 - 2 * y1 + y2
        if den < 0:
            frac = float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5))
    offset_ms = round(float(lags[i] + frac) * ALIGN_HOP * 1000, 1)
    correlation = round(max(0.0, min(1.0, peak)), 3)
    duration_diff = round(stem_dur - mix_dur, 3)
    half_frame_ms = 1000.0 / (2 * fps)
    issues = []
    if correlation < MIN_CORRELATION:
        issues.append(f"Độ tương quan giữa giọng tách và bản phối thấp ({correlation:.2f}): có thể giọng tách "
                      "không phải của bài này, bị im lặng hoặc tách quá kém — hãy kiểm tra lại file giọng.")
    if correlation >= MIN_CORRELATION and abs(offset_ms) > half_frame_ms:
        if offset_ms > 0:
            issues.append(f"Giọng tách đang TRỄ {offset_ms:.0f} ms so với bản phối (quá nửa khung hình "
                          f"{half_frame_ms:.0f} ms ở {fps:g} khung/giây): cần cắt bớt {offset_ms:.0f} ms ở đầu giọng tách.")
        else:
            issues.append(f"Giọng tách đang SỚM {-offset_ms:.0f} ms so với bản phối (quá nửa khung hình "
                          f"{half_frame_ms:.0f} ms ở {fps:g} khung/giây): cần chèn {-offset_ms:.0f} ms khoảng lặng vào đầu giọng tách.")
    if abs(duration_diff) > DURATION_TOL:
        word = "ngắn hơn" if duration_diff < 0 else "dài hơn"
        issues.append(f"Giọng tách ({stem_dur:.2f} s) {word} bản phối ({mix_dur:.2f} s) {abs(duration_diff):.2f} s: "
                      "hãy xuất lại giọng tách đủ dài từ đầu bài, hoặc để hệ thống đệm/cắt cho bằng bản phối.")
    ok = not issues and abs(offset_ms) <= half_frame_ms
    if ok:
        message = (f"Giọng tách khớp bản phối: lệch {offset_ms:+.0f} ms (dưới nửa khung hình {half_frame_ms:.0f} ms), "
                   f"chênh thời lượng {duration_diff:+.2f} s, tương quan {correlation:.2f}.")
    else:
        fixable = correlation >= MIN_CORRELATION
        message = " ".join(issues) + (" Hệ thống có thể tự căn lại giọng tách theo số đo này." if fixable else "")
    return {"mix_duration": round(mix_dur, 3), "stem_duration": round(stem_dur, 3), "duration_diff": duration_diff,
            "offset_ms": offset_ms, "correlation": correlation, "ok": ok, "message": message}


def align_stem(stem_path: str | Path, offset_ms: float, target_duration: float, out_path: str | Path) -> Path:
    """Dịch giọng tách theo offset_ms (dương = stem đang trễ -> cắt đầu; âm -> chèn lặng ở đầu)
    rồi đệm/cắt đuôi cho đúng target_duration (giây). Giữ tần số mẫu và số kênh gốc,
    ghi WAV PCM 16-bit, chính xác tới từng mẫu."""
    sr, ch = _probe(stem_path)
    try:
        raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(stem_path), "-vn", "-f", "f32le",
                              "-acodec", "pcm_f32le", "-ac", str(ch), "-ar", str(sr), "-"],
                             capture_output=True, check=True).stdout
    except subprocess.CalledProcessError as e:
        raise VocalError(f"Không đọc được giọng tách: {e.stderr.decode('utf-8', 'replace')[:300]}") from e
    x = np.frombuffer(raw, dtype="<f4").reshape(-1, ch)
    shift = int(round(offset_ms / 1000.0 * sr))
    if shift > 0:
        x = x[shift:]
    elif shift < 0:
        x = np.vstack([np.zeros((-shift, ch), dtype=x.dtype), x])
    n = int(round(target_duration * sr))
    if len(x) < n:
        x = np.vstack([x, np.zeros((n - len(x), ch), dtype=x.dtype)])
    x = x[:n]
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.round(x * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return out


# ---------------------------------------------------------------- 2. hoạt động giọng hát

def _hysteresis(score: np.ndarray, hi: float, lo: float) -> np.ndarray:
    """Bật khi vượt ngưỡng cao, giữ tới khi rơi dưới ngưỡng thấp."""
    above_lo = score >= lo
    mask = np.zeros(len(score), dtype=bool)
    for a, b in _runs(above_lo):
        if np.any(score[a:b] >= hi):
            mask[a:b] = True
    return mask


def _regions_from_mask(mask: np.ndarray, hop: float) -> list[list[int]]:
    """Gộp khoảng trống < MERGE_GAP rồi bỏ đoạn < MIN_REGION. Trả về [[a, b)] theo khung."""
    runs = [list(r) for r in _runs(mask)]
    merged: list[list[int]] = []
    for a, b in runs:
        if merged and (a - merged[-1][1]) * hop < MERGE_GAP:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [r for r in merged if (r[1] - r[0]) * hop >= MIN_REGION]


def _pick_onsets(env_db: np.ndarray, active: np.ndarray, hop: float, min_rise: float) -> list[int]:
    """Điểm vào âm tiết: đỉnh của độ tăng năng lượng (dB) trong 20 ms, cách nhau >= 70 ms,
    mức tăng từ đáy trước đó >= min_rise dB. Mốc đặt ở chỗ đường bao vượt 25% quãng đáy->đỉnh."""
    lag = max(1, int(round(0.020 / hop)))
    nov = np.zeros(len(env_db))
    nov[lag:] = env_db[lag:] - env_db[:-lag]
    nov = np.maximum(nov, 0)
    reach = max(1, int(round(0.080 / hop)))
    min_dist = max(1, int(round(0.070 / hop)))
    n = len(env_db)
    ahead = np.minimum(np.arange(n) + lag, n - 1)
    is_peak = (nov >= 1.0) & (nov >= np.roll(nov, 1)) & (nov > np.roll(nov, -1)) & (active | active[ahead])
    cand = np.flatnonzero(is_peak)
    taken = np.zeros(n, dtype=bool)
    picks: list[int] = []
    for p in cand[np.argsort(-nov[cand], kind="stable")]:
        a = max(0, p - reach)
        lo_i = a + int(np.argmin(env_db[a:p + 1]))
        hi_v = float(np.max(env_db[p:min(n, p + reach)]))
        lo_v = float(env_db[lo_i])
        if hi_v - lo_v < min_rise:
            continue
        cross = lo_v + 0.25 * (hi_v - lo_v)
        seg = env_db[lo_i:p + lag + 1]
        k = lo_i + int(np.argmax(seg >= cross)) if np.any(seg >= cross) else int(p)
        if taken[max(0, k - min_dist + 1):k + min_dist].any():
            continue
        taken[k] = True
        picks.append(int(k))
    return sorted(picks)


def _band_shape(P: np.ndarray, freqs: np.ndarray, n_bands: int = 16) -> np.ndarray:
    """Năng lượng dB trong các dải chia theo log 300–3400 Hz, trừ trung bình (chỉ giữ hình dạng phổ)."""
    edges = np.geomspace(VOCAL_BAND[0], VOCAL_BAND[1], n_bands + 1)
    bands = np.stack([P[:, (freqs >= lo) & (freqs < hi)].sum(axis=1) for lo, hi in zip(edges, edges[1:])], axis=1)
    L = 10 * np.log10(bands + 1e-10)
    return L - L.mean(axis=1, keepdims=True)


def _features(y: np.ndarray, source: str) -> dict:
    """Đặc trưng theo khung 5 ms: đường bao dải giọng (dB), độ biến đổi phổ, độ phẳng phổ, điểm số giọng."""
    hop = HOP
    band = _filter_same(y, _bandpass_fir(SR, *VOCAL_BAND))
    env_db = _db(_frame_power(band, SR, hop, 0.020))
    P = _stft_power(y, SR, hop)
    freqs = np.fft.rfftfreq(512, 1 / SR)
    n = min(len(env_db), len(P))
    env_db, P = env_db[:n], P[:n]
    # độ biến đổi phổ: so hình dạng phổ (trung bình 200 ms để rung giọng không tính là đổi phổ)
    # với chính nó 100 ms trước — đổi nguyên âm / phụ âm làm giá trị này tăng mạnh
    shape = _moving_mean(_band_shape(P, freqs, 12), int(round(0.2 / hop)))
    lag = int(round(0.1 / hop))
    flux = np.zeros(n)
    flux[lag:] = np.mean(np.abs(shape[lag:] - shape[:-lag]), axis=1)
    inband = P[:, (freqs >= VOCAL_BAND[0]) & (freqs < VOCAL_BAND[1])].astype(np.float64) + 1e-10
    flat = np.exp(np.mean(np.log(inband), axis=1)) / np.mean(inband, axis=1)
    feats = {"env_db": env_db, "flux": flux, "flat": flat, "n": n}
    if source == "mix":
        feats["core_db"] = _db(P[:, (freqs >= MIX_CORE_BAND[0]) & (freqs < MIX_CORE_BAND[1])]
                               .sum(axis=1).astype(np.float64))
    return feats


def _stem_detect(f: dict) -> tuple[np.ndarray, dict]:
    env = f["env_db"]
    peak = float(np.percentile(env, 99.5))
    floor = max(float(np.percentile(env, 10)), peak - 65.0)
    span = peak - floor
    hi = floor + 0.40 * span
    lo = floor + 0.30 * span
    mask = _hysteresis(env, hi, lo)
    return mask, {"peak_db": peak, "floor_db": floor, "th_hi": hi, "th_lo": lo, "span": span}


def _running_percentile(x: np.ndarray, q: float, half: int, step: int) -> np.ndarray:
    """Phân vị q trượt trong cửa sổ ±half khung, tính thưa mỗi step khung rồi nội suy."""
    xd = x[::step]
    hw = max(1, half // step)
    pad = np.pad(xd, (hw, hw), mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, 2 * hw + 1)
    v = np.percentile(win, q, axis=1)
    return np.interp(np.arange(len(x)), np.arange(len(xd)) * step, v)


def _mix_detect(f: dict) -> tuple[np.ndarray, dict]:
    """Ước lượng khi chỉ có bản phối (độ tin cậy luôn THẤP).

    Năng lượng dải lõi giọng 500–3400 Hz (bỏ phần dưới nơi bass/pad dày đặc) phải đồng thời:
    - nổi trên nền nhạc quanh đó (phân vị 15% trượt ±4 s) ít nhất MIX_ON_DB, và
    - không thấp hơn mức giọng điển hình của bài (phân vị 95%) quá MIX_GLOBAL_DB;
    khung có phổ phẳng (trống, shaker, phụ âm xì) không được tính là giọng.
    Một đoạn đã bật được kéo dài tiếp khi âm vẫn giữ nguyên phổ (chữ ngân ở nốt thấp, phần lớn
    năng lượng nằm dưới 500 Hz) và còn nổi trên nền nhạc; khi giọng tắt, phổ đổi hẳn nên dừng.
    """
    hop = HOP
    core = _smooth(f["core_db"], int(0.03 / hop))
    ref = float(np.percentile(core, 95))
    present = core > ref - 45.0                # bỏ khung gần im lặng (đầu/cuối bài, đoạn fade)
    core_c = np.where(present, core, ref - 45.0)
    floor = _running_percentile(core_c, 15, int(4.0 / hop), int(0.05 / hop))
    local = core_c - floor
    globl = core_c - (ref - MIX_GLOBAL_DB)
    score = np.minimum(local, globl + MIX_ON_DB)
    score = np.where(present & (f["flat"] < 0.3), score, -10.0)
    mask = _hysteresis(score, MIX_ON_DB, MIX_OFF_DB)
    cont = (local >= MIX_OFF_DB) & (core_c >= ref - MIX_GLOBAL_DB - 10.0) & (f["flux"] <= SUSTAIN_FLUX)
    tol = int(round(0.05 / hop))
    for _a, b in _runs(mask):
        k = b
        while k < len(mask) and cont[k:k + tol + 1].any():
            k += 1
        while k > b and not cont[k - 1]:
            k -= 1
        mask[b:k] = True
    return mask, {"score": score, "ref_db": ref}


def vocal_activity(path: str | Path, source: str = "stem") -> dict:
    """Tìm các đoạn có giọng hát.

    source="stem": file giọng tách (độ tin cậy "cao"); source="mix": chỉ có bản phối,
    dùng heuristic dải giọng (độ tin cậy "thap").
    Trả về {source, confidence, hop, duration, intro_end, outro_start,
            regions [{start, end}], pauses [{start, end}], sustains [{start, end}],
            fast [{start, end, rate}], onsets [t, ...]}.
    - regions: đoạn hát (ngưỡng thích nghi trên nền nhiễu, trễ bật/tắt, gộp khe < 200 ms, bỏ đoạn < 150 ms).
    - pauses: khe >= 0,25 s giữa hai đoạn hát (không tính nhạc dạo đầu/kết — xem intro_end/outro_start).
    - sustains: âm liền mạch >= 0,8 s, không có điểm vào mới, năng lượng và phổ ổn định (chữ ngân).
    - fast: chuỗi âm tiết có tốc độ >= 5 âm tiết/giây.
    - onsets: điểm vào âm tiết (dò đỉnh đường bao).
    """
    if source not in ("stem", "mix"):
        raise ValueError("source phải là 'stem' hoặc 'mix'")
    y = load_mono(path)
    duration = len(y) / SR
    hop = HOP
    f = _features(y, source)
    if source == "stem":
        mask, info = _stem_detect(f)
        env_on = f["env_db"]
        # giọng tách mà gần như không có tương phản giọng / nền thì cũng không tin được
        confidence = "cao" if info["span"] >= 20.0 else "thap"
    else:
        mask, _info = _mix_detect(f)
        env_on = _smooth(f["core_db"], 3)
        confidence = "thap"
    regs = _regions_from_mask(mask, hop)
    active = np.zeros(f["n"], dtype=bool)
    for a, b in regs:
        active[a:b] = True
    onsets_i = _pick_onsets(env_on, active, hop, min_rise=4.0)
    # mỗi đoạn hát bắt đầu bằng một điểm vào
    for a, _b in regs:
        if not any(abs(i - a) * hop < 0.07 for i in onsets_i):
            onsets_i.append(a)
    onsets_i = sorted({int(i) for i in onsets_i})
    onsets = [round(i * hop, 3) for i in onsets_i]
    regions = [{"start": round(a * hop, 3), "end": round(b * hop, 3)} for a, b in regs]

    pauses = [{"start": r0["end"], "end": r1["start"]} for r0, r1 in zip(regions, regions[1:])
              if r1["start"] - r0["end"] >= MIN_PAUSE]
    sustains = _find_sustains(f, regs, onsets_i, hop)
    fast = _find_fast(onsets, regions)
    return {
        "source": source, "confidence": confidence, "hop": hop, "duration": round(duration, 3),
        "intro_end": regions[0]["start"] if regions else None,
        "outro_start": regions[-1]["end"] if regions else None,
        "regions": regions, "pauses": pauses, "sustains": sustains, "fast": fast, "onsets": onsets,
    }


def _find_sustains(f: dict, regs: list[list[int]], onsets_i: list[int], hop: float) -> list[dict]:
    """Chữ ngân: quãng giữa hai điểm vào (hoặc tới cuối đoạn hát) dài >= 0,8 s, trong đó
    năng lượng lệch trung vị <= 6 dB và phổ ổn định (độ biến đổi phổ <= SUSTAIN_FLUX)."""
    env, flux = f["env_db"], f["flux"]
    gap_ok = int(round(0.05 / hop))
    out = []
    for a, b in regs:
        cuts = [a] + [i for i in onsets_i if a < i < b] + [b]
        for s, e in zip(cuts, cuts[1:]):
            if (e - s) * hop < MIN_SUSTAIN:
                continue
            seg = env[s:e]
            stable = (np.abs(seg - np.median(seg)) <= 6.0) & (flux[s:e] <= SUSTAIN_FLUX)
            merged: list[list[int]] = []
            for ra, rb in _runs(stable):
                if merged and ra - merged[-1][1] <= gap_ok:
                    merged[-1][1] = rb
                else:
                    merged.append([ra, rb])
            if not merged:
                continue
            ra, rb = max(merged, key=lambda r: r[1] - r[0])
            if (rb - ra) < 0.6 * (e - s) or (rb - ra) * hop < 0.5:
                continue
            # chữ ngân tính từ điểm vào của chữ (sườn vào + lướt cao độ thuộc về chữ đó)
            # tới lúc tắt tiếng, trừ khi phổ đổi hẳn giữa chừng (nối sang nguyên âm khác)
            t0 = s if ra * hop <= 0.35 else s + ra
            t1 = e if (e - s - rb) * hop <= 0.2 else s + rb
            if (t1 - t0) * hop >= MIN_SUSTAIN:
                out.append({"start": round(t0 * hop, 3), "end": round(t1 * hop, 3)})
    return out


def _find_fast(onsets: list[float], regions: list[dict]) -> list[dict]:
    """Chuỗi điểm vào liên tiếp (khoảng cách <= 0,25 s, không vắt qua chỗ nghỉ) có tốc độ >= 5/giây
    và ít nhất 5 âm tiết."""
    def region_of(t: float) -> int:
        for k, r in enumerate(regions):
            if r["start"] - 0.07 <= t <= r["end"]:
                return k
        return -1
    out = []
    run = [onsets[0]] if onsets else []
    for prev, t in zip(onsets, onsets[1:]):
        if t - prev <= 0.25 and region_of(t) == region_of(prev):
            run.append(t)
            continue
        out.extend(_fast_from_run(run, regions, region_of))
        run = [t]
    out.extend(_fast_from_run(run, regions, region_of))
    return out


def _fast_from_run(run: list[float], regions: list[dict], region_of) -> list[dict]:
    if len(run) < 5:
        return []
    rate = (len(run) - 1) / (run[-1] - run[0])
    if rate < FAST_RATE:
        return []
    ioi = float(np.median(np.diff(run)))
    end = run[-1] + ioi
    k = region_of(run[-1])
    if k >= 0:
        end = min(max(end, run[-1] + 0.05), regions[k]["end"])
    return [{"start": round(float(run[0]), 3), "end": round(float(end), 3), "rate": round(float(rate), 2)}]


# ---------------------------------------------------------------- 3. gắn câu vào giọng thật

def snap_lines(lines: list[dict], activity: dict, max_shift: float = 1.5) -> list[dict]:
    """Gắn mỗi câu (mốc LRC) vào giọng thật.

    Vào: [{"id", "start", "end", "text"}] (end có thể None -> lấy start câu sau).
    Ra: bản sao các dict theo đúng thứ tự vào, thêm voice_start, voice_end,
    snap_delta (= voice_start - start), late (trễ > 0,25 s), matched.
    - voice_start = đầu đoạn hát / điểm vào âm tiết ĐẦU TIÊN từ (start - 0,3 s) tới (start + max_shift),
      và sau voice_start của câu trước. Không tìm thấy -> giữ mốc LRC, matched=False.
    - voice_end = cuối các đoạn hát bắt đầu trước voice_start của câu sau (cắt tại đó nếu hát liền);
      câu cuối lấy trọn các đoạn hát bắt đầu trước end + max_shift (gồm cả chữ ngân dài).
    Câu không có start: voice_* = None, matched=False.
    """
    regions = activity.get("regions") or []
    cand = sorted({float(r["start"]) for r in regions} | {float(t) for t in activity.get("onsets") or []})
    items = [dict(l) for l in lines]
    timed = sorted((l for l in items if l.get("start") is not None), key=lambda l: float(l["start"]))
    for i, l in enumerate(timed):
        if l.get("end") is None and i + 1 < len(timed):
            l["end"] = timed[i + 1]["start"]
    prev_vs = -math.inf
    for l in timed:
        s = float(l["start"])
        lo = max(s - 0.3, prev_vs + 0.05)
        hit = next((t for t in cand if lo <= t <= s + max_shift), None)
        if hit is None:
            l.update(voice_start=round(s, 3), matched=False)
        else:
            l.update(voice_start=round(hit, 3), matched=True)
            prev_vs = hit
    for i, l in enumerate(timed):
        vs = l["voice_start"]
        nxt = next((m["voice_start"] for m in timed[i + 1:] if m["voice_start"] > vs), None)
        own_end = None if l.get("end") is None else float(l["end"])
        if not l["matched"]:
            ve = own_end if own_end is not None else (nxt if nxt is not None else vs)
        else:
            if nxt is not None:
                limit = nxt
            elif own_end is not None:
                limit = max(own_end + max_shift, vs)
            else:
                limit = math.inf
            ends = [float(r["end"]) for r in regions if r["end"] > vs and r["start"] < limit]
            ve = max(ends) if ends else (own_end if own_end is not None else vs)
            if nxt is not None:
                ve = min(ve, nxt)
        l["voice_end"] = round(max(ve, vs), 3)
        l["snap_delta"] = round(l["voice_start"] - float(l["start"]), 3)
        l["late"] = bool(l["matched"] and l["snap_delta"] > LATE_THRESHOLD)
    for l in items:
        if l.get("start") is None:
            l.update(voice_start=None, voice_end=None, snap_delta=None, late=False, matched=False)
    return items


# ---------------------------------------------------------------- 4. điểm cắt cảnh dài

class SplitPoint(float):
    """Một điểm cắt (giây) — vẫn là float, kèm thuộc tính kind:
    "pause" (giữa chỗ nghỉ / nhạc dạo), "onset_gap" (không có chỗ nghỉ: giữa hai điểm vào âm tiết cách
    xa nhau nhất) hoặc "even" (không có cả điểm vào: chia đều)."""

    kind: str

    def __new__(cls, value: float, kind: str):
        obj = super().__new__(cls, round(float(value), 3))
        obj.kind = kind
        return obj


def split_points(start: float, end: float, activity: dict, max_len: float = 8.0) -> list[float]:
    """Điểm cắt cảnh [start, end] sao cho mỗi mảnh <= max_len (giây) để làm hát nhép.

    Thứ tự ưu tiên (chọn tổ hợp điểm cắt có tổng "chi phí" nhỏ nhất bằng quy hoạch động):
    1. Cắt trong chỗ nghỉ (pauses, cùng nhạc dạo trước intro_end và nhạc kết sau outro_start):
       ưu tiên chỗ nghỉ dài nhất, đặt ở GIỮA chỗ nghỉ; ít mảnh nhất có thể. kind="pause".
    2. Dự phòng khi đoạn cần cắt không có chỗ nghỉ: cắt trong khe giữa hai điểm vào âm tiết liền
       nhau cách xa nhau nhất (thường là chỗ lấy hơi ngắn hoặc sau một chữ kéo dài), đặt 40 ms trước
       tiếng sau (hoặc ở giữa nếu hai tiếng rất sát) để không cắt ngang nguyên âm. kind="onset_gap".
    3. Không có cả điểm vào âm tiết (ví dụ chưa phân tích được): chia theo lưới đều. kind="even".
    Kết quả: list float tăng dần (thực chất là SplitPoint, có thuộc tính .kind cho biết loại điểm
    cắt; json.dumps vẫn ra số thực bình thường). Đoạn đã <= max_len thì trả về [].
    """
    if max_len <= 0:
        raise ValueError("max_len phải > 0")
    a0, b0 = float(start), float(end)
    if b0 - a0 <= max_len + 1e-9:
        return []
    min_piece = min(0.5, max_len / 4)
    lo, hi = a0 + min_piece, b0 - min_piece
    silences = [(float(p["start"]), float(p["end"])) for p in activity.get("pauses") or []]
    if activity.get("intro_end") is not None:
        silences.append((0.0, float(activity["intro_end"])))
    if activity.get("outro_start") is not None:
        silences.append((float(activity["outro_start"]),
                         max(float(activity.get("duration") or 0.0), float(activity["outro_start"]), b0)))
    cands: list[tuple[float, str, float]] = []   # (thời điểm, loại, chi phí)
    for s, e in silences:
        s2, e2 = max(s, lo), min(e, hi)
        if e2 - s2 < 0.02:
            continue
        length = e2 - s2
        mid = (s2 + e2) / 2
        bonus = min(length, 2.0)                       # chỗ nghỉ càng dài càng tốt
        pts = {mid} | set(np.linspace(s2, e2, max(3, int(length / (max_len / 4)) + 1)).tolist())
        for t in pts:
            off_center = abs(t - mid) / max(length / 2, 1e-6)   # 0 ở giữa, 1 ở mép
            cands.append((t, "pause", 10.0 - bonus + 2.0 * off_center))
    onsets = sorted(float(t) for t in activity.get("onsets") or [] if a0 < t < b0)
    in_silence = lambda t: any(s <= t <= e for s, e in silences)  # noqa: E731
    for t0, t1 in zip(onsets, onsets[1:]):
        m = max((t0 + t1) / 2, t1 - 0.04)          # ngay trước tiếng sau: rơi vào khe giữa hai tiếng
        if lo <= m <= hi and not in_silence(m):
            cands.append((m, "onset_gap", 100.0 - 10.0 * min(t1 - t0, 5.0)))
    step = min(0.25, max_len / 4)
    for t in np.arange(lo, hi + 1e-9, step):
        cands.append((float(t), "even", 1000.0))
    cands.sort()
    nodes = [(a0, "start", 0.0)] + cands + [(b0, "end", 0.0)]
    n = len(nodes)
    best = [math.inf] * n
    back = [-1] * n
    best[0] = 0.0
    first = 0
    for j in range(1, n):
        tj = nodes[j][0]
        while nodes[first][0] < tj - max_len - 1e-9:
            first += 1
        for i in range(first, j):
            if best[i] == math.inf or tj - nodes[i][0] < min_piece - 1e-9 and j != n - 1:
                continue
            c = best[i] + nodes[j][2]
            if c < best[j]:
                best[j], back[j] = c, i
    out: list[SplitPoint] = []
    j = back[n - 1]
    while j > 0:
        out.append(SplitPoint(nodes[j][0], nodes[j][1]))
        j = back[j]
    if out and all(p.kind == "even" for p in out):
        k = math.ceil((b0 - a0) / max_len - 1e-9)       # không có mốc nào: chia đều thật sự
        out = [SplitPoint(a0 + i * (b0 - a0) / k, "even") for i in range(1, k)]
    return sorted(out)

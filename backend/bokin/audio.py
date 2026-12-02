"""Đọc và phân tích audio bằng FFmpeg + numpy (không cần thư viện nặng).

- probe(): thời lượng thật, codec, tần số mẫu (ffprobe)
- peaks(): dữ liệu waveform cho giao diện
- analyze(): nhịp (tempo), phách, phách mạnh đầu ô nhịp, năng lượng, điểm đổi đoạn
Kết quả chỉ để GỢI Ý điểm cắt; người dựng luôn chỉnh lại được.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

SR = 22050
HOP = 512


class AudioError(RuntimeError):
    pass


def probe(path: Path) -> dict:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration,format_name,bit_rate:stream=codec_type,codec_name,sample_rate,channels,duration",
             "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    except subprocess.CalledProcessError as e:
        raise AudioError(f"Không đọc được file âm thanh: {e.stderr.strip()[:300]}") from e
    info = json.loads(out)
    streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    if not streams:
        raise AudioError("File không có luồng âm thanh.")
    s = streams[0]
    dur = float(info.get("format", {}).get("duration") or s.get("duration") or 0)
    if dur <= 0:
        raise AudioError("Không xác định được thời lượng bài hát.")
    return {"duration": round(dur, 3), "codec": s.get("codec_name"), "sample_rate": int(s.get("sample_rate") or 0),
            "channels": int(s.get("channels") or 0), "format": info.get("format", {}).get("format_name"),
            "bit_rate": int(info.get("format", {}).get("bit_rate") or 0)}


def decode_mono(path: Path, sr: int = SR) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def peaks(y: np.ndarray, sr: int = SR, per_sec: int = 50) -> dict:
    step = max(1, sr // per_sec)
    n = len(y) // step
    if n == 0:
        return {"per_sec": per_sec, "data": []}
    blocks = y[: n * step].reshape(n, step)
    mx = np.abs(blocks).max(axis=1)
    norm = float(mx.max()) or 1.0
    return {"per_sec": sr / step, "data": np.round(mx / norm, 3).tolist()}


def _stft_mag(y: np.ndarray, n_fft: int = 2048, hop: int = HOP) -> np.ndarray:
    if len(y) < n_fft:
        y = np.pad(y, (0, n_fft - len(y)))
    n_frames = 1 + (len(y) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n_frames)[:, None]
    win = np.hanning(n_fft).astype(np.float32)
    frames = y[idx] * win
    return np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)  # (frames, bins)


def _band_edges(sr: int, n_fft: int, edges_hz: list[float]) -> list[tuple[int, int]]:
    hz_per_bin = sr / n_fft
    b = [int(e / hz_per_bin) for e in edges_hz]
    return list(zip(b[:-1], b[1:]))


def _tempo(onset: np.ndarray, fps: float) -> float:
    o = onset - onset.mean()
    ac = np.correlate(o, o, mode="full")[len(o) - 1:]
    min_lag, max_lag = int(fps * 60 / 200), int(fps * 60 / 50)
    lags = np.arange(min_lag, min(max_lag, len(ac) - 1))
    if len(lags) == 0:
        return 90.0
    bpm = 60 * fps / lags
    prior = np.exp(-0.5 * (np.log2(bpm / 90.0) / 0.9) ** 2)
    score = ac[lags] * prior
    best = lags[int(np.argmax(score))]
    # tinh chỉnh bằng nội suy parabol
    if 1 <= best < len(ac) - 1:
        a, b, c = ac[best - 1], ac[best], ac[best + 1]
        denom = a - 2 * b + c
        shift = 0.5 * (a - c) / denom if denom else 0
        best = best + float(np.clip(shift, -0.5, 0.5))
    return float(60 * fps / best)


def _beat_track(onset: np.ndarray, fps: float, bpm: float, tightness: float = 100.0) -> np.ndarray:
    period = 60 * fps / bpm
    n = len(onset)
    score = onset.astype(np.float64).copy()
    back = -np.ones(n, dtype=int)
    lo, hi = int(round(period / 2)), int(round(period * 2))
    for t in range(n):
        start, end = max(0, t - hi), t - lo
        if end <= start:
            continue
        prev = np.arange(start, end)
        pen = -tightness * (np.log((t - prev) / period)) ** 2
        cand = score[prev] + pen
        k = int(np.argmax(cand))
        score[t] = onset[t] + cand[k]
        back[t] = prev[k]
    # điểm kết thúc: phách mạnh nhất trong chu kỳ cuối
    tail = max(0, n - int(period))
    t = tail + int(np.argmax(score[tail:])) if n else 0
    beats = []
    while t >= 0:
        beats.append(t)
        t = back[t]
    return np.array(beats[::-1], dtype=int)


def analyze(y: np.ndarray, sr: int = SR) -> dict:
    duration = len(y) / sr
    if duration < 2:
        return {"tempo": None, "beats": [], "downbeats": [], "energy": [], "novelty": [], "duration": duration}
    mag = _stft_mag(y)
    fps = sr / HOP
    logmag = np.log1p(10 * mag)
    flux = np.maximum(0, np.diff(logmag, axis=0, prepend=logmag[:1]))
    onset = flux.mean(axis=1)
    onset = np.convolve(onset, np.hanning(5) / np.hanning(5).sum(), mode="same")
    onset = onset / (onset.std() + 1e-9)
    bands = _band_edges(sr, 2048, [30, 150, 400, 1000, 2500, 6000, 10000])
    low_onset = flux[:, bands[0][0]:bands[0][1]].mean(axis=1)

    bpm = _tempo(onset, fps)
    beat_idx = _beat_track(onset, fps, bpm)
    offset = 1024 / sr  # tâm cửa sổ STFT
    beat_t = beat_idx / fps + offset
    # bỏ phách ở đoạn lặng đầu/cuối
    rms = np.sqrt((mag ** 2).mean(axis=1))
    thr = 0.08 * np.percentile(rms, 95)
    loud = np.where(rms > thr)[0]
    first_sound = float(loud[0] / fps) if len(loud) else 0.0
    last_sound = float(loud[-1] / fps + offset) if len(loud) else duration
    keep = (beat_t >= first_sound - 0.05) & (beat_t <= last_sound + 0.05)
    beat_idx, beat_t = beat_idx[keep], beat_t[keep]

    # phách mạnh: pha có năng lượng trầm (trống/bass) lớn nhất
    downbeats: list[float] = []
    if len(beat_idx) >= 8:
        strengths = [low_onset[beat_idx[k::4]].mean() for k in range(4)]
        phase = int(np.argmax(strengths))
        downbeats = [round(float(t), 3) for t in beat_t[phase::4]]

    # năng lượng & đặc trưng theo phách
    feats, energy = [], []
    edges = list(beat_idx) + [len(mag)]
    for a, b in zip(edges[:-1], edges[1:]):
        seg = mag[a:max(a + 1, b)]
        energy.append(float(np.sqrt((seg ** 2).mean())))
        feats.append([float(np.log1p(seg[:, lo:hi].mean())) for lo, hi in bands])
    e = np.array(energy) if energy else np.zeros(0)
    if len(e):
        e = e / (e.max() + 1e-9)

    # điểm đổi đoạn (novelty) theo ô nhịp
    novelty: list[dict] = []
    if len(feats) >= 16:
        f = np.array(feats)
        f = (f - f.mean(0)) / (f.std(0) + 1e-9)
        w = 4  # 4 phách mỗi bên
        nov = np.zeros(len(f))
        for i in range(w, len(f) - w):
            nov[i] = np.linalg.norm(f[i - w:i].mean(0) - f[i:i + w].mean(0)) + abs(e[i - w:i].mean() - e[i:i + w].mean()) * 3
        if nov.max() > 0:
            nov = nov / nov.max()
        for i in range(1, len(nov) - 1):
            if nov[i] >= 0.35 and nov[i] == nov[max(0, i - 6):i + 7].max():
                novelty.append({"t": round(float(beat_t[i]), 3), "strength": round(float(nov[i]), 3)})

    return {
        "duration": round(duration, 3),
        "tempo": round(bpm, 2),
        "beats": [round(float(t), 3) for t in beat_t],
        "downbeats": downbeats,
        "energy": [[round(float(t), 3), round(float(v), 3)] for t, v in zip(beat_t, e)],
        "novelty": novelty,
        "first_sound": round(first_sound, 3),
        "last_sound": round(last_sound, 3),
    }


def analyze_file(path: Path) -> tuple[dict, dict]:
    y = decode_mono(path)
    return peaks(y), analyze(y)

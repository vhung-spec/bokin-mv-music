"""Tạo bài hát thử cho chế độ "một ca sĩ hát nhép theo bản thu gốc".

Toàn bộ âm thanh được tổng hợp bằng numpy (không dùng bản ghi có bản quyền,
không cần giọng đọc TTS). Giọng hát là giọng tổng hợp có cao độ: nguồn hài âm
(xung thanh môn, phổ nghiêng) đi qua 3 cộng hưởng formant của nguyên âm, mỗi
âm tiết có đường bao riêng (vào tiếng ~30 ms, nghỉ ngắn giữa các âm tiết).

Cấu trúc (~31 s; thời gian là giọng THẬT, ghi trong truth.json):
- 0–6 s: nhạc dạo (hợp âm pad, bass, bộ gõ nhẹ, tiếng gảy).
- Câu 1 (6,00–11,16): tốc độ thường (~2,8 âm tiết/giây), thể lục bát 6 + 8 tiếng.
- Câu 2 (11,86–14,33): hát NHANH (~6,7 âm tiết/giây), sau đó NGHỈ ~1 s.
- Câu 3 (15,38–20,55): ca sĩ vào TRỄ 0,6 s so với mốc ghi trong lyrics.lrc.
- Câu 4 (21,25–27,07): chữ cuối "về" NGÂN DÀI 2,5 s (cao độ ổn định, rung nhẹ).
- ~4 s nhạc kết (có fade).

Kết quả trong thư mục --out:
  mix.mp3            bản phối (nhạc + giọng), 44,1 kHz stereo 128 kbps
  vocal.wav          giọng tách chuẩn, khớp mẫu với mix, cùng thời lượng (22,05 kHz mono 16-bit)
  vocal_late120.wav  giọng tách trễ 120 ms (cùng thời lượng) — thử lệch đồng bộ
  vocal_short.wav    giọng tách bị cắt thiếu 0,5 s ở cuối — thử lệch thời lượng
  lyrics.lrc         lời có mốc (câu 3 ghi SỚM 0,6 s so với giọng thật)
  truth.json         đáp án: mốc giọng thật từng câu, từng âm tiết, đoạn nhanh, đoạn ngân, đoạn nghỉ

Cách chạy:
    backend/.venv/bin/python tools/make_lipsync_test_song.py --out samples/lipsync_test
Kết quả luôn giống nhau (hạt giống ngẫu nhiên cố định).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import unicodedata
import wave
from pathlib import Path

import numpy as np

SR = 44100            # tần số tổng hợp + bản phối
STEM_SR = 22050       # tần số giọng tách (giữ thư mục mẫu nhỏ)
SEED = 20261203
BPM = 80.0
BEAT = 60.0 / BPM     # 0,75 s
BAR = 4 * BEAT        # 3 s
INTRO_END = 6.0
OUTRO_LEN = 4.2
LATE_SHIFT = 0.6      # câu 3: giọng thật vào sau mốc LRC 0,6 s
STEM_DELAY_MS = 120
STEM_SHORT_S = 0.5

ROOT = Path(__file__).resolve().parents[1]
NOTE = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def hz(name: str) -> float:
    pitch, octave = name[:-1], int(name[-1])
    return 440.0 * 2 ** ((NOTE[pitch] + (octave + 1) * 12 - 69) / 12)


# ---------------------------------------------------------------- lời + giai điệu
# Mỗi câu: (lời, [độ dài âm tiết], khoảng nghỉ giữa âm tiết, [nốt], {vị trí: nghỉ lấy hơi thêm})
# Câu 1 & 3 theo thể lục bát (6 + 8 tiếng) có một nhịp lấy hơi ngắn 0,15 s (vẫn tính là một câu).
LINES = [
    {
        "text": "Chiều nay mẹ đứng bên hiên nhìn ra ngõ vắng mong tin con về",
        "durs": [0.26, 0.26, 0.32, 0.26, 0.26, 0.42, 0.26, 0.26, 0.30, 0.26, 0.26, 0.30, 0.26, 0.55],
        "gap": 0.06, "breath": {5: 0.15},
        "notes": ["A4", "C5", "E5", "D5", "C5", "A4", "C5", "D5", "E5", "G5", "E5", "D5", "C5", "D5"],
        "kind": "thường",
    },
    {
        "text": "Phố đông xe chạy ngược xuôi con đi mãi chẳng kịp nhìn lại quê nhà mình",
        "durs": [0.11] * 15 + [0.22],
        "gap": 0.04, "breath": {},
        "notes": ["E5", "E5", "D5", "E5", "G5", "E5", "D5", "C5", "D5", "E5", "D5", "C5", "A4", "C5", "D5", "E5"],
        "kind": "nhanh",
    },
    {
        "text": "Gió đưa câu hát ầu ơ ru con giấc ngủ say mơ thuở nào",
        "durs": [0.28, 0.26, 0.30, 0.26, 0.30, 0.42, 0.26, 0.26, 0.30, 0.26, 0.28, 0.30, 0.26, 0.50],
        "gap": 0.06, "breath": {5: 0.15},
        "notes": ["E5", "D5", "C5", "D5", "E5", "A4", "C5", "D5", "E5", "D5", "C5", "B4", "A4", "B4"],
        "kind": "vào trễ",
    },
    {
        "text": "Bên hiên mẹ vẫn đợi chờ mẹ ơi con về",
        "durs": [0.28, 0.30, 0.26, 0.30, 0.28, 0.40, 0.26, 0.30, 0.28, 2.50],
        "gap": 0.06, "breath": {5: 0.12},
        "notes": ["C5", "D5", "E5", "D5", "C5", "B4", "C5", "D5", "B4", "A4"],
        "kind": "ngân cuối",
    },
]
LINE_STARTS = [INTRO_END, None, None, None]   # thời điểm giọng thật vào; câu sau tính theo khoảng nghỉ
GAPS_AFTER = [0.70, 1.05, 0.70]               # khoảng lặng sau câu 1, 2 (= ĐOẠN NGHỈ), 3

VOWELS = {  # (F1, F2, F3), băng thông (B1, B2, B3)
    "a": ((800, 1250, 2600), (90, 110, 160)),
    "e": ((480, 1900, 2600), (70, 100, 160)),
    "i": ((300, 2250, 3000), (60, 100, 170)),
    "o": ((520, 900, 2500), (70, 90, 150)),
    "u": ((330, 800, 2400), (60, 90, 150)),
    "ơ": ((540, 1350, 2500), (70, 100, 150)),
    "ư": ((360, 1400, 2400), (60, 100, 150)),
}
FRICATIVE = ("ch", "x", "s", "th", "ph", "kh", "gi", "h")
PLOSIVE = ("b", "đ", "t", "c", "k", "q", "tr", "d")


def vowel_of(syl: str) -> str:
    """Nguyên âm chính của một tiếng (bỏ qua phụ âm đầu "gi", "qu")."""
    s = syl.lower()
    if s[:2] in ("gi", "qu") and len(s) > 2:
        s = s[2:]
    for ch in s:
        d = unicodedata.normalize("NFD", ch)
        base = d[0]
        if base in "aeiouy":
            if base == "o" and "\u031b" in d:
                return "ơ"
            if base == "u" and "\u031b" in d:
                return "ư"
            return "i" if base == "y" else base
    return "a"


def consonant_of(syl: str) -> str | None:
    s = syl.lower()
    for c in FRICATIVE:
        if s.startswith(c):
            return "fric"
    for c in PLOSIVE:
        if s.startswith(c):
            return "plos"
    return None


def timeline(lines: list[dict] | None = None, intro_end: float = INTRO_END,
             gaps: list[float] | None = None) -> list[dict]:
    """Tính mốc thật của từng âm tiết."""
    lines = LINES if lines is None else lines
    gaps = GAPS_AFTER if gaps is None else gaps
    out = []
    t = intro_end
    for i, spec in enumerate(lines):
        words = spec["text"].split()
        assert len(words) == len(spec["durs"]) == len(spec["notes"]), spec["text"]
        syl = []
        for k, (w, d, n) in enumerate(zip(words, spec["durs"], spec["notes"])):
            syl.append({"text": w, "onset": round(t, 4), "offset": round(t + d, 4), "note": n})
            t += d + spec["gap"] + spec["breath"].get(k, 0.0)
        end = syl[-1]["offset"]
        out.append({"id": i + 1, "text": spec["text"], "kind": spec["kind"], "syllables": syl,
                    "voice_start": syl[0]["onset"], "voice_end": end, "section": spec.get("section")})
        if i < len(gaps):
            t = end + gaps[i]
    return out


# ---------------------------------------------------------------- giọng hát tổng hợp

def _raised(n: int) -> np.ndarray:
    return 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / max(1, n))


def synth_vocal(lines: list[dict], n: int, rng: np.random.Generator) -> np.ndarray:
    f0 = np.full(n, hz("A4"))
    amp = np.zeros(n)
    formant = np.zeros((n, 3))
    bandw = np.ones((n, 3)) * 100.0
    cons = np.zeros(n)
    prev_f = None
    for line in lines:
        for s in line["syllables"]:
            i0, i1 = int(round(s["onset"] * SR)), int(round(s["offset"] * SR))
            m = i1 - i0
            tt = np.arange(m) / SR
            dur = m / SR
            target = hz(s["note"])
            start_f = target * 2 ** (-0.6 / 12) if prev_f is None else prev_f
            glide = np.minimum(1.0, tt / 0.06)
            fseg = start_f * (target / start_f) ** glide
            if dur > 0.35:   # rung nhẹ cho âm kéo dài
                depth = (0.3 if dur > 1.5 else 0.18) / 12
                ramp = np.clip((tt - 0.25) / 0.5, 0, 1)
                fseg = fseg * 2 ** (depth * ramp * np.sin(2 * np.pi * 5.4 * tt))
            f0[i0:i1] = fseg
            prev_f = target
            # đường bao: vào 30 ms, giảm rất nhẹ, nhả 30 ms (chữ ngân cuối nhả 150 ms)
            att = int(0.030 * SR)
            rel = int((0.15 if dur > 1.5 else 0.03) * SR)
            env = np.ones(m) * 10 ** (-1.5 * (tt / max(dur, 1e-3)) / 20)
            if dur > 1.5:
                env *= 1 + 0.04 * np.sin(2 * np.pi * 5.4 * tt + 0.5)
            env[:att] *= _raised(att)
            env[m - rel:] *= _raised(rel)[::-1]
            amp[i0:i1] = env * 10 ** (rng.uniform(-1.5, 1.5) / 20)   # nhấn nhá ±1,5 dB
            (f1, f2, f3), (b1, b2, b3) = VOWELS[vowel_of(s["text"])]
            formant[i0:i1] = (f1, f2, f3)
            bandw[i0:i1] = (b1, b2, b3)
            kind = consonant_of(s["text"])
            if kind:
                cl = int((0.035 if kind == "fric" else 0.015) * SR)
                cons[i0:i0 + cl] = (0.25 if kind == "fric" else 0.35) * np.hanning(cl)
    # vi dao động cao độ (jitter) nhỏ, mượt
    jit = rng.normal(0, 1, n // 441 + 2)
    jit = np.interp(np.arange(n) / 441, np.arange(len(jit)), jit)
    f0 = f0 * (1 + 0.003 * jit)
    phase = 2 * np.pi * np.cumsum(f0) / SR
    voiced = np.zeros(n)
    power = np.zeros(n)
    active = amp > 0
    idx = np.flatnonzero(active)
    ph, ff, fm, bw = phase[idx], f0[idx], formant[idx], bandw[idx]
    kmax = int(5500 / 330)
    for k in range(1, kmax + 1):
        fk = k * ff
        gain = 1.0 / k   # nguồn xung thanh môn + bức xạ: -6 dB/quãng tám
        for j in range(3):
            r = fk / fm[:, j]
            gain = gain / np.sqrt((1 - r ** 2) ** 2 + (fk * bw[:, j] / fm[:, j] ** 2) ** 2)
        gain = np.where(fk < 5500, gain, 0.0)
        voiced[idx] += gain * np.sin(k * ph)
        power[idx] += 0.5 * gain ** 2
    # ca sĩ giữ độ to gần đều giữa các nguyên âm: chuẩn hóa công suất từng âm tiết
    voiced[idx] /= np.sqrt(power[idx])
    voiced /= np.max(np.abs(voiced)) + 1e-9
    breath = rng.normal(0, 1, n)
    breath = np.diff(np.concatenate([[0.0], breath]))   # hơi thở: nhiễu nghiêng lên cao
    sig = amp * (voiced + 0.02 * breath) + cons * 0.25 * breath
    return sig


# ---------------------------------------------------------------- nhạc nền

def _tone(freq: float, dur: float, attack: float, release: float, harmonics=(1.0, 0.3, 0.1)) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    sig = sum(a * np.sin(2 * np.pi * freq * (k + 1) * t) for k, a in enumerate(harmonics))
    env = np.minimum(1, t / attack) * np.minimum(1, np.maximum(0, (dur - t) / release))
    return sig * env


def _pluck(freq: float, dur: float, rng: np.random.Generator, decay: float = 0.995) -> np.ndarray:
    n = int(dur * SR)
    period = max(2, int(SR / freq))
    buf = rng.uniform(-1, 1, period)
    for _ in range(2):
        buf = 0.5 * (buf + np.roll(buf, 1))
    out = np.empty(n)
    pos = 0
    while pos < n:
        take = min(period, n - pos)
        out[pos:pos + take] = buf[:take]
        buf = decay * 0.5 * (buf + np.roll(buf, -1))
        pos += take
    return out * np.minimum(1, np.arange(n) / (0.002 * SR))


def _hit(dur: float, rng: np.random.Generator, tau: float = 0.012) -> np.ndarray:
    n = int(dur * SR)
    x = np.diff(np.concatenate([[0.0], rng.normal(0, 1, n)]))
    return x * np.exp(-np.arange(n) / (tau * SR))


def _kick(dur=0.3) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 55 * (1 + 2.0 * np.exp(-t / 0.03))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12)


def _add(track: np.ndarray, sig: np.ndarray, at: float, gain: float = 1.0) -> None:
    i = int(round(at * SR))
    if i >= len(track):
        return
    j = min(len(track), i + len(sig))
    track[i:j] += gain * sig[: j - i]


CHORDS = {
    "Am": ["A2", "C4", "E4", "A4"], "F": ["F2", "C4", "F4", "A4"], "C": ["C3", "C4", "E4", "G4"],
    "G": ["G2", "B3", "D4", "G4"], "Dm": ["D3", "D4", "F4", "A4"], "E7": ["E2", "D4", "G#4", "B4"],
}
PROGRESSION = ["Am", "E7", "Am", "F", "C", "G", "Am", "Dm", "E7", "Am", "Am"]


def synth_music(n: int, rng: np.random.Generator,
                vocal_spans: list[tuple[float, float]] | None = None) -> tuple[np.ndarray, np.ndarray]:
    total = n / SR
    pad_l, pad_r = np.zeros(n), np.zeros(n)
    bass, perc, gtr = np.zeros(n), np.zeros(n), np.zeros(n)
    bars = int(np.ceil(total / BAR))
    for b in range(bars):
        t0 = b * BAR
        notes = CHORDS[PROGRESSION[b % len(PROGRESSION)]]
        for k, nn in enumerate(notes[1:]):
            tone = _tone(hz(nn), BAR + 0.3, attack=0.5, release=0.6, harmonics=(1.0, 0.2, 0.05))
            _add(pad_l, tone, t0, 0.05 if k != 1 else 0.035)
            _add(pad_r, tone, t0 + 0.012, 0.035 if k != 1 else 0.05)
        _add(bass, _tone(hz(notes[0]), BEAT * 1.7, 0.01, 0.3, (1, 0.5, 0.2)), t0, 0.30)
        _add(bass, _tone(hz(notes[0]) * 1.5, BEAT * 1.5, 0.01, 0.3, (1, 0.5, 0.2)), t0 + 2 * BEAT, 0.26)
        # bộ gõ nhẹ: trống trầm phách 1 & 3, shaker móc đơn, gõ vành phách 2 & 4
        _add(perc, _kick(), t0, 0.40)
        _add(perc, _kick(), t0 + 2 * BEAT, 0.28)
        for e in range(8):
            _add(perc, _hit(0.05, rng, 0.008), t0 + e * BEAT / 2, 0.035 if e % 2 else 0.05)
        for e in (1, 3):
            _add(perc, _hit(0.08, rng, 0.02), t0 + e * BEAT, 0.07)
        # rải hợp âm (đàn gảy) — rõ hơn ở nhạc dạo/kết, nhỏ khi có giọng
        if vocal_spans is None:
            in_song = INTRO_END - 0.5 < t0 < total - OUTRO_LEN - 1.0
        else:  # bài trọn: đàn gảy rõ ở mọi ô nhịp không có giọng (dạo đầu, gian tấu, kết)
            in_song = any(a - 0.5 < t0 + BAR and t0 < b for a, b in vocal_spans)
        g = 0.05 if in_song else 0.12
        for beat, ni in [(0.0, 1), (1.0, 2), (1.5, 3), (2.5, 2), (3.0, 1), (3.5, 3)]:
            _add(gtr, _pluck(hz(notes[ni]), 1.0, rng), t0 + beat * BEAT, g)
    mono = bass + perc + gtr
    left, right = mono + pad_l, mono + pad_r
    fade = int(2.5 * SR)
    for ch in (left, right):
        ch[-fade:] *= np.linspace(1, 0, fade) ** 1.5
        ch[: int(0.05 * SR)] *= np.linspace(0, 1, int(0.05 * SR))
    return left, right


# ---------------------------------------------------------------- ghi file

def _ffmpeg(args: list[str], data: bytes | None = None) -> bytes:
    return subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *args], input=data,
                          capture_output=True, check=True).stdout


def _write_wav(path: Path, pcm: np.ndarray, sr: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.astype("<i2").tobytes())


# ---------------------------------------------------------------- bài trọn (~2,5 phút) cho nghiệm thu MV
# Lời tự viết (thể lục bát 6 + 8 tiếng mỗi câu), giai điệu ngũ cung La thứ. Có nhạc dạo dài, gian tấu, câu nhanh,
# câu vào trễ, điệp khúc lặp lại và chữ ngân cuối bài.
FULL_INTRO = 12.0
FULL_OUTRO = 7.0
FULL_TEXT = [
    ("Phiên khúc 1", "Quê nghèo khói bếp chiều buông mẹ ngồi vá áo đợi con đi về", "thường"),
    ("Phiên khúc 1", "Hàng cau trước ngõ nghiêng nghiêng bao mùa lúa chín mẹ thêm bạc đầu", "thường"),
    ("Phiên khúc 1", "Con đi xa xứ đã lâu phố đông đèn sáng mà sao lạnh lòng", "thường"),
    ("Phiên khúc 1", "Đêm đêm nghe tiếng ru buồn ầu ơ câu hát mẹ ru thuở nào", "thường"),
    ("Điệp khúc", "Mẹ ơi con nhớ quê nhà nhớ con sông nhỏ nhớ hàng tre xanh", "thường"),
    ("Điệp khúc", "Nhớ mâm cơm mẹ chờ con chén canh rau đắng nồi cơm khói chiều", "thường"),
    ("Điệp khúc", "Bao năm lưu lạc phương xa giấc mơ con vẫn thấy nhà mình thôi", "thường"),
    ("Điệp khúc", "Mai này con sẽ trở về bên hiên mẹ đợi con về mẹ ơi", "thường"),
    ("Phiên khúc 2", "Sân đình trăng sáng năm xưa bạn bè con trẻ giờ đi khắp nơi", "thường"),
    ("Phiên khúc 2", "Xe qua phố thị ngược xuôi con mang câu hát quê mình đi khắp nơi xa", "nhanh"),
    ("Phiên khúc 2", "Thư nhà mẹ viết đôi dòng con đọc mà thấy mắt mình rưng rưng", "vào trễ"),
    ("Phiên khúc 2", "Tết này con hứa với lòng mua vé về sớm thăm vườn mẹ xưa", "thường"),
    ("Điệp khúc cuối", "Mẹ ơi con nhớ quê nhà nhớ con sông nhỏ nhớ hàng tre xanh", "thường"),
    ("Điệp khúc cuối", "Nhớ mâm cơm mẹ chờ con chén canh rau đắng nồi cơm khói chiều", "thường"),
    ("Điệp khúc cuối", "Bao năm lưu lạc phương xa giấc mơ con vẫn thấy nhà mình thôi", "thường"),
    ("Điệp khúc cuối", "Mẹ ơi con đã về rồi bên mâm cơm nhỏ mẹ ơi con về", "ngân cuối"),
]
FULL_POOL = ["A4", "C5", "D5", "E5", "G5", "E5", "D5", "C5", "A4", "C5", "D5", "E5", "D5", "C5", "B4", "A4"]


def full_lines() -> tuple[list[dict], list[float]]:
    lines, gaps = [], []
    for i, (sec, text, kind) in enumerate(FULL_TEXT):
        w = text.split()
        n = len(w)
        if kind == "nhanh":
            durs, gap, breath = [0.11] * (n - 1) + [0.22], 0.04, {}
        else:
            durs = [0.34] * n
            durs[5] = 0.50
            durs[-1] = 3.0 if kind == "ngân cuối" else 0.62
            gap, breath = 0.06, {5: 0.15}
        notes = [FULL_POOL[(3 * i + k) % len(FULL_POOL)] for k in range(n)]
        notes[-1] = "A4" if i % 2 else "E5"
        lines.append({"text": text, "durs": durs, "gap": gap, "breath": breath, "notes": notes, "kind": kind,
                      "section": sec})
        if i + 1 < len(FULL_TEXT):
            nxt = FULL_TEXT[i + 1][0]
            gaps.append(14.0 if (sec, nxt) == ("Điệp khúc", "Phiên khúc 2") else 2.4 if nxt != sec else 0.9)
    return lines, gaps


def fmt_lrc(t: float) -> str:
    m = int(t // 60)
    return f"[{m:02d}:{t - 60 * m:05.2f}]"


def generate(out: Path, variant: str = "short") -> dict:
    """Tạo toàn bộ thư mục mẫu, trả về nội dung truth.json. variant="full": bài trọn ~2,5 phút (nghiệm thu MV)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    full = variant == "full"
    rng = np.random.default_rng(SEED + (1 if full else 0))
    if full:
        spec, gaps = full_lines()
        lines = timeline(spec, FULL_INTRO, gaps)
    else:
        lines = timeline()
    voice_end = lines[-1]["voice_end"]
    total = round(voice_end + (FULL_OUTRO if full else OUTRO_LEN), 1)
    n = int(round(total * SR))
    vocal = synth_vocal(lines, n, rng)
    left, right = synth_music(n, rng, [(ln["voice_start"], ln["voice_end"]) for ln in lines] if full else None)
    vocal *= 0.55 / (np.max(np.abs(vocal)) + 1e-9)
    mix_l, mix_r = left + vocal, right + vocal
    scale = 0.89 / max(np.max(np.abs(mix_l)), np.max(np.abs(mix_r)))
    mix_l, mix_r, vocal = mix_l * scale, mix_r * scale, vocal * scale

    stereo = np.stack([mix_l, mix_r], axis=1).astype("<f4")
    _ffmpeg(["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a", "libmp3lame", "-b:a", "128k",
             "-metadata", f"title={'Mẹ Ơi Con Về Rồi (bài thử trọn, tổng hợp)' if full else 'Bài thử hát nhép (tổng hợp)'}",
             "-metadata", "artist=BOKIN MV Studio",
             str(out / "mix.mp3")], stereo.tobytes())
    # giọng tách: hạ tần số về 22,05 kHz bằng FFmpeg rồi ghi WAV 16-bit
    pcm = np.frombuffer(_ffmpeg(["-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-ar", str(STEM_SR),
                                 "-f", "s16le", "-"], vocal.astype("<f4").tobytes()), dtype="<i2")
    n_stem = int(round(total * STEM_SR))
    pcm = np.concatenate([pcm, np.zeros(max(0, n_stem - len(pcm)), dtype="<i2")])[:n_stem]
    _write_wav(out / "vocal.wav", pcm, STEM_SR)
    if not full:
        d = int(round(STEM_DELAY_MS / 1000 * STEM_SR))
        _write_wav(out / "vocal_late120.wav", np.concatenate([np.zeros(d, dtype="<i2"), pcm[:-d]]), STEM_SR)
        _write_wav(out / "vocal_short.wav", pcm[: n_stem - int(round(STEM_SHORT_S * STEM_SR))], STEM_SR)

    # lyrics.lrc: mốc = thời điểm dự định; câu 3 ghi SỚM 0,6 s so với giọng thật
    lrc_times = []
    lrc = [f"[ti:{'Mẹ Ơi Con Về Rồi' if full else 'Bài thử hát nhép'}]", "[ar:BOKIN MV Studio (tổng hợp)]"]
    prev_sec = None
    for ln in lines:
        if ln.get("section") and ln["section"] != prev_sec:
            lrc.append(f"[{ln['section']}]")
            prev_sec = ln["section"]
        t = ln["voice_start"] - (LATE_SHIFT if ln["kind"] == "vào trễ" else 0.0)
        t = round(t, 2)
        lrc_times.append(t)
        lrc.append(f"{fmt_lrc(t)}{ln['text']}")
    (out / "lyrics.lrc").write_text("\n".join(lrc) + "\n", encoding="utf-8")

    fast_line = next(ln for ln in lines if ln["kind"] == "nhanh")
    late_line = next(ln for ln in lines if ln["kind"] == "vào trễ")
    last = lines[-1]["syllables"][-1]
    pauses = [{"start": a["voice_end"], "end": b["voice_start"]} for a, b in zip(lines, lines[1:])]
    big_pause = {"start": fast_line["voice_end"], "end": late_line["voice_start"]}
    truth = {
        "note": "Mốc giọng THẬT (giây). lrc_start là mốc ghi trong lyrics.lrc.",
        "duration": total,
        "mix_sample_rate": SR,
        "stem_sample_rate": STEM_SR,
        "intro_end": lines[0]["voice_start"],
        "outro_start": lines[-1]["voice_end"],
        "lines": [{
            "id": ln["id"], "text": ln["text"], "kind": ln["kind"], "lrc_start": lrc_times[i],
            **({"section": ln["section"]} if ln.get("section") else {}),
            "voice_start": ln["voice_start"], "voice_end": ln["voice_end"],
            "rate": round((len(ln["syllables"]) - 1) / (ln["syllables"][-1]["onset"] - ln["syllables"][0]["onset"]), 2),
            "syllables": ln["syllables"],
        } for i, ln in enumerate(lines)],
        "fast": {"start": fast_line["voice_start"], "end": fast_line["voice_end"],
                 "rate": round((len(fast_line["syllables"]) - 1)
                               / (fast_line["syllables"][-1]["onset"] - fast_line["syllables"][0]["onset"]), 2)},
        "pause": big_pause,
        "pauses": pauses,
        "sustain": {"start": last["onset"], "end": last["offset"], "text": last["text"]},
        "late_line": {"id": late_line["id"], "lrc_start": lrc_times[late_line["id"] - 1],
                      "voice_start": late_line["voice_start"], "delta": LATE_SHIFT},
        "files": {"mix": "mix.mp3", "vocal": "vocal.wav", "lrc": "lyrics.lrc"} if full else {
            "mix": "mix.mp3", "vocal": "vocal.wav",
            "vocal_late": {"file": "vocal_late120.wav", "offset_ms": STEM_DELAY_MS},
            "vocal_short": {"file": "vocal_short.wav", "duration_diff": -STEM_SHORT_S},
            "lrc": "lyrics.lrc",
        },
    }
    (out / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
    return truth


def main() -> int:
    ap = argparse.ArgumentParser(description="Tạo bài hát thử cho chế độ hát nhép theo bản thu gốc.")
    ap.add_argument("--out", default=None)
    ap.add_argument("--variant", choices=["short", "full"], default="short",
                    help="short: bài thử 31 s (samples/lipsync_test); full: bài trọn ~2,5 phút (samples/bolero_tron)")
    args = ap.parse_args()
    args.out = args.out or str(ROOT / "samples" / ("bolero_tron" if args.variant == "full" else "lipsync_test"))
    truth = generate(Path(args.out), args.variant)
    size = sum(p.stat().st_size for p in Path(args.out).iterdir() if p.is_file())
    print(f"Xong: {args.out} ({truth['duration']:.1f}s, {len(truth['lines'])} câu, {size / 1e6:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

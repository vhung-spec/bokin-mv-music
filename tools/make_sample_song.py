"""Tạo bài nhạc mẫu có quyền sử dụng sạch cho BOKIN MV Studio.

Nhạc nền được tổng hợp hoàn toàn bằng code (numpy) theo tiết tấu bolero chậm,
lời bài hát do BOKIN MV Studio tự viết. Giọng hát hướng dẫn (guide vocal) là
giọng đọc ElevenLabs (nếu có khóa), nếu không có thì dùng giọng "ngân" tổng hợp.

Cách dùng:
    python tools/make_sample_song.py --variant short   # ~57 giây, 6 đoạn nhạc
    python tools/make_sample_song.py --variant long    # ~4 phút, kiểm tra đồng bộ
    python tools/make_sample_song.py --no-tts           # không gọi API giọng đọc

Kết quả nằm trong samples/: <ten>.mp3, <ten>.lrc (lời có mốc thời gian chuẩn),
<ten>.txt (lời không có mốc, để thử chức năng gợi ý mốc).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import numpy as np

SR = 44100
BPM = 72.0
BEAT = 60.0 / BPM
BAR = 4 * BEAT
ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "tools" / ".cache"

NOTE = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def hz(name: str) -> float:
    """'A3' -> tần số."""
    pitch, octave = name[:-1], int(name[-1])
    midi = NOTE[pitch] + (octave + 1) * 12
    return 440.0 * 2 ** ((midi - 69) / 12)


CHORDS = {
    "Am": ["A2", "C4", "E4", "A4"],
    "Dm": ["D3", "D4", "F4", "A4"],
    "E7": ["E2", "D4", "G#4", "B4"],
    "C": ["C3", "C4", "E4", "G4"],
    "G": ["G2", "B3", "D4", "G4"],
    "F": ["F2", "C4", "F4", "A4"],
    "Em": ["E2", "B3", "E4", "G4"],
}
FIFTH = {"Am": "E3", "Dm": "A2", "E7": "B2", "C": "G2", "G": "D3", "F": "C3", "Em": "B2"}


# ---------------------------------------------------------------- âm sắc

def pluck(freq: float, dur: float, decay: float = 0.996, bright: float = 0.5, seed: int = 0) -> np.ndarray:
    """Karplus-Strong: tiếng gảy dây (guitar/đàn tranh)."""
    n = int(dur * SR)
    period = max(2, int(SR / freq))
    rng = np.random.default_rng(seed)
    buf = rng.uniform(-1, 1, period)
    # làm mềm tiếng gảy
    for _ in range(int((1 - bright) * 4)):
        buf = 0.5 * (buf + np.roll(buf, 1))
    out = np.empty(n)
    pos = 0
    while pos < n:
        take = min(period, n - pos)
        out[pos:pos + take] = buf[:take]
        buf = decay * 0.5 * (buf + np.roll(buf, -1))
        pos += take
    env = np.minimum(1, np.arange(n) / (0.002 * SR))
    return out * env


def sine_note(freq: float, dur: float, attack=0.01, release=0.3, harmonics=(1.0, 0.3, 0.1), vibrato=0.0) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    phase_mod = vibrato * np.sin(2 * np.pi * 5.2 * t) * np.minimum(1, t / 0.4)
    sig = sum(a * np.sin(2 * np.pi * freq * (k + 1) * t + phase_mod * (k + 1)) for k, a in enumerate(harmonics))
    env = np.minimum(1, t / attack) * np.minimum(1, np.maximum(0, (dur - t) / release))
    return sig * env


def noise_hit(dur=0.05, seed=0, hp=True) -> np.ndarray:
    n = int(dur * SR)
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 1, n)
    if hp:
        x = np.diff(np.concatenate([[0], x]))
    env = np.exp(-np.arange(n) / (0.012 * SR))
    return x * env


def conga(freq=190, dur=0.25) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = freq * (1 + 0.35 * np.exp(-t / 0.02))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.07)


def kick(dur=0.3) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 55 * (1 + 2.0 * np.exp(-t / 0.03))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12)


def add(track: np.ndarray, sig: np.ndarray, at: float, gain: float = 1.0) -> None:
    i = int(round(at * SR))
    if i >= len(track):
        return
    j = min(len(track), i + len(sig))
    track[i:j] += gain * sig[: j - i]


def reverb(x: np.ndarray, mix=0.18) -> np.ndarray:
    out = x.copy()
    for d, g in [(0.029, 0.5), (0.037, 0.45), (0.041, 0.4), (0.053, 0.35), (0.067, 0.3), (0.089, 0.25)]:
        k = int(d * SR)
        y = np.zeros_like(x)
        y[k:] = x[:-k] * g
        for _ in range(3):
            y2 = np.zeros_like(y)
            y2[k:] = y[:-k] * g
            y += y2
        out += mix * y / 3
    return out


# ---------------------------------------------------------------- cấu trúc bài

def structure(variant: str):
    """Trả về danh sách (nhãn đoạn, [hợp âm theo ô nhịp], [lời theo ô nhịp hoặc None])."""
    v1 = ["Chiều quê mẹ đứng bên hiên vắng", "Đặt hai chiếc bát rồi lặng im",
          "Chiếc ghế tre xưa còn chờ đợi", "Bao mùa lúa chín con chưa về"]
    c1 = ["Mẹ ơi con về đây rồi", "Con đường làng cũ vẫn xanh màu tre",
          "Mẹ ơi con về đây rồi", "Bát cơm chiều nay ấm hai người"]
    c2 = ["Mẹ ơi con về đây rồi", "Khói lam chiều quyện mái tranh nghèo",
          "Mẹ ơi con về đây rồi", "Bên mâm cơm nhỏ có hai người"]
    v2 = ["Phố đông con bước bao năm tháng", "Đêm đêm nhớ tiếng mẹ ru hời",
          "Chuyến xe cuối năm qua cầu gỗ", "Bến sông quê cũ vẫn đợi chờ"]
    if variant == "short":
        return [
            ("Intro", ["Am", "E7"], [None, None]),
            ("Phiên khúc", ["Am", "Dm", "E7", "Am"], v1),
            ("Điệp khúc", ["F", "G", "E7", "Am"], c1),
            ("Nhạc dạo", ["E7"], [None]),
            ("Điệp khúc 2", ["F", "G", "E7", "Am"], c2),
            ("Outro", ["Dm", "Am"], [None, None]),
        ]
    # bản dài ~4 phút (72 ô nhịp)
    return [
        ("Intro", ["Am", "E7", "Am", "E7"], [None] * 4),
        ("Phiên khúc 1", ["Am", "Dm", "E7", "Am"] * 2, v1 + v2),
        ("Điệp khúc 1", ["F", "G", "E7", "Am"] * 2, c1 + c2),
        ("Nhạc dạo", ["Dm", "Am", "E7", "Am"], [None] * 4),
        ("Phiên khúc 2", ["Am", "Dm", "E7", "Am"] * 2, v2 + v1),
        ("Điệp khúc 2", ["F", "G", "E7", "Am"] * 2, c1 + c2),
        ("Cầu nối", ["Dm", "G", "C", "E7"] * 2, [None] * 8),
        ("Phiên khúc 3", ["Am", "Dm", "E7", "Am"] * 2, v1 + v2),
        ("Điệp khúc 3", ["F", "G", "E7", "Am"] * 2, c2 + c1),
        ("Điệp khúc cuối", ["F", "G", "E7", "Am"] * 2, c1 + c2),
        ("Outro", ["Dm", "Am", "E7", "Am"] * 2, [None] * 8),
    ]


LEAD = ["E5", "D5", "C5", "A4", "C5", "D5", "E5", "G5", "E5", "D5", "C5", "B4", "A4", "C5", "B4", "A4"]
HUM = ["A4", "C5", "B4", "A4", "G4", "A4", "C5", "D5", "E5", "D5", "C5", "A4"]


def tts_line(text: str, use_tts: bool) -> np.ndarray | None:
    """Giọng đọc hướng dẫn ElevenLabs (tiếng Việt, eleven_flash_v2_5). Có cache."""
    if not use_tts:
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(text.encode()).hexdigest()[:16]
    mp3 = CACHE / f"tts_{key}.mp3"
    if not mp3.exists():
        voice = os.environ.get("SAMPLE_TTS_VOICE", "JBFqnCBsd6RMkjVDRZzb")
        req = urllib.request.Request(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
            data=json.dumps({"text": text, "model_id": "eleven_flash_v2_5", "language_code": "vi",
                             "voice_settings": {"stability": 0.6, "similarity_boost": 0.7, "speed": 0.85}}).encode(),
            headers={"Content-Type": "application/json", "xi-api-key": os.environ.get("ELEVENLABS_API_KEY", "proxy")},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                mp3.write_bytes(r.read())
        except Exception as e:  # noqa: BLE001
            print(f"  ! Không gọi được giọng đọc ({e}); dùng giọng ngân tổng hợp.")
            return None
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64)


def render(variant: str, use_tts: bool):
    sections = structure(variant)
    total_bars = sum(len(c) for _, c, _ in sections)
    dur = total_bars * BAR + 1.2
    n = int(dur * SR)
    bass = np.zeros(n); gtr = np.zeros(n); perc = np.zeros(n); lead = np.zeros(n); pad = np.zeros(n); voc = np.zeros(n)
    lrc, sect_marks = [], []
    bar_idx = 0
    lead_i = hum_i = 0
    for label, chords, lyrics in sections:
        sect_marks.append({"label": label, "start": round(bar_idx * BAR, 3), "end": round((bar_idx + len(chords)) * BAR, 3)})
        has_words = any(lyrics)
        for chord, line in zip(chords, lyrics):
            t0 = bar_idx * BAR
            notes = CHORDS[chord]
            # bass bolero: phách 1 (gốc), phách 3 (quãng 5), móc 4&
            add(bass, sine_note(hz(notes[0]), BEAT * 1.6, harmonics=(1, 0.5, 0.2)), t0, 0.55)
            add(bass, sine_note(hz(FIFTH[chord]), BEAT * 1.4, harmonics=(1, 0.5, 0.2)), t0 + 2 * BEAT, 0.5)
            add(bass, sine_note(hz(notes[0]), BEAT * 0.45, harmonics=(1, 0.5, 0.2)), t0 + 3.5 * BEAT, 0.35)
            # guitar rải hợp âm
            for k, (b, ni) in enumerate([(1.0, 1), (1.5, 2), (2.5, 3), (3.0, 1), (3.5, 2)]):
                add(gtr, pluck(hz(notes[ni]), 1.2, decay=0.994, bright=0.6, seed=bar_idx * 7 + k), t0 + b * BEAT, 0.22)
            # pad nền
            for nn in notes[1:]:
                add(pad, sine_note(hz(nn), BAR, attack=0.4, release=0.6, harmonics=(1, 0.15)), t0, 0.045)
            # bộ gõ kiểu bolero: 1, 2, 2+1/3, 2+2/3, 3, 4, 4+1/3, 4+2/3
            for b in [0, 1, 4 / 3, 5 / 3, 2, 3, 10 / 3, 11 / 3]:
                add(perc, noise_hit(0.05, seed=int(b * 100) + bar_idx), t0 + b * BEAT, 0.10 if b % 1 else 0.16)
            for b, f in [(0, 160), (1.5, 200), (2, 160), (3.5, 220)]:
                add(perc, conga(f), t0 + b * BEAT, 0.35)
            add(perc, kick(), t0, 0.6)
            add(perc, kick(), t0 + 2 * BEAT, 0.35)
            if line:
                t_line = t0 + 0.25 * BEAT
                lrc.append((t_line, line, label))
                v = tts_line(line, use_tts)
                if v is not None:
                    add(voc, v / (np.max(np.abs(v)) + 1e-9), t_line, 0.55)
                else:
                    for k in range(4):
                        add(voc, sine_note(hz(HUM[hum_i % len(HUM)]), BEAT * 0.9, attack=0.05, release=0.2,
                                           harmonics=(1, 0.5, 0.25, 0.12), vibrato=0.15), t_line + k * BEAT * 0.8, 0.25)
                        hum_i += 1
            elif not has_words:
                # giai điệu dạo (đàn tranh) ở intro / nhạc dạo / outro
                for k in range(4):
                    add(lead, pluck(hz(LEAD[lead_i % len(LEAD)]), 1.4, decay=0.997, bright=0.8, seed=lead_i), t0 + k * BEAT, 0.33)
                    lead_i += 1
            bar_idx += 1
    mix = 0.9 * bass + gtr + 0.8 * perc + lead + pad + 0.9 * voc
    mix = reverb(mix, 0.2)
    # fade out cuối bài
    fade = int(2.5 * SR)
    mix[-fade:] *= np.linspace(1, 0, fade) ** 1.5
    mix = mix / (np.max(np.abs(mix)) + 1e-9) * 0.89
    stereo = np.stack([mix, np.roll(mix, int(0.0007 * SR))], axis=1)
    return stereo, lrc, sect_marks, dur


def fmt_lrc(t: float) -> str:
    m = int(t // 60)
    return f"[{m:02d}:{t - 60 * m:05.2f}]"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["short", "long"], default="short")
    ap.add_argument("--no-tts", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "samples"))
    args = ap.parse_args()
    name = {"short": "me_oi_con_ve_57s", "long": "que_nha_4phut"}[args.variant]
    title = {"short": "Mẹ Ơi Con Về (bản mẫu)", "long": "Quê Nhà (bản dài 4 phút)"}[args.variant]
    print(f"Tạo {title} ...")
    stereo, lrc, sections, dur = render(args.variant, not args.no_tts)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        raw = Path(td) / "mix.f32"
        stereo.astype(np.float32).tofile(raw)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(raw),
                        "-c:a", "libmp3lame", "-b:a", "192k", "-metadata", f"title={title}",
                        "-metadata", "artist=BOKIN MV Studio (nhạc mẫu tổng hợp)", str(out / f"{name}.mp3")], check=True)
    lrc_out, txt_out, prev = [f"[ti:{title}]", "[ar:BOKIN MV Studio]"], [], None
    for t, line, label in lrc:
        if label != prev:
            lrc_out.append(f"[{label}]")
            txt_out += ([""] if txt_out else []) + [f"[{label}]"]
            prev = label
        lrc_out.append(f"{fmt_lrc(t)}{line}")
        txt_out.append(line)
    (out / f"{name}.lrc").write_text("\n".join(lrc_out) + "\n", encoding="utf-8")
    (out / f"{name}.txt").write_text("\n".join(txt_out) + "\n", encoding="utf-8")
    (out / f"{name}.sections.json").write_text(json.dumps({"title": title, "bpm": BPM, "duration": round(dur, 3),
                                                          "sections": sections}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Xong: {out / (name + '.mp3')} ({dur:.2f}s, {len(lrc)} câu hát)")


if __name__ == "__main__":
    sys.exit(main())

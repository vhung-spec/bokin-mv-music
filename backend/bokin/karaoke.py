"""Karaoke theo từng chữ: mốc từng chữ, phụ đề ASS (hiệu ứng tô màu \\kf) và SRT.

- Mốc chữ tự động: chia thời gian câu theo âm tiết (mỗi chữ tiếng Việt là một âm tiết),
  chữ cuối câu ngân dài hơn. Đây là bản nháp; người dựng chạm nhịp từng chữ để chỉnh,
  hoặc dùng căn lời tự động của ElevenLabs (tính phí) khi có quyền.
- ASS dùng PlayRes đúng kích thước video xuất, nên chữ không méo khi xuất 16:9 hay 9:16.
"""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

import httpx

DEFAULT_STYLE = {"enabled": False, "font": "Arial", "size": 64, "sung": "#FFD23F", "unsung": "#FFFFFF",
                 "outline": "#000000", "outline_width": 3, "position": "bottom", "margin": 70, "lead": 0.0}


def split_words(text: str) -> list[str]:
    return [w for w in re.split(r"\s+", text.strip()) if w]


def auto_words(line: dict) -> list[dict]:
    """Mốc chữ nháp cho một câu đã có start/end."""
    words = split_words(line["text"])
    if not words or line.get("start") is None:
        return []
    start = float(line["start"])
    end = float(line.get("end") or start + 0.45 * len(words) + 0.8)
    weights = [1.0] * len(words)
    weights[-1] = 1.6  # chữ cuối câu thường ngân dài
    total = sum(weights)
    span = max(0.2, end - start)
    out, t = [], start
    for w, k in zip(words, weights):
        out.append({"w": w, "t": round(t, 3)})
        t += span * k / total
    return out


def ensure_words(lines: list[dict]) -> list[dict]:
    """Bổ sung/làm mới mốc chữ cho các câu chưa chỉnh tay (words_manual=False)."""
    for l in lines:
        if l.get("start") is None:
            continue
        if not l.get("words_manual") or len(l.get("words") or []) != len(split_words(l["text"])):
            l["words"] = auto_words(l)
            l["words_manual"] = False
    return lines


def _ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _ass_color(hex_rgb: str, alpha: int = 0) -> str:
    h = hex_rgb.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", " ")


def build_ass(lines: list[dict], width: int, height: int, style: dict | None = None, duration: float | None = None) -> str:
    st = {**DEFAULT_STYLE, **(style or {})}
    size = int(st["size"] * (min(width, height) / 1080))
    align = {"bottom": 2, "top": 8, "middle": 5}.get(st["position"], 2)
    margin = int(st["margin"] * (height / 1080))
    head = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {width}\nPlayResY: {height}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding\n"
        f"Style: Karaoke,{st['font']},{size},{_ass_color(st['sung'])},{_ass_color(st['unsung'])},"
        f"{_ass_color(st['outline'])},&H80000000,1,0,0,0,100,100,0,0,1,{st['outline_width']},1,{align},60,60,{margin},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    timed = sorted([l for l in lines if l.get("start") is not None], key=lambda l: l["start"])
    events = []
    for i, l in enumerate(timed):
        words = l.get("words") or auto_words(l)
        if not words:
            continue
        lead = float(st.get("lead") or 0)
        start = max(0.0, words[0]["t"] - lead)
        end_sing = float(l.get("end") or words[-1]["t"] + 1.0)
        nxt = timed[i + 1]["start"] - 0.05 if i + 1 < len(timed) else end_sing + 1.5
        end = min(max(end_sing + 0.4, start + 0.5), nxt) if i + 1 < len(timed) else end_sing + 1.0
        if duration:
            end = min(end, duration)
        parts = []
        if words[0]["t"] - start > 0.01:
            parts.append(f"{{\\k{int(round((words[0]['t'] - start) * 100))}}}")
        for j, w in enumerate(words):
            w_end = words[j + 1]["t"] if j + 1 < len(words) else end_sing
            cs = max(1, int(round((w_end - w["t"]) * 100)))
            parts.append(f"{{\\kf{cs}}}{_esc(w['w'])}" + (" " if j + 1 < len(words) else ""))
        events.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Karaoke,,0,0,0,,{''.join(parts)}")
    return head + "\n".join(events) + "\n"


def build_srt(lines: list[dict]) -> str:
    def tc(t: float) -> str:
        ms = int(round(max(0.0, t) * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    timed = sorted([l for l in lines if l.get("start") is not None], key=lambda l: l["start"])
    out = []
    for i, l in enumerate(timed, 1):
        end = l.get("end") or l["start"] + 3
        if i < len(timed):
            end = min(end + 0.3, timed[i]["start"] - 0.02)
        out.append(f"{i}\n{tc(l['start'])} --> {tc(end)}\n{l['text']}\n")
    return "\n".join(out)


# ---------------------------------------------------------------- căn lời tự động (ElevenLabs, tính phí)

def _norm(w: str) -> str:
    w = unicodedata.normalize("NFC", w.lower())
    return re.sub(r"[^\w]", "", w)


def align_elevenlabs(audio_path: Path, lines: list[dict], base_url: str, api_key: str | None) -> list[dict]:
    """Gọi /v1/forced-alignment, ánh xạ từng chữ về câu. Trả về lines có words + start/end chính xác."""
    text = "\n".join(l["text"] for l in lines)
    with open(audio_path, "rb") as f:
        r = httpx.post(base_url.rstrip("/") + "/v1/forced-alignment", headers={"xi-api-key": api_key or "proxy-injected"},
                       files={"file": (audio_path.name, f, "audio/mpeg")}, data={"text": text}, timeout=600)
    if r.status_code >= 400:
        raise RuntimeError(f"ElevenLabs căn lời lỗi {r.status_code}: {r.text[:300]}")
    words = [w for w in r.json().get("words", []) if _norm(w.get("text", ""))]
    k = 0
    for l in lines:
        ws = split_words(l["text"])
        got = []
        for w in ws:
            # bỏ qua chữ thừa trong kết quả cho tới khi khớp (chịu được sai lệch nhỏ)
            j = k
            while j < len(words) and _norm(words[j]["text"]) != _norm(w) and j - k < 3:
                j += 1
            if j < len(words) and _norm(words[j]["text"]) == _norm(w):
                k = j
            if k < len(words):
                got.append({"w": w, "t": round(float(words[k]["start"]), 3), "end": round(float(words[k]["end"]), 3)})
                k += 1
        if got:
            l["words"] = [{"w": g["w"], "t": g["t"]} for g in got]
            l["start"] = got[0]["t"]
            l["end"] = got[-1]["end"]
            l["draft"] = False
            l["words_manual"] = True
    return lines


def el_key() -> str | None:
    return os.environ.get("ELEVENLABS_API_KEY")

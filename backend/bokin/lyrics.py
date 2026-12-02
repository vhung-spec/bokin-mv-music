"""Lời bài hát: đọc TXT/LRC, giữ nguyên chữ và dấu tiếng Việt, gợi ý mốc nháp.

Mỗi câu: {id, text, start, end, draft, section}
- LRC có mốc  -> draft = False
- TXT / chưa có mốc -> mốc gợi ý, draft = True (người dựng chỉnh bằng tai)
Dòng nhãn đoạn như "[Điệp khúc]", "ĐK:", "Phiên khúc 2:" được nhận làm nhãn section,
không tính là câu hát.
"""
from __future__ import annotations

import re
import secrets
import unicodedata

TIME_TAG = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
META_TAG = re.compile(r"^\[(ti|ar|al|by|offset|length|re|ve|au|la|id):(.*)\]\s*$", re.I)
SECTION_PATTERNS = [
    re.compile(r"^\s*\[([^\]\d:][^\]]{0,40})\]\s*$"),                      # [Điệp khúc]
    re.compile(r"^\s*(ĐK|DK|Đk|Điệp khúc|Diep khuc|Phiên khúc|Phien khuc|Intro|Outro|Bridge|Cầu nối|Nhạc dạo|Verse|Chorus|Pre-chorus)\s*\d*\s*:?\s*$", re.I),
    re.compile(r"^\s*(ĐK|Đk|DK)\s*:\s*(.+)$"),                               # ĐK: <câu đầu>
]


def _lid() -> str:
    return "ly_" + secrets.token_hex(4)


def _parse_time(m: re.Match) -> float:
    mins = int(m.group(1))
    secs = float(m.group(2).replace(":", "."))
    return round(mins * 60 + secs, 3)


def _section_label(line: str) -> tuple[str | None, str | None]:
    """Trả về (nhãn, phần lời còn lại nếu có)."""
    for i, pat in enumerate(SECTION_PATTERNS):
        m = pat.match(line)
        if m:
            if i == 2:
                return "Điệp khúc", m.group(2).strip()
            label = m.group(1).strip()
            if label.upper() in ("ĐK", "DK"):
                label = "Điệp khúc"
            return label, None
    return None, None


def parse(raw: str) -> dict:
    """Tự nhận dạng LRC hay TXT."""
    raw = raw.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    has_time = bool(TIME_TAG.search(raw))
    lines: list[dict] = []
    section = None
    offset = 0.0
    for rawline in raw.split("\n"):
        line = rawline.rstrip()
        if not line.strip():
            continue
        meta = META_TAG.match(line)
        if meta:
            if meta.group(1).lower() == "offset":
                try:
                    offset = float(meta.group(2)) / 1000.0
                except ValueError:
                    pass
            continue
        times = [_parse_time(m) for m in TIME_TAG.finditer(line)]
        text = TIME_TAG.sub("", line).strip()
        label, rest = _section_label(text)
        if label and not times:
            section = label
            if rest:
                text = rest
            else:
                continue
        elif label and times and rest is None:
            section = label
            continue
        if not text:
            continue
        if times:
            for t in times:
                lines.append({"id": _lid(), "text": text, "start": max(0.0, round(t - offset, 3)), "end": None,
                              "draft": False, "section": section})
        else:
            lines.append({"id": _lid(), "text": text, "start": None, "end": None, "draft": True, "section": section})
    if has_time:
        timed = sorted([l for l in lines if l["start"] is not None], key=lambda l: l["start"])
        untimed = [l for l in lines if l["start"] is None]
        lines = timed + untimed
    fill_ends(lines)
    return {"format": "lrc" if has_time else "txt", "lines": lines}


def syllables(text: str) -> int:
    """Tiếng Việt: mỗi tiếng là một âm tiết cách nhau bởi khoảng trắng."""
    return max(1, len([w for w in re.split(r"\s+", text.strip()) if w]))


def fill_ends(lines: list[dict], duration: float | None = None) -> None:
    timed = [l for l in lines if l.get("start") is not None]
    timed.sort(key=lambda l: l["start"])
    for a, b in zip(timed, timed[1:]):
        est = a["start"] + 0.45 * syllables(a["text"]) + 0.8
        a["end"] = round(min(b["start"], est), 3)
    if timed:
        last = timed[-1]
        est = last["start"] + 0.45 * syllables(last["text"]) + 0.8
        last["end"] = round(min(duration, est) if duration else est, 3)


def draft_timing(lines: list[dict], duration: float, analysis: dict | None = None,
                 vocal_start: float | None = None, vocal_end: float | None = None) -> list[dict]:
    """Gợi ý mốc cho lời chưa có thời gian. Mốc là bản nháp, cần chỉnh bằng tai.

    Chia các câu theo số âm tiết trong khoảng [vocal_start, vocal_end], chừa
    quãng nghỉ giữa các đoạn (section) và căn mốc về phách gần nhất nếu có.
    """
    if not lines:
        return lines
    if vocal_start is None:
        vocal_start = min(duration * 0.12, 12.0)
        if analysis and analysis.get("novelty"):
            early = [n["t"] for n in analysis["novelty"] if 3.0 <= n["t"] <= duration * 0.3]
            if early:
                vocal_start = early[0]
    if vocal_end is None:
        vocal_end = max(vocal_start + 5, duration * 0.9)
    weights = []
    prev_section = lines[0].get("section")
    for i, l in enumerate(lines):
        gap = 0.0
        if i > 0 and l.get("section") != prev_section:
            gap = 4.0  # quãng nhạc dạo giữa hai đoạn (âm tiết quy đổi)
        prev_section = l.get("section")
        weights.append((gap, syllables(l["text"]) + 2))
    total = sum(g + w for g, w in weights)
    span = vocal_end - vocal_start
    t = vocal_start
    beats = (analysis or {}).get("beats") or []
    for l, (g, w) in zip(lines, weights):
        t += span * g / total
        start = t
        if beats:
            near = min(beats, key=lambda b: abs(b - start))
            if abs(near - start) < 0.6:
                start = near
        l["start"] = round(start, 3)
        l["draft"] = True
        t += span * w / total
        l["end"] = round(t, 3)
    return lines


def to_lrc(lines: list[dict], title: str = "") -> str:
    out = [f"[ti:{title}]"] if title else []
    section = None
    for l in sorted([l for l in lines if l.get("start") is not None], key=lambda l: l["start"]):
        if l.get("section") and l["section"] != section:
            section = l["section"]
            out.append(f"[{section}]")
        m = int(l["start"] // 60)
        out.append(f"[{m:02d}:{l['start'] - 60 * m:05.2f}]{l['text']}")
    return "\n".join(out) + "\n"


def lines_in(lines: list[dict], start: float, end: float) -> list[dict]:
    """Các câu hát giao với khoảng [start, end) (dùng để hiển thị lời của cảnh)."""
    out = []
    for l in lines:
        s = l.get("start")
        if s is None:
            continue
        e = l.get("end") or s + 2.0
        if s < end - 0.05 and e > start + 0.05:
            out.append(l)
    return out


def norm(text: str) -> str:
    return unicodedata.normalize("NFC", text)

"""Gợi ý điểm cắt cảnh theo lời + nhịp + cảm xúc của bài.

Ý tưởng: lấy các điểm ứng viên (đầu câu hát, đổi đoạn, quãng nhạc dạo, điểm đổi
năng lượng), căn về phách gần nhất, rồi dùng quy hoạch động chia bài thành K cảnh
có độ dài gần mục tiêu, ưu tiên cắt ở chỗ đổi đoạn. Một cảnh có thể kéo qua
nhiều câu hát. Người dựng sửa lại điểm cắt trên timeline.
"""
from __future__ import annotations

import math


def auto_scene_count(duration: float) -> int:
    return int(min(60, max(3, round(duration / 7.5))))


def _snap(t: float, beats: list[float], window: float = 0.45) -> float:
    if not beats:
        return t
    near = min(beats, key=lambda b: abs(b - t))
    return near if abs(near - t) <= window else t


def suggest_boundaries(duration: float, lines: list[dict], analysis: dict | None, count: int | None = None,
                       min_len: float = 2.0) -> list[dict]:
    """Trả về danh sách đoạn [{start, end, label, line_ids}] phủ kín [0, duration]."""
    analysis = analysis or {}
    beats = analysis.get("beats") or []
    K = count or auto_scene_count(duration)
    timed = sorted([l for l in lines if l.get("start") is not None], key=lambda l: l["start"])

    cand: dict[float, float] = {}  # điểm -> điểm thưởng khi cắt tại đó

    def add(t: float, bonus: float):
        if t <= min_len * 0.75 or t >= duration - min_len * 0.75:
            return
        t = round(_snap(t, beats), 3)
        cand[t] = max(cand.get(t, 0.0), bonus)

    prev_section = None
    for i, l in enumerate(timed):
        bonus = 0.15
        if i == 0:
            bonus = 0.9  # bắt đầu hát: hết intro
        elif l.get("section") != prev_section:
            bonus = 1.0
        prev_section = l.get("section")
        add(l["start"] - 0.12, bonus)
        if i + 1 < len(timed):
            gap = timed[i + 1]["start"] - (l.get("end") or l["start"] + 2)
            if gap >= 2.5:
                add((l.get("end") or l["start"] + 2) + 0.2, 0.8)  # bắt đầu nhạc dạo
    if timed:
        add(timed[-1].get("end") or timed[-1]["start"] + 2.5, 0.6)  # vào outro
    def inside_line(t: float) -> bool:
        return any(l["start"] + 0.3 < t < (l.get("end") or l["start"] + 2) - 0.3 for l in timed)

    for n in analysis.get("novelty") or []:
        if not inside_line(n["t"]):  # không cắt giữa câu hát
            add(n["t"], 0.5 * n.get("strength", 0.5))
    if not timed:
        for t in analysis.get("downbeats") or []:
            add(t, 0.05)
        if not cand:
            step = duration / K
            for i in range(1, K):
                cand[round(i * step, 3)] = 0.0

    # gộp điểm quá gần nhau (giữ điểm thưởng cao)
    pts = sorted(cand)
    merged: list[float] = []
    for t in pts:
        if merged and t - merged[-1] < min_len:
            if cand[t] > cand[merged[-1]]:
                merged[-1] = t
            continue
        merged.append(t)
    points = [0.0] + merged + [round(duration, 3)]
    m = len(points) - 1
    K = max(1, min(K, m))
    target = duration / K

    def seg_cost(i: int, j: int) -> float:
        L = points[j] - points[i]
        c = ((L - target) / target) ** 2
        if L < min_len:
            c += 10
        if L > 2.2 * target:
            c += 2 * (L / target - 2.2)
        return c

    INF = math.inf
    dp = [[INF] * (m + 1) for _ in range(K + 1)]
    back = [[-1] * (m + 1) for _ in range(K + 1)]
    dp[0][0] = 0.0
    for k in range(1, K + 1):
        for j in range(1, m + 1):
            bonus = cand.get(points[j], 0.0) * 0.6 if j < m else 0.0
            best, arg = INF, -1
            for i in range(k - 1, j):
                if dp[k - 1][i] == INF:
                    continue
                v = dp[k - 1][i] + seg_cost(i, j) - bonus
                if v < best:
                    best, arg = v, i
            dp[k][j], back[k][j] = best, arg
    cuts = []
    j, k = m, K
    while k > 0:
        i = back[k][j]
        cuts.append((points[i], points[j]))
        j, k = i, k - 1
    cuts.reverse()
    return label_segments([{"start": round(s, 3), "end": round(e, 3)} for s, e in cuts], timed)


def label_segments(segs: list[dict], lines: list[dict]) -> list[dict]:
    """Đặt nhãn đoạn (Intro / tên đoạn của câu bắt đầu trong cảnh / Nhạc dạo / Outro) và câu hát cho từng cảnh.
    Gọi lại sau khi dời điểm cắt (vd. vào khoảng nghỉ của giọng) để nhãn khớp với câu thật sự nằm trong cảnh."""
    timed = sorted([l for l in lines if l.get("start") is not None], key=lambda l: l["start"])
    first_line = timed[0]["start"] if timed else None
    last_line_end = (timed[-1].get("end") or timed[-1]["start"] + 2) if timed else None
    for sg in segs:
        s, e = sg["start"], sg["end"]
        inside = [l for l in timed if l["start"] < e - 0.05 and (l.get("end") or l["start"] + 2) > s + 0.05]
        starting = [l for l in timed if s - 0.05 <= l["start"] < e - 0.05]
        if starting:
            label = starting[0].get("section") or "Lời hát"
        elif first_line is not None and e <= first_line + 0.3:
            label = "Intro"
        elif last_line_end is not None and s >= last_line_end - 0.3:
            label = "Outro"
        elif inside:  # cảnh nằm giữa một câu đang hát (câu bắt đầu ở cảnh trước)
            label = inside[0].get("section") or "Lời hát"
        elif timed:
            label = "Nhạc dạo"
        else:
            label = "Đoạn nhạc"
        sg["label"] = label
        sg["line_ids"] = [l["id"] for l in inside]
    return segs


def retime_existing(n_scenes: int, duration: float, lines: list[dict], analysis: dict | None) -> list[dict]:
    """Gắn thời gian cho các cảnh đã phác thảo trước khi có nhạc (giữ thứ tự cảnh)."""
    return suggest_boundaries(duration, lines, analysis, count=n_scenes)

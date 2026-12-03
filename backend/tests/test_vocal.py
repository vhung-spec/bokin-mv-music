"""Kiểm tra phân tích giọng hát cho chế độ hát nhép theo bản thu gốc (bokin.vocal).

Dùng bài thử tổng hợp samples/lipsync_test (tools/make_lipsync_test_song.py) có đáp án truth.json.
Nếu thư mục mẫu chưa có thì tạo lại vào thư mục tạm.
"""
import json
import time
import wave
from pathlib import Path

import pytest

from bokin import lyrics, vocal

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "samples" / "lipsync_test"
FILES = ["mix.mp3", "vocal.wav", "vocal_late120.wav", "vocal_short.wav", "lyrics.lrc", "truth.json"]


@pytest.fixture(scope="session")
def song(tmp_path_factory):
    d = SAMPLE
    if not all((d / f).exists() for f in FILES):
        import make_lipsync_test_song
        d = tmp_path_factory.mktemp("lipsync_test")
        make_lipsync_test_song.generate(d)
    truth = json.loads((d / "truth.json").read_text(encoding="utf-8"))
    return d, truth


@pytest.fixture(scope="session")
def stem_act(song):
    d, _ = song
    t = time.perf_counter()
    act = vocal.vocal_activity(d / "vocal.wav", source="stem")
    act["_elapsed"] = time.perf_counter() - t
    return act


@pytest.fixture(scope="session")
def mix_act(song):
    d, _ = song
    t = time.perf_counter()
    act = vocal.vocal_activity(d / "mix.mp3", source="mix")
    act["_elapsed"] = time.perf_counter() - t
    return act


@pytest.fixture(scope="session")
def lrc_lines(song):
    d, _ = song
    return lyrics.parse((d / "lyrics.lrc").read_text(encoding="utf-8"))["lines"]


def nearest(values, t):
    return min(values, key=lambda v: abs(v - t))


def overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


# ---------------------------------------------------------------- đọc audio

def test_load_mono(song):
    d, truth = song
    y = vocal.load_mono(d / "vocal.wav")
    assert y.dtype.name == "float32" and y.ndim == 1
    assert abs(len(y) / 16000 - truth["duration"]) < 0.01
    assert 0.05 < float(abs(y).max()) <= 1.0


# ---------------------------------------------------------------- lệch stem / mix

def test_alignment_exact_stem(song):
    d, truth = song
    r = vocal.check_stem_alignment(d / "mix.mp3", d / "vocal.wav", fps=24)
    assert set(r) >= {"mix_duration", "stem_duration", "duration_diff", "offset_ms", "correlation", "ok", "message"}
    assert abs(r["offset_ms"]) <= 10
    assert r["ok"] is True
    assert r["correlation"] >= 0.5
    assert abs(r["mix_duration"] - truth["duration"]) < 0.01
    assert abs(r["duration_diff"]) < 0.01
    json.dumps(r)


def test_alignment_late_stem_and_fix(song, tmp_path):
    d, truth = song
    r = vocal.check_stem_alignment(d / "mix.mp3", d / "vocal_late120.wav", fps=24)
    assert abs(r["offset_ms"] - 120) <= 10, r
    assert r["ok"] is False
    assert "TRỄ" in r["message"]
    fixed = vocal.align_stem(d / "vocal_late120.wav", r["offset_ms"], r["mix_duration"], tmp_path / "fixed.wav")
    with wave.open(str(fixed)) as w:
        assert w.getnframes() == round(r["mix_duration"] * w.getframerate())
    r2 = vocal.check_stem_alignment(d / "mix.mp3", fixed, fps=24)
    assert abs(r2["offset_ms"]) <= 10, r2
    assert r2["ok"] is True


def test_alignment_short_stem(song, tmp_path):
    d, truth = song
    r = vocal.check_stem_alignment(d / "mix.mp3", d / "vocal_short.wav")
    assert abs(r["duration_diff"] + 0.5) < 0.02
    assert r["ok"] is False
    assert "ngắn hơn" in r["message"]
    assert abs(r["offset_ms"]) <= 10   # nội dung vẫn khớp, chỉ thiếu đuôi
    fixed = vocal.align_stem(d / "vocal_short.wav", 0.0, r["mix_duration"], tmp_path / "padded.wav")
    assert vocal.check_stem_alignment(d / "mix.mp3", fixed)["ok"] is True


def test_alignment_early_stem(song, tmp_path):
    d, _ = song
    # stem sớm 80 ms: cắt 80 ms đầu của bản chuẩn (giữ nguyên thời lượng)
    tmp = vocal.align_stem(d / "vocal.wav", 80.0, vocal.load_mono(d / "vocal.wav").size / 16000, tmp_path / "early.wav")
    r = vocal.check_stem_alignment(d / "mix.mp3", tmp)
    assert abs(r["offset_ms"] + 80) <= 10, r
    assert r["ok"] is False and "SỚM" in r["message"]


# ---------------------------------------------------------------- hoạt động giọng (stem)

def test_stem_activity_lines(song, stem_act):
    _, truth = song
    act = stem_act
    assert act["source"] == "stem" and act["confidence"] == "cao"
    assert len(act["regions"]) == len(truth["lines"])
    starts = [r["start"] for r in act["regions"]]
    ends = [r["end"] for r in act["regions"]]
    for line in truth["lines"]:
        assert abs(nearest(starts, line["voice_start"]) - line["voice_start"]) <= 0.06, line["id"]
        assert abs(nearest(ends, line["voice_end"]) - line["voice_end"]) <= 0.06, line["id"]
    assert abs(act["intro_end"] - truth["intro_end"]) <= 0.1
    assert abs(act["outro_start"] - truth["outro_start"]) <= 0.1
    assert act["_elapsed"] < 3.0
    json.dumps(act)


def test_stem_pause_detected(song, stem_act):
    _, truth = song
    p = truth["pause"]
    hits = [q for q in stem_act["pauses"] if overlap(q["start"], q["end"], p["start"], p["end"]) > 0]
    assert len(hits) == 1
    assert abs(hits[0]["start"] - p["start"]) <= 0.06 and abs(hits[0]["end"] - p["end"]) <= 0.06
    # chỗ nghỉ không gồm nhạc dạo đầu / nhạc kết
    assert all(q["start"] >= stem_act["intro_end"] and q["end"] <= stem_act["outro_start"] for q in stem_act["pauses"])


def test_stem_sustain_detected(song, stem_act):
    _, truth = song
    s = truth["sustain"]
    best = max((overlap(q["start"], q["end"], s["start"], s["end"]) for q in stem_act["sustains"]), default=0.0)
    assert best >= 0.8 * (s["end"] - s["start"]), stem_act["sustains"]
    # không có chữ ngân giả ở các câu khác
    assert all(overlap(q["start"], q["end"], s["start"], s["end"]) > 0 for q in stem_act["sustains"])


def test_stem_fast_detected(song, stem_act):
    _, truth = song
    f = truth["fast"]
    hits = [q for q in stem_act["fast"] if overlap(q["start"], q["end"], f["start"], f["end"]) > 0]
    assert hits, stem_act["fast"]
    assert hits[0]["rate"] >= 5.0
    assert overlap(hits[0]["start"], hits[0]["end"], f["start"], f["end"]) >= 0.7 * (f["end"] - f["start"])
    for line in truth["lines"]:
        if line["kind"] != "nhanh":   # câu tốc độ thường không bị coi là hát nhanh
            assert all(overlap(q["start"], q["end"], line["voice_start"], line["voice_end"]) < 0.2
                       for q in stem_act["fast"])


def test_stem_syllable_onsets(song, stem_act):
    _, truth = song
    onsets = stem_act["onsets"]
    syl = [s["onset"] for line in truth["lines"] for s in line["syllables"]]
    matched = sum(abs(nearest(onsets, t) - t) <= 0.04 for t in syl)
    assert matched >= 0.9 * len(syl)
    assert len(onsets) <= 1.1 * len(syl)


# ---------------------------------------------------------------- hoạt động giọng (chỉ có mix)

def test_mix_activity_low_confidence(song, mix_act):
    _, truth = song
    assert mix_act["source"] == "mix" and mix_act["confidence"] == "thap"
    starts = [r["start"] for r in mix_act["regions"]]
    for line in truth["lines"]:
        assert abs(nearest(starts, line["voice_start"]) - line["voice_start"]) <= 0.15, line["id"]
    assert mix_act["_elapsed"] < 3.0


# ---------------------------------------------------------------- gắn câu LRC vào giọng thật

def test_snap_lines_late_entry_and_sustain(song, stem_act, lrc_lines):
    _, truth = song
    out = vocal.snap_lines(lrc_lines, stem_act)
    assert [o["text"] for o in out] == [l["text"] for l in lrc_lines]
    assert all(o["matched"] for o in out)
    late = truth["late_line"]
    l3 = out[late["id"] - 1]
    assert abs(l3["voice_start"] - late["voice_start"]) <= 0.06
    assert l3["late"] is True and abs(l3["snap_delta"] - late["delta"]) <= 0.06
    assert [o["late"] for o in out] == [i == late["id"] - 1 for i in range(len(out))]
    for o, line in zip(out, truth["lines"]):
        assert abs(o["voice_start"] - line["voice_start"]) <= 0.06
    l4 = out[-1]
    assert abs(l4["voice_end"] - truth["sustain"]["end"]) <= 0.1
    # câu 2 kết thúc trước chỗ nghỉ, không lấn sang câu 3
    assert abs(out[1]["voice_end"] - truth["lines"][1]["voice_end"]) <= 0.06


def test_snap_lines_end_none(song, stem_act):
    _, truth = song
    lines = [{"id": l["id"], "start": l["lrc_start"], "end": None, "text": l["text"]} for l in truth["lines"]]
    out = vocal.snap_lines(lines, stem_act)
    assert out[2]["late"] is True
    assert abs(out[-1]["voice_end"] - truth["sustain"]["end"]) <= 0.1


def test_snap_lines_on_mix(song, mix_act, lrc_lines):
    _, truth = song
    out = vocal.snap_lines(lrc_lines, mix_act)
    late = truth["late_line"]
    assert abs(out[late["id"] - 1]["voice_start"] - late["voice_start"]) <= 0.15
    assert out[late["id"] - 1]["late"] is True


# ---------------------------------------------------------------- điểm cắt cảnh

def test_split_points_in_pause(song, stem_act):
    _, truth = song
    l2, l3 = truth["lines"][1], truth["lines"][2]
    start, end = l2["lrc_start"], l3["voice_end"]
    max_len = 6.0
    assert end - start > max_len
    pts = vocal.split_points(start, end, stem_act, max_len=max_len)
    assert len(pts) == 1
    p = truth["pause"]
    assert p["start"] < pts[0] < p["end"]
    assert pts[0].kind == "pause"
    edges = [start, *pts, end]
    assert all(b - a <= max_len for a, b in zip(edges, edges[1:]))
    json.dumps(pts)


def test_split_points_fallback_onset_gap(song, stem_act):
    _, truth = song
    l1 = truth["lines"][0]
    pts = vocal.split_points(l1["voice_start"], l1["voice_end"], stem_act, max_len=4.0)
    assert len(pts) == 1 and pts[0].kind == "onset_gap"
    # rơi vào chỗ lấy hơi giữa hai vế lục bát (khe lớn nhất giữa hai tiếng)
    syl = l1["syllables"]
    assert syl[5]["offset"] <= pts[0] <= syl[6]["onset"]


def test_split_points_short_scene_and_even():
    assert vocal.split_points(0.0, 5.0, {"pauses": [], "onsets": []}, max_len=8.0) == []
    pts = vocal.split_points(0.0, 20.0, {"pauses": [], "onsets": []}, max_len=8.0)
    assert [round(p, 3) for p in pts] == [6.667, 13.333] and all(p.kind == "even" for p in pts)

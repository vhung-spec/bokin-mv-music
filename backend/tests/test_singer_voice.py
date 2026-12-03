"""Bám giọng hát thật (bài thử samples/lipsync_test: dạo 6s, câu nhanh, khoảng nghỉ, câu vào chậm 0.6s, chữ ngân cuối).

- stem giọng lệch 120 ms / ngắn hơn → không dùng cho hát nhép cho tới khi khớp lại (bản phối là đồng hồ chuẩn)
- phân tích giọng → cảnh dạo / cảnh hát theo giọng thật
- mốc câu bám giọng thật (LRC chỉ để hiển thị): câu vào chậm được dời đúng mốc
- tách cảnh dài ở khoảng nghỉ của giọng, không cắt giữa chữ
"""
import json
import uuid

from conftest import wait_jobs  # noqa: F401  (fixture module)

import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LT = ROOT / "samples" / "lipsync_test"


@pytest.fixture(scope="module", autouse=True)
def _ensure_sample():
    if not (LT / "truth.json").exists():
        import importlib.util
        spec = importlib.util.spec_from_file_location("mk", ROOT / "tools" / "make_lipsync_test_song.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)  # type: ignore[union-attr]
        m.generate(LT)


def truth():
    return json.loads((LT / "truth.json").read_text())


def project(client, stem="vocal.wav", n=5):
    st = client.post("/api/projects", json={"name": f"Bám giọng {uuid.uuid4().hex[:4]}", "brief": {"idea": "mẹ chờ con"}}).json()
    pid = st["project"]["id"]
    with open(LT / "mix.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("mix.mp3", f, "audio/mpeg")})
    client.put(f"/api/projects/{pid}/lyrics", json={"raw": (LT / "lyrics.lrc").read_text()})
    if stem:
        with open(LT / stem, "rb") as f:
            r = client.post(f"/api/projects/{pid}/audio/vocal", files={"file": (stem, f, "audio/wav")})
        assert r.status_code == 200, r.text
    return pid


def test_stem_check_and_fix(client):
    from bokin import service as S
    pid = project(client, "vocal_late120.wav")
    st = client.post(f"/api/projects/{pid}/audio/vocal/check").json()
    chk = st["project"]["audio"]["vocal_check"]
    assert not chk["ok"] and 100 < chk["offset_ms"] < 140
    # chưa khớp → hát nhép bám bản phối, không dùng stem lệch
    assert S.lipsync_audio_source(S.get_project(pid)) == "mix"
    st = client.post(f"/api/projects/{pid}/audio/vocal/fix").json()
    a = st["project"]["audio"]
    assert a["vocal_check"]["ok"] and abs(a["vocal_check"]["offset_ms"]) < 5
    assert a["vocal_original_path"] and a["vocal_original_path"] != a["vocal_path"]
    assert S.lipsync_audio_source(S.get_project(pid)) == "vocal"

    pid2 = project(client, "vocal_short.wav")
    chk = client.post(f"/api/projects/{pid2}/audio/vocal/check").json()["project"]["audio"]["vocal_check"]
    assert not chk["ok"] and chk["duration_diff"] < -0.4
    chk = client.post(f"/api/projects/{pid2}/audio/vocal/fix").json()["project"]["audio"]["vocal_check"]
    assert chk["ok"] and abs(chk["duration_diff"]) < 0.05


def test_voice_sections_snap_and_split(client):
    t = truth()
    pid = project(client, "vocal.wav")
    assert client.post(f"/api/projects/{pid}/audio/vocal/check").json()["project"]["audio"]["vocal_check"]["ok"]
    st = client.post(f"/api/projects/{pid}/audio/voice").json()
    v = st["project"]["audio"]["voice"]
    assert v["source"] == "stem" and v["confidence"] == "cao"
    assert abs(v["intro_end"] - t["intro_end"]) < 0.05
    assert any(abs(s["end"] - t["outro_start"]) < 0.06 for s in v["sustains"])  # chữ ngân cuối

    # LRC ghi câu 3 sớm (14.78) nhưng ca sĩ vào ở 15.38 → mốc câu bám giọng thật, giữ mốc LRC để xem lại
    st = client.post(f"/api/projects/{pid}/lyrics/snap-voice").json()
    lines = st["project"]["lyrics"]["lines"]
    for got, want in zip(lines, t["lines"]):
        assert abs(got["start"] - want["voice_start"]) < 0.05, (got, want)
        assert abs(got["end"] - want["voice_end"]) < 0.08, (got, want)
    late = lines[2]
    assert late["late"] and abs(late["lrc_start"] - 14.78) < 0.01

    # dựng cảnh: cảnh nhạc dạo đầu bài không có lời → 'dao'; cảnh có giọng → 'hat' + hát nhép
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": 5}).json()
    sc = st["scenes"]
    first = sc[0]
    assert first["start"] == 0 and first["data"]["section"] == "dao" and not first["data"].get("lipsync")
    sung = [s for s in sc if s["data"]["section"] == "hat"]
    assert sung and all(s["data"].get("lipsync") for s in sung)
    # mọi giây có giọng nằm trong cảnh 'hat'
    for r in st["project"]["audio"]["voice"]["regions"]:
        mid = (r["start"] + r["end"]) / 2
        owner = next(s for s in sc if s["start"] <= mid < s["end"])
        assert owner["data"]["section"] == "hat", (r, owner["start"], owner["end"])

    # nhãn đoạn đặt lại sau khi dời điểm cắt: cảnh đang hát không bao giờ mang nhãn "Nhạc dạo"
    assert not [s["label"] for s in sung if s["label"] in ("Nhạc dạo", "Intro", "Outro")], [s["label"] for s in sc]
    # không điểm cắt nào rơi giữa một chữ đang hát (dời khỏi phách nếu phách rơi vào chữ)
    syl_all = [(x["onset"], x["offset"]) for line in t["lines"] for x in line["syllables"]]
    for x in sc[:-1]:
        c = x["end"]
        assert not any(a + 0.02 < c < b - 0.02 for a, b in syl_all), f"điểm cắt {c} rơi giữa chữ"
        assert not any(r["start"] + 0.02 < c < r["end"] - 0.02 for r in v["regions"]), f"điểm cắt {c} giữa vùng hát"

    # tách cảnh hát dài ở khoảng nghỉ (không cắt giữa chữ)
    longest = max(sung, key=lambda s: s["end"] - s["start"])
    max_len = max(2.5, (longest["end"] - longest["start"]) / 2 + 0.2)
    r = client.post(f"/api/projects/{pid}/scenes/{longest['id']}/split-pause", json={"max_len": max_len})
    assert r.status_code == 200, r.text
    after = r.json()["scenes"]
    cuts = sorted({s["start"] for s in after} - {s["start"] for s in sc})
    assert cuts
    syl = [(x["onset"], x["offset"]) for line in t["lines"] for x in line["syllables"]]
    for c in cuts:
        assert not any(a + 0.02 < c < b - 0.02 for a, b in syl), f"cắt giữa chữ ở {c}"


def test_full_song_labels_and_cuts(client):
    """Bài Bolero trọn bài (samples/bolero_tron): dạo 12 s, gian tấu 14 s, câu nhanh, chữ ngân cuối.
    Sau khi dời điểm cắt vào khoảng nghỉ: nhãn đoạn khớp câu thật sự trong cảnh, không cắt giữa chữ."""
    bt = ROOT / "samples" / "bolero_tron"
    t = json.loads((bt / "truth.json").read_text())
    pid = client.post("/api/projects", json={"name": "Bolero trọn bài", "brief": {"idea": "mẹ chờ con"}}).json()["project"]["id"]
    with open(bt / "mix.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("mix.mp3", f, "audio/mpeg")})
    client.put(f"/api/projects/{pid}/lyrics", json={"raw": (bt / "lyrics.lrc").read_text()})
    with open(bt / "vocal.wav", "rb") as f:
        client.post(f"/api/projects/{pid}/audio/vocal", files={"file": ("vocal.wav", f, "audio/wav")})
    assert client.post(f"/api/projects/{pid}/audio/vocal/check").json()["project"]["audio"]["vocal_check"]["ok"]
    client.post(f"/api/projects/{pid}/audio/voice")
    lines = client.post(f"/api/projects/{pid}/lyrics/snap-voice").json()["project"]["lyrics"]["lines"]
    late = next(x for x in lines if abs(x["start"] - t["late_line"]["voice_start"]) < 0.05)
    assert late["late"]
    sc = client.post(f"/api/projects/{pid}/scenes/segment", json={}).json()["scenes"]
    syl = [(x["onset"], x["offset"]) for line in t["lines"] for x in line["syllables"]]
    for x in sc[:-1]:
        assert not any(a + 0.02 < x["end"] < b - 0.02 for a, b in syl), f"điểm cắt {x['end']} rơi giữa chữ"
    for x in sc:
        if x["data"]["section"] == "hat":
            assert x["label"] not in ("Nhạc dạo", "Intro", "Outro"), (x["start"], x["end"], x["label"])
    # gian tấu giữa bài (68,8–82,8 s) là cảnh dạo, không hát nhép
    mid = next(x for x in sc if x["start"] <= 75 < x["end"])
    assert mid["data"]["section"] == "dao" and mid["label"] == "Nhạc dạo" and not mid["data"].get("lipsync")
    assert sc[0]["label"] == "Intro" and sc[-1]["label"] == "Outro"

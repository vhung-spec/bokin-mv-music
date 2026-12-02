"""Giai đoạn 2: karaoke từng chữ, video dọc, nối tiếp clip, mờ chuyển cảnh, hát nhép, căn lời, chỉnh nhịp."""
import subprocess
import tempfile
import uuid
from pathlib import Path

import httpx

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


def setup(client, n=4):
    st = client.post("/api/projects", json={"name": "GĐ2", "brief": {"idea": "thử"}}).json()
    pid = st["project"]["id"]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("a.mp3", f, "audio/mpeg")})
    client.put(f"/api/projects/{pid}/lyrics", json={"raw": (SAMPLES / "me_oi_con_ve_57s.lrc").read_text()})
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": n}).json()
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    return pid, client.get(f"/api/projects/{pid}").json()


def export(client, pid, **kw):
    j = client.post(f"/api/projects/{pid}/export", json={"idempotency_key": key(), **kw}).json()
    wait_jobs(client, pid, 900)
    j = client.get(f"/api/jobs/{j['id']}").json()
    assert j["status"] == "succeeded", j.get("error")
    return next(e for e in client.get(f"/api/projects/{pid}").json()["exports"] if e["id"] == j["result"]["export_id"])


def data_dir(client):
    return Path(client.get("/api/settings").json()["data_dir"])


def test_words_and_karaoke_vertical(client):
    pid, st = setup(client)
    lines = st["project"]["lyrics"]["lines"]
    assert lines[0]["words"][0]["w"] == "Chiều" and len(lines[0]["words"]) == 7
    # chỉnh tay mốc chữ của câu đầu
    l0 = dict(lines[0])
    l0["words"] = [{"w": w["w"], "t": round(6.9 + 0.3 * i, 3)} for i, w in enumerate(l0["words"])]
    l0["words_manual"] = True
    client.put(f"/api/projects/{pid}/lyrics/lines", json={"lines": [l0] + lines[1:]})
    client.patch(f"/api/projects/{pid}", json={"settings": {"karaoke": {"enabled": True, "size": 60}}})
    ex = export(client, pid, kind="draft", aspect="9:16")
    assert ex["report"]["ok"] and ex["report"]["probe"]["width"] == 720 and ex["report"]["probe"]["height"] == 1280
    assert ex["report"]["karaoke"] is True
    mp4 = data_dir(client) / ex["path"]
    ass = mp4.with_suffix(".ass").read_text(encoding="utf-8")
    assert "PlayResX: 720" in ass and "PlayResY: 1280" in ass and "{\\kf30}Chiều" in ass
    assert mp4.with_suffix(".srt").exists()
    # chữ karaoke thật sự được in: khung có chữ khác khung không chữ
    def frame(t, path):
        return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "rawvideo",
                               "-pix_fmt", "gray", "-"], capture_output=True).stdout
    ex2 = export(client, pid, kind="draft", aspect="9:16", karaoke=False)
    a, b = frame(8.0, mp4), frame(8.0, data_dir(client) / ex2["path"])
    assert len(a) == len(b) and sum(x != y for x, y in zip(a, b)) > 500


def test_chain_fade_and_square(client):
    pid, st = setup(client)
    s1 = st["scenes"][1]
    # clip có sẵn ngắn hơn cảnh -> nối tiếp từ khung cuối bằng chuyển động cục bộ
    tmp = Path(tempfile.mkdtemp()) / "ngan.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=24:d=2", "-pix_fmt", "yuv420p", str(tmp)], check=True)
    with open(tmp, "rb") as f:
        st = client.post(f"/api/projects/{pid}/scenes/{s1['id']}/clips/upload", files={"file": ("ngan.mp4", f, "video/mp4")}).json()
    c1 = next(x for x in st["scenes"] if x["id"] == s1["id"])["clips"][0]
    client.post(f"/api/projects/{pid}/scenes/{s1['id']}/clips/approve", json={"clip_id": c1["id"]})
    j = client.post(f"/api/projects/{pid}/scenes/{s1['id']}/clips/{c1['id']}/extend", json={"provider": "local_motion", "idempotency_key": key()}).json()
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    sc = next(x for x in st["scenes"] if x["id"] == s1["id"])
    ext = next(c for c in sc["clips"] if c["id"] != c1["id"])
    assert ext["params"]["parent_clip_id"] == c1["id"]
    client.post(f"/api/projects/{pid}/scenes/{s1['id']}/clips/approve", json={"clip_id": ext["id"]})
    sc = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == s1["id"])
    assert sc["data"]["clip_chain"] == [c1["id"], ext["id"]]
    s2 = st["scenes"][2]
    client.patch(f"/api/projects/{pid}/scenes/{s2['id']}", json={"data": {"transition_in": "fade"}})
    client.patch(f"/api/projects/{pid}/scenes/{st['scenes'][0]['id']}", json={"data": {"crops": {"1:1": {"x": 0.1, "y": 0.0, "w": 0.5}}}})
    ex = export(client, pid, kind="final", aspect="1:1", karaoke=False)
    assert ex["report"]["ok"], ex["report"]["checks"]
    assert ex["report"]["probe"]["width"] == ex["report"]["probe"]["height"] == 1080
    snap = {x["scene_id"]: x for x in ex["snapshot"]}
    assert snap[s1["id"]]["chain"] == [c1["id"], ext["id"]]
    assert snap[s2["id"]]["fade"][0] == 12 and snap[s1["id"]]["fade"][1] == 12


def test_lipsync_and_align_and_beats(client, mock_url):
    pid, st = setup(client, 3)
    s = st["scenes"][1]
    client.patch(f"/api/projects/{pid}/scenes/{s['id']}", json={"data": {"lipsync": True}})
    plan = client.post(f"/api/projects/{pid}/motion/estimate", json={"scene_ids": [s["id"]], "provider": "local_motion", "variants": 1}).json()
    assert plan["rows"][0]["lipsync"] is False and "không hát nhép" in plan["rows"][0]["note"]
    client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s["id"]], "provider": "elevenlabs", "variants": 1, "idempotency_key": key()})
    wait_jobs(client, pid)
    log = [x for x in httpx.get(f"{mock_url}/_mock/requests").json() if x["kind"] == "el_video" and x["body"].get("model_id", "").startswith("creatify")]
    assert log and log[-1]["body"]["audio_mime"] == "audio/wav" and log[-1]["body"]["audio_bytes"] > 10000
    sc = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == s["id"])
    assert sc["clips"][0]["params"]["lipsync"] is True
    # căn lời từng chữ (giả lập ElevenLabs)
    j = client.post(f"/api/projects/{pid}/lyrics/align", json={"idempotency_key": key()}).json()
    wait_jobs(client, pid)
    assert client.get(f"/api/jobs/{j['id']}").json()["status"] == "succeeded"
    l0 = client.get(f"/api/projects/{pid}").json()["project"]["lyrics"]["lines"][0]
    assert l0["words_manual"] and l0["words"][0]["t"] == 1.0
    # nhịp ×2 và đặt phách mạnh
    a1 = client.get(f"/api/projects/{pid}/audio/analysis").json()
    client.patch(f"/api/projects/{pid}", json={"settings": {"tempo_factor": 2, "downbeat_anchor": a1["beats"][2]}})
    a2 = client.get(f"/api/projects/{pid}/audio/analysis").json()
    assert len(a2["beats"]) == 2 * len(a1["beats"]) - 1 and abs(a2["tempo"] - 2 * a1["tempo"]) < 0.1
    assert a1["beats"][2] in a2["downbeats"]


def test_qa_and_library(client):
    pid, st = setup(client, 3)
    # clip có đoạn đen để kiểm tra
    tmp = Path(tempfile.mkdtemp()) / "den.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=640x360:r=24:d=2", "-f", "lavfi",
                    "-i", "testsrc2=s=640x360:r=24:d=2", "-filter_complex", "[0][1]concat=n=2:v=1", "-pix_fmt", "yuv420p", str(tmp)], check=True)
    s0 = st["scenes"][0]
    with open(tmp, "rb") as f:
        st = client.post(f"/api/projects/{pid}/scenes/{s0['id']}/clips/upload", files={"file": ("den.mp4", f, "video/mp4")}).json()
    c = next(x for x in st["scenes"] if x["id"] == s0["id"])["clips"][0]
    client.post(f"/api/projects/{pid}/scenes/{s0['id']}/clips/approve", json={"clip_id": c["id"]})
    j = client.post(f"/api/projects/{pid}/qa", json={"idempotency_key": key()}).json()
    wait_jobs(client, pid)
    assert client.get(f"/api/jobs/{j['id']}").json()["status"] == "succeeded"
    sc = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == s0["id"])
    assert any("khung đen" in w for w in sc["data"]["qa"]["warnings"])
    # thư viện: lưu nhân vật (kèm ảnh tham chiếu) từ dự án A, dùng ở dự án B
    client.patch(f"/api/projects/{pid}", json={"bible": {"characters": [{"key": "me", "name": "Người mẹ", "age": "60", "costume": "áo bà ba nâu"}]}})
    from PIL import Image
    ref = Path(tempfile.mkdtemp()) / "me.png"
    Image.new("RGB", (64, 64), (120, 80, 60)).save(ref)
    with open(ref, "rb") as f:
        client.post(f"/api/projects/{pid}/refs", files={"file": ("me.png", f, "image/png")}, data={"entity_type": "character", "entity_key": "me"})
    it = client.post(f"/api/projects/{pid}/library/save", json={"kind": "character", "key": "me"}).json()
    assert it["name"] == "Người mẹ" and len(it["refs"]) == 1
    pid2 = client.post("/api/projects", json={"name": "Dự án B", "brief": {}}).json()["project"]["id"]
    client.patch(f"/api/projects/{pid2}", json={"bible": {"characters": [{"key": "me", "name": "Bà"}]}})
    st2 = client.post(f"/api/projects/{pid2}/library/use", json={"item_id": it["id"]}).json()
    chars = st2["project"]["bible"]["characters"]
    assert [c["key"] for c in chars] == ["me", "me_2"] and chars[1]["costume"] == "áo bà ba nâu"
    assert any(r["entity_key"] == "me_2" for r in st2["refs"])
    lib = client.get("/api/library").json()
    st2 = client.post(f"/api/projects/{pid2}/style", json={"preset_id": lib["styles"][0]["id"]}).json()
    assert st2["project"]["brief"]["visual_style"] == lib["styles"][0]["visual_style"]

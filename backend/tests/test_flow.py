"""Kiểm thử luồng chính qua API (dịch vụ offline: mẫu kịch bản, ảnh phác thảo, chuyển động cục bộ)."""
import uuid

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


def test_full_flow(client):
    st = client.post("/api/projects", json={"name": "Mẹ Ơi Con Về", "brief": {
        "idea": "MV bolero kể về người con xa quê trở về thăm mẹ", "genre": "Bolero", "region": "Nam Bộ (miền Tây)",
        "era": "Hiện đại"}}).json()
    pid = st["project"]["id"]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        st = client.post(f"/api/projects/{pid}/audio", files={"file": ("me_oi_con_ve.mp3", f, "audio/mpeg")}).json()
    assert abs(st["project"]["audio"]["duration"] - 57.9) < 0.2
    st = client.put(f"/api/projects/{pid}/lyrics", json={"raw": (SAMPLES / "me_oi_con_ve_57s.lrc").read_text()}).json()
    lines = st["project"]["lyrics"]["lines"]
    assert lines[0]["text"] == "Chiều quê mẹ đứng bên hiên vắng" and not lines[0]["draft"]
    assert lines[4]["section"] == "Điệp khúc"

    # cách kể
    client.post(f"/api/projects/{pid}/script/story", json={"provider": "template", "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    opts = st["project"]["story"]["options"]
    assert len(opts) == 3
    client.post(f"/api/projects/{pid}/story/choose", json={"option_id": opts[0]["id"]})
    client.post(f"/api/projects/{pid}/script/bible", json={"provider": "template", "idempotency_key": key()})
    wait_jobs(client, pid)

    # cảnh
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={}).json()
    scenes = st["scenes"]
    assert 6 <= len(scenes) <= 9
    assert scenes[0]["start"] == 0 and abs(scenes[-1]["end"] - st["project"]["audio"]["duration"]) < 1e-6
    for a, b in zip(scenes, scenes[1:]):
        assert a["end"] == b["start"]
    client.post(f"/api/projects/{pid}/script/scenes", json={"provider": "template", "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        assert 2 <= len(s["data"]["options"]) <= 3
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/choose", json={"option_id": s["data"]["options"][0]["id"]})
    # sửa một cảnh bằng tiếng Việt
    s3 = st["scenes"][2]
    client.patch(f"/api/projects/{pid}/scenes/{s3['id']}", json={"data": {"desc": {"action": "Mẹ dọn mâm cơm có hai chiếc bát, nhìn ra ngõ rồi cất một chiếc"}}})

    # ảnh phác thảo cho mọi cảnh + duyệt
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        assert s["images"], s["id"]
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")

    # bấm 2 lần cùng key -> chỉ 1 job
    s5 = st["scenes"][4]
    k = key()
    r1 = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s5["id"]], "provider": "local_motion", "variants": 2, "idempotency_key": k}).json()
    r2 = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s5["id"]], "provider": "local_motion", "variants": 2, "idempotency_key": k}).json()
    assert [j["id"] for j in r1["jobs"]] == [j["id"] for j in r2["jobs"]]
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    s5 = next(s for s in st["scenes"] if s["id"] == s5["id"])
    assert len(s5["clips"]) == 2
    v2 = next(c for c in s5["clips"] if c["version"] == 2)
    assert v2["image_id"] == s5["approved_image_id"]
    client.post(f"/api/projects/{pid}/scenes/{s5['id']}/clips/approve", json={"clip_id": v2["id"]})

    # xuất MV cuối, kiểm tra snapshot dùng đúng clip v2
    client.post(f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()})
    wait_jobs(client, pid, 600)
    st = client.get(f"/api/projects/{pid}").json()
    ex = st["exports"][0]
    assert ex["report"]["ok"], ex["report"]
    used = next(x for x in ex["snapshot"] if x["scene_id"] == s5["id"])
    assert used["kind"] == "clip" and used["clip_id"] == v2["id"]

    # giữ ảnh cảnh 05, chỉ đổi chuyển động -> ảnh không đổi
    img_before = s5["approved_image_id"]
    client.patch(f"/api/projects/{pid}/scenes/{s5['id']}", json={"data": {"motion": {"environment": "gió nhẹ", "camera": "máy cố định"}}})
    st = client.get(f"/api/projects/{pid}").json()
    s5b = next(s for s in st["scenes"] if s["id"] == s5["id"])
    assert s5b["approved_image_id"] == img_before and s5b["data"]["motion"]["environment"] == "gió nhẹ"

    # đóng gói -> xóa -> mở lại: trạng thái giữ nguyên
    before = client.get(f"/api/projects/{pid}").json()
    z = client.get(f"/api/projects/{pid}/bundle")
    assert z.status_code == 200 and len(z.content) > 10000
    client.delete(f"/api/projects/{pid}")
    assert client.get(f"/api/projects/{pid}").status_code == 404
    st = client.post("/api/projects/import", files={"file": ("du_an.bokin.zip", z.content, "application/zip")}).json()
    sig = lambda s: [(x["id"], x["start"], x["end"], x["approved_image_id"], x["approved_clip_id"], len(x["images"]), len(x["clips"])) for x in s["scenes"]]
    assert sig(st) == sig(before)
    assert client.get(st["scenes"][4]["approved_clip"]["url"]).status_code == 200


def test_idea_first_then_audio(client):
    """Bắt đầu từ ý tưởng khi chưa có nhạc, phác thảo cảnh, rồi gắn thời gian khi có nhạc."""
    st = client.post("/api/projects", json={"name": "Chưa có nhạc", "brief": {"idea": "MV phong cảnh miền Tây"}}).json()
    pid = st["project"]["id"]
    st = client.post(f"/api/projects/{pid}/scenes/draft", json={"count": 5, "planned": 4}).json()
    assert [s["start"] for s in st["scenes"]] == [0, 4, 8, 12, 16]
    sid = st["scenes"][1]["id"]
    st = client.post(f"/api/projects/{pid}/scenes/{sid}/cut", json={"end": 10}).json()  # cảnh 2 dài 6s, các cảnh sau dời theo
    assert st["scenes"][2]["start"] == 10 and st["scenes"][4]["end"] == 22
    ids = [s["id"] for s in st["scenes"]]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        st = client.post(f"/api/projects/{pid}/audio", files={"file": ("a.mp3", f, "audio/mpeg")}).json()
    assert [s["id"] for s in st["scenes"]] == ids  # giữ cảnh & thứ tự
    assert st["scenes"][0]["start"] == 0 and abs(st["scenes"][-1]["end"] - st["project"]["audio"]["duration"]) < 1e-6

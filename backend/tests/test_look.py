"""1.4 Kịch bản & tạo ảnh: bộ ảnh chuẩn ca sĩ (chính diện + 3/4), trang phục theo đoạn, bối cảnh nền, ca sĩ chỉ gắn vào
cảnh có ca sĩ, thử 3 cảnh đại diện trước cả loạt, diễn biến cảm xúc trước phương án cảnh (mục đích, hành động nhìn
thấy, nối cảnh trước, quan hệ với lời, không trùng nhau)."""
import uuid

from conftest import wait_jobs
from test_singer_mode import add_singer_ref, approve_all, new_project


def key():
    return uuid.uuid4().hex


def refs_sent(c, pid, sid):
    jobs = c.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "comfyui", "idempotency_key": key()}).json()["jobs"]
    req = c.get(f"/api/jobs/{jobs[0]['id']}").json()["request"]
    c.post(f"/api/jobs/{jobs[0]['id']}/cancel")
    return req


def test_standard_set_costume_and_singer_only_where_present(client):
    c = client
    pid, st = new_project(c, "Bộ ảnh chuẩn", n=4)
    for color, name in (((200, 160, 130), "chinh_dien.png"), ((120, 90, 80), "goc_34.png"), ((90, 90, 160), "khac.png")):
        assert add_singer_ref(c, pid, color, name).status_code == 200
    st = c.get(f"/api/projects/{pid}").json()
    ids = [r["id"] for r in st["refs"] if r["entity_key"] == "ca_si"]
    front_id, side_id, other_id = ids[0], ids[1], ids[2]
    scenes = st["scenes"]
    hat = next(s for s in scenes if s["data"]["section"] == "hat")
    dao = next(s for s in scenes if s["data"]["section"] == "dao")
    label = hat["label"]
    st = c.post(f"/api/projects/{pid}/singer/look", json={
        "side_ref_id": side_id, "front_ref_id": front_id,
        "costumes": {label: {"text": "áo dài lụa trắng", "en": "a white silk ao dai"}},
        "base_location": {"text": "hiên nhà gỗ miền Tây", "en": "a wooden veranda in the Mekong Delta"}}).json()
    sg = st["project"]["settings"]["singer"]
    assert sg["front_ref_id"] == front_id and sg["costumes"][label]["en"] == "a white silk ao dai"
    # cảnh hát: bộ ảnh chuẩn đứng đầu (chính diện, 3/4) rồi ảnh khác; prompt có trang phục của đoạn + bối cảnh nền
    req = refs_sent(c, pid, hat["id"])
    assert req["ref_ids"][:2] == [front_id, side_id] and other_id in req["ref_ids"]
    assert "white silk ao dai" in req["prompt"] and "Mekong Delta" in req["prompt"]
    st = c.get(f"/api/projects/{pid}").json()
    assert next(s for s in st["scenes"] if s["id"] == hat["id"])["has_singer"] is True
    # cảnh nhạc dạo chọn phương án "minh họa không người" -> không gắn ảnh ca sĩ
    c.post(f"/api/projects/{pid}/scenes/{dao['id']}/choose", json={"custom": {
        "title": "Cảnh minh họa", "characters": "", "location": "Bờ sông", "action": "Bờ sông không người lúc chiều",
        "shot_size": "toàn cảnh", "image_prompt": "Wide establishing shot, no people, riverbank at dusk"}})
    st = c.get(f"/api/projects/{pid}").json()
    assert next(s for s in st["scenes"] if s["id"] == dao["id"])["has_singer"] is False
    req = refs_sent(c, pid, dao["id"])
    assert not set(req["ref_ids"]) & {front_id, side_id, other_id}
    assert "ao dai" not in req["prompt"]
    # người dựng bật tay "có ca sĩ" -> gắn lại
    c.patch(f"/api/projects/{pid}/scenes/{dao['id']}", json={"data": {"no_singer": False}})
    assert refs_sent(c, pid, dao["id"])["ref_ids"][:2] == [front_id, side_id]
    # ca sĩ đã khóa -> không đổi bộ ảnh chuẩn
    c.post(f"/api/projects/{pid}/singer", json={"locked": True})
    r = c.post(f"/api/projects/{pid}/singer/look", json={"front_ref_id": other_id})
    assert r.status_code == 400 and "khóa" in r.json()["detail"]
    # trang phục theo đoạn vẫn đổi được khi đã khóa mặt
    assert c.post(f"/api/projects/{pid}/singer/look", json={"costumes": {label: {"text": "áo bà ba nâu"}}}).status_code == 200


def test_trial_three_representative_scenes(client):
    c = client
    pid, st = new_project(c, "Thử 3 cảnh", n=6)
    labels = ["Intro", "Phiên khúc 1", "Phiên khúc 1", "Điệp khúc", "Điệp khúc", "Outro"]
    for s, lab in zip(st["scenes"], labels):
        c.patch(f"/api/projects/{pid}/scenes/{s['id']}", json={"label": lab})
    st = c.post(f"/api/projects/{pid}/image-trial", json={"action": "pick"}).json()
    t = st["project"]["settings"]["image_trial"]
    assert t["status"] == "dang_thu" and len(t["scene_ids"]) == 3 and len(set(t["scene_ids"])) == 3
    by = {s["id"]: s for s in st["scenes"]}
    picked = [by[i] for i in t["scene_ids"]]
    assert any("Điệp" in s["label"] for s in picked), "có một cảnh điệp khúc"
    assert any(s["data"]["section"] == "dao" for s in picked), "có một cảnh nhạc dạo / không hát"
    # chưa duyệt ảnh cảnh thử -> chưa chốt đạt được
    r = c.post(f"/api/projects/{pid}/image-trial", json={"action": "dat"})
    assert r.status_code == 400 and "chưa duyệt" in r.json()["detail"]
    for sid in t["scene_ids"]:
        c.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(c, pid)
    st = c.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        if s["id"] in t["scene_ids"]:
            c.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    st = c.post(f"/api/projects/{pid}/image-trial", json={"action": "dat", "note": "mặt giống, áo đúng"}).json()
    assert st["project"]["settings"]["image_trial"]["status"] == "dat"
    st = c.post(f"/api/projects/{pid}/image-trial", json={"action": "reset"}).json()
    assert st["project"]["settings"]["image_trial"]["status"] == "chua_thu"


def test_arc_before_options_and_option_fields(client):
    c = client
    pid, st = new_project(c, "Diễn biến cảm xúc", n=4)
    labels = ["Intro", "Phiên khúc 1", "Điệp khúc", "Điệp khúc"]
    for s, lab in zip(st["scenes"], labels):
        c.patch(f"/api/projects/{pid}/scenes/{s['id']}", json={"label": lab})
    # mẫu theo đoạn (không AI): 3 đoạn, điệp khúc cường độ cao nhất
    st = c.post(f"/api/projects/{pid}/arc/template").json()
    arc = st["project"]["story"]["arc"]["items"]
    assert [a["section"] for a in arc] == ["Intro", "Phiên khúc 1", "Điệp khúc"]
    assert arc[2]["cuong_do"] > arc[0]["cuong_do"]
    # sửa tay bằng tiếng Việt
    arc[1]["cam_xuc"] = "Day dứt khi nhìn chiếc ghế trống"
    st = c.put(f"/api/projects/{pid}/arc", json={"items": arc}).json()
    assert st["project"]["story"]["arc"]["items"][1]["cam_xuc"].startswith("Day dứt") and st["project"]["story"]["arc"]["source"] == "user"
    # gợi ý diễn biến bằng dịch vụ AI (giả lập) -> giữ đúng tên đoạn
    c.post(f"/api/projects/{pid}/script/arc", json={"provider": "openai", "idempotency_key": key()})
    wait_jobs(c, pid)
    st = c.get(f"/api/projects/{pid}").json()
    assert [a["section"] for a in st["project"]["story"]["arc"]["items"]] == ["Intro", "Phiên khúc 1", "Điệp khúc"]
    assert all(1 <= a["cuong_do"] <= 5 for a in st["project"]["story"]["arc"]["items"])
    # phương án cảnh: có mục đích + quan hệ với lời (mẫu offline cũng có), chọn thì vào mô tả sửa được
    c.post(f"/api/projects/{pid}/script/scenes", json={"provider": "template", "idempotency_key": key(), "n": 3})
    wait_jobs(c, pid)
    st = c.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        for o in s["data"]["options"]:
            assert o["purpose"] and o["lyric_link"] and o["action"] and "warnings" in o
    s = st["scenes"][2]
    st = c.post(f"/api/projects/{pid}/scenes/{s['id']}/choose", json={"option_id": s["data"]["options"][0]["id"]}).json()
    desc = next(x for x in st["scenes"] if x["id"] == s["id"])["data"]["desc"]
    assert desc["purpose"] and desc["lyric_link"]
    st = c.patch(f"/api/projects/{pid}/scenes/{s['id']}", json={"data": {"desc": {"purpose": "Đẩy nỗi nhớ lên cao trào"}}}).json()
    assert next(x for x in st["scenes"] if x["id"] == s["id"])["data"]["desc"]["purpose"] == "Đẩy nỗi nhớ lên cao trào"


def test_similar_options_flagged():
    from bokin import look
    p = {"story": {}, "settings": {}}
    opts = [
        {"location": "Hiên nhà gỗ", "shot_size": "cận cảnh", "action": "Ca sĩ hát nhìn về phía máy, tay đặt trước ngực"},
        {"location": "Hiên nhà gỗ", "shot_size": "cận cảnh", "action": "Ca sĩ hát nhìn về phía máy, tay đặt trước ngực nhẹ"},
        {"location": "Bờ sông", "shot_size": "toàn cảnh", "action": "Bờ sông không người, xuồng trôi chậm"},
    ]
    prev = {"location": "Bờ sông", "shot_size": "toàn cảnh", "action": "Bờ sông không người, xuồng trôi chậm"}
    look.enrich_options(p, {"start": 0, "lyrics": "Mẹ ơi con về rồi"}, opts, prev)
    assert opts[0]["warnings"] == []
    assert opts[1]["warnings"] == ["Gần giống phương án 1"]
    assert "Lặp góc / bối cảnh của cảnh liền trước" in opts[2]["warnings"]
    assert opts[0]["lyric_link"].startswith("Minh họa trực tiếp")

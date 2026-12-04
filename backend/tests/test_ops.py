"""1.4 Đợt 3 — đo lường sản xuất và chi phí theo lô.

Kiểm: tỷ lệ trả sửa + lý do + thời gian chờ duyệt lấy từ lượt giao; số ảnh trên mỗi cảnh đã duyệt; cảnh làm lại sau
khi giao; chi phí ba nhóm tách riêng (tiền API / công cụ ngoài / chưa ghi); credit chỉ quy ra tiền khi có đơn giá;
ghi lại cùng lô (cùng tệp nhập lại, hoặc cùng mã hóa đơn) không cộng hai lần; chi phí mỗi phút MV ghi rõ gồm / không gồm."""
import subprocess
from pathlib import Path

import pytest

from test_assignments import assign, board, flow_import, row
from test_flow_takes import data_dir, project_with_images, scene_image, upload_image


def clip_file(c, name: str, color: str) -> Path:
    """Clip 2 giây, mỗi màu một nội dung khác nhau (băm tệp khác nhau)."""
    out = data_dir(c) / name
    if not out.exists():
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=640x360:r=24", "-t", "2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def ops(c, pid):
    r = c.get(f"/api/projects/{pid}/ops")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def made(client):
    """3 cảnh có ảnh duyệt, giao cả 3 cho Kling, nhân viên nộp 3 clip: duyệt 1, trả sửa 1, còn 1 chờ duyệt."""
    c = client
    pid, sc, imgs = project_with_images(c, "Đo lường 1.4", n=3, seed0=70)
    res = assign(c, pid, [s["id"] for s in sc], tool="kling")
    files = {}
    for s, color in zip(sc, ("red", "green", "blue")):
        code = row(res["board"], s["id"])["current"]["code"]
        files[s["id"]] = clip_file(c, f"ops_{color}.mp4", color)
        flow_import(c, pid, files[s["id"]], f"{code}.mp4", s["id"])
    b = board(c, pid)
    r0, r1 = row(b, sc[0]["id"])["current"], row(b, sc[1]["id"])["current"]
    assert r0["status"] == "nop" and r1["status"] == "nop"
    assert c.post(f"/api/assignments/{r0['id']}/approve", json={"expected_rev": r0["rev"]}).status_code == 200
    r = c.post(f"/api/assignments/{r1['id']}/return", json={"expected_rev": r1["rev"], "reason": "khau_hinh",
                                                              "note": "môi lệch nhịp 2", "t": sc[1]["start"] + 0.5})
    assert r.status_code == 200, r.text
    return {"pid": pid, "sc": sc, "imgs": imgs, "files": files}


def test_return_rate_reasons_and_review_wait(client, made):
    o = ops(client, made["pid"])
    lt = o["luot"]
    assert lt["luot_giao"] == 4, "trả sửa tạo lượt mới cho cảnh 2"
    assert lt["clip_nop"] == 3 and lt["clip_tra_sua"] == 1 and lt["ty_le_tra_sua"] == pytest.approx(1 / 3, abs=1e-3)
    assert lt["ly_do_tra_sua"] == [{"ma": "khau_hinh", "ly_do": "Khẩu hình lệch", "so": 1}]
    tg = o["thoi_gian"]
    assert tg["cho_duyet_gio"]["so"] == 2, "duyệt + trả sửa đều chấm dứt thời gian chờ"
    assert tg["dang_cho_duyet"]["so"] == 1
    assert tg["lam_clip_gio"]["so"] == 3
    assert tg["gio_lam_that"] >= 0 and "Giờ làm thật" in tg["ghi_chu"]
    # mỗi cảnh một ảnh tải lên rồi duyệt ngay
    assert o["luot"]["anh_moi_canh_duyet"] == 1.0 and o["luot"]["canh_duyet_ngay_anh_dau"] == 3
    assert o["luot"]["canh_lam_lai_sau_giao"] == []


def test_images_per_approved_scene_and_redo_after_assign(client, made):
    c, pid, sc = client, made["pid"], made["sc"]
    # cảnh 3 (đang chờ duyệt clip) đổi sang ảnh V2 -> giao lại sau đó là "làm lại sau khi giao"
    upload_image(c, pid, sc[2]["id"], scene_image(99), name="v2.png")
    o = ops(c, pid)
    assert o["luot"]["anh_moi_canh_duyet"] == pytest.approx(4 / 3, abs=0.01)
    assert o["luot"]["canh_duyet_ngay_anh_dau"] == 2
    cur = row(board(c, pid), sc[2]["id"])["current"]
    c.post(f"/api/assignments/{cur['id']}/return", json={"expected_rev": cur["rev"], "reason": "khac", "note": "đổi ảnh V2"})
    redo = {r["scene_id"]: r for r in ops(c, pid)["luot"]["canh_lam_lai_sau_giao"]}
    assert sc[2]["id"] in redo and "ảnh" in redo[sc[2]["id"]]["ly_do"]


def test_batch_cost_buckets_and_no_double_count(client, made):
    c, pid, sc = client, made["pid"], made["sc"]
    o = ops(c, pid)
    cp = o["chi_phi"]
    clip_ids = cp["chua_ghi"]["clip_ids"]
    assert cp["chua_ghi"]["clip"] == 3 and len(clip_ids) == 3
    items = cp["chua_ghi"]["items"]
    assert {i["tool"] for i in items} == {"kling"} and sorted(i["scene_number"] for i in items) == [1, 2, 3]
    assert all(i["code"] and i["code"].endswith("take01") for i in items) and "kling" in cp["cong_cu"]
    assert cp["cong_cu_ngoai"]["theo_cong_cu"] == [] and cp["tien_api"]["so_tien"] == 0
    # thiếu cả credit lẫn tiền -> không ghi
    r = c.post(f"/api/projects/{pid}/cost-entries", json={"tool": "kling", "clip_ids": clip_ids})
    assert r.status_code == 400
    # lô Kling: 3 take, 30 credit, CHƯA có đơn giá -> credit giữ nguyên, không quy ra tiền
    e = c.post(f"/api/projects/{pid}/cost-entries", json={"tool": "kling", "clip_ids": clip_ids, "credits": 30}).json()
    assert e["duplicate"] is False and e["takes"] == 3
    o = ops(c, pid)
    cp = o["chi_phi"]
    assert cp["chua_ghi"]["clip"] == 0
    k = cp["cong_cu_ngoai"]["theo_cong_cu"][0]
    assert k["tool"] == "kling" and k["lo"] == 1 and k["take"] == 3 and k["credit"] == 30 and k["tien"] == 0
    assert cp["cong_cu_ngoai"]["credit_chua_quy_doi"] == {"kling": 30} and cp["cong_cu_ngoai"]["quy_doi_tu_credit"] == 0
    assert cp["moi_phut_mv"]["so_tien"] == 0
    assert any("kling 30" in x for x in cp["moi_phut_mv"]["khong_gom"])
    # ghi lại đúng lô đó -> báo trùng, không cộng
    again = c.post(f"/api/projects/{pid}/cost-entries", json={"tool": "kling", "clip_ids": clip_ids, "credits": 30}).json()
    assert again["duplicate"] is True and again["id"] == e["id"]
    # nhân viên nhập lại cùng ba tệp (bản ghi clip mới) rồi ghi lô lần nữa -> vẫn cùng lô (băm nội dung tệp)
    for s in sc:
        code = row(board(c, pid), s["id"])["current"]["code"]
        flow_import(c, pid, made["files"][s["id"]], f"{code}.mp4", s["id"])
    fresh = ops(c, pid)["chi_phi"]["chua_ghi"]["clip_ids"]
    assert len(fresh) == 3 and not set(fresh) & set(clip_ids)
    dup = c.post(f"/api/projects/{pid}/cost-entries", json={"tool": "kling", "clip_ids": fresh, "credits": 30}).json()
    assert dup["duplicate"] is True
    assert ops(c, pid)["chi_phi"]["cong_cu_ngoai"]["theo_cong_cu"][0]["credit"] == 30
    # lô Runway có mã hóa đơn + tiền thật; ghi lại cùng mã hóa đơn (khác hoa thường) -> trùng
    inv = c.post(f"/api/projects/{pid}/cost-entries", json={"tool": "runway", "invoice": "HD-0412", "amount": 12.5,
                                                             "currency": "USD", "takes": 5}).json()
    assert inv["duplicate"] is False
    assert c.post(f"/api/projects/{pid}/cost-entries", json={"tool": "runway", "invoice": "hd-0412 ", "amount": 12.5}).json()["duplicate"]
    # lô Hailuo có đơn giá nhập ở lô -> quy đổi
    c.post(f"/api/projects/{pid}/cost-entries", json={"tool": "hailuo", "invoice": "L2", "credits": 100, "unit_price": 0.02})
    cp = ops(c, pid)["chi_phi"]
    assert cp["cong_cu_ngoai"]["tien"] == 12.5 and cp["cong_cu_ngoai"]["quy_doi_tu_credit"] == pytest.approx(2.0)
    assert cp["cong_cu_ngoai"]["credit_chua_quy_doi"] == {"kling": 30}, "credit Kling vẫn chưa quy đổi"
    mins = ops(c, pid)["thoi_luong_giay"] / 60
    assert cp["moi_phut_mv"]["so_tien"] == pytest.approx(14.5 / mins, rel=1e-3)
    assert any("đã ghi theo lô" in x for x in cp["moi_phut_mv"]["bao_gom"])
    assert any("quy đổi theo đơn giá" in x for x in cp["moi_phut_mv"]["bao_gom"])
    assert any("giờ công" in x for x in cp["moi_phut_mv"]["khong_gom"])
    # công cụ lạ -> 400; xóa lô -> báo cáo cập nhật
    assert c.post(f"/api/projects/{pid}/cost-entries", json={"tool": "khong_co", "invoice": "x", "amount": 1}).status_code == 400
    o = c.delete(f"/api/cost-entries/{inv['id']}").json()
    assert o["chi_phi"]["cong_cu_ngoai"]["tien"] == 0


def test_unit_price_from_config(client, made, monkeypatch):
    from bokin import ops as ops_mod
    monkeypatch.setattr(ops_mod, "unit_price", lambda tool: 0.05 if tool == "kling" else None)
    cp = ops(client, made["pid"])["chi_phi"]
    assert cp["cong_cu_ngoai"]["credit_chua_quy_doi"] == {}
    assert cp["cong_cu_ngoai"]["quy_doi_tu_credit"] == pytest.approx(30 * 0.05 + 100 * 0.02)


def test_cost_entries_travel_with_bundle(client, made):
    """Đóng gói -> xóa -> mở lại: lô chi phí đi theo, báo cáo y như cũ (chạy cuối vì dùng lại cùng ID dự án)."""
    c, pid = client, made["pid"]
    before = ops(c, pid)
    z = c.get(f"/api/projects/{pid}/bundle", params={"exports": "none"}).content
    c.delete(f"/api/projects/{pid}")
    assert c.post("/api/projects/import", files={"file": ("p.bokin.zip", z, "application/zip")}).status_code == 200
    after = ops(c, pid)
    assert after["chi_phi"]["lo"] == before["chi_phi"]["lo"]
    assert after["chi_phi"]["cong_cu_ngoai"] == before["chi_phi"]["cong_cu_ngoai"]
    assert after["luot"]["ty_le_tra_sua"] == before["luot"]["ty_le_tra_sua"]
    # ghi lại lô cũ sau khi mở lại -> vẫn trùng
    e = before["chi_phi"]["lo"][0]
    assert c.post(f"/api/projects/{pid}/cost-entries", json={"tool": e["tool"], "clip_ids": e["clip_ids"],
                                                             "credits": e["credits"]}).json()["duplicate"] is True

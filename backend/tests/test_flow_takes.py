"""Google Flow thủ công: mã dự án MV###, mã take MV023_C14_imgV03_take02, nhận diện tệp nhập về,
so khung hình gợi ý cảnh, nhập + ghi mã take."""
import io
import json
import random
import subprocess
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw


@pytest.fixture(scope="module")
def fc(client):
    """Gắn router Flow vào app (main.py sẽ include_router; ở đây gắn nếu chưa có)."""
    from bokin import flow_routes
    from bokin.main import app
    if not any(getattr(r, "path", "").startswith("/api/projects/{pid}/flow/") for r in app.routes):
        app.include_router(flow_routes.router)
    return client


def data_dir(client) -> Path:
    return Path(client.get("/api/settings").json()["data_dir"])


def scene_image(seed: int, size=(1376, 768)) -> Image.Image:
    """Ảnh khác hẳn nhau giữa các cảnh: nền chuyển màu + khối màu ngẫu nhiên theo seed."""
    rnd = random.Random(seed)
    w, h = size
    c1 = tuple(rnd.randrange(256) for _ in range(3))
    c2 = tuple(rnd.randrange(256) for _ in range(3))
    img = Image.new("RGB", size)
    d = ImageDraw.Draw(img)
    for x in range(w):
        a = x / w
        d.line([(x, 0), (x, h)], fill=tuple(int(c1[k] * (1 - a) + c2[k] * a) for k in range(3)))
    for _ in range(7):
        x0, y0 = rnd.randrange(w), rnd.randrange(h)
        x1, y1 = x0 + rnd.randrange(120, 600), y0 + rnd.randrange(80, 400)
        col = tuple(rnd.randrange(256) for _ in range(3))
        (d.ellipse if rnd.random() < 0.5 else d.rectangle)([x0, y0, x1, y1], fill=col)
    return img


def new_project(c, name: str, n: int = 3) -> tuple[str, list[dict]]:
    pid = c.post("/api/projects", json={"name": name}).json()["project"]["id"]
    st = c.post(f"/api/projects/{pid}/scenes/draft", json={"count": n, "planned": 5}).json()
    return pid, st["scenes"]


def upload_image(c, pid, sid, img: Image.Image, name="anh.png", approve=True) -> dict:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    st = c.post(f"/api/projects/{pid}/scenes/{sid}/images/upload", files={"file": (name, buf.getvalue(), "image/png")}).json()
    sc = next(s for s in st["scenes"] if s["id"] == sid)
    im = max(sc["images"], key=lambda i: i["version"])
    if approve:
        c.post(f"/api/projects/{pid}/scenes/{sid}/unlock")
        c.post(f"/api/projects/{pid}/scenes/{sid}/images/{im['id']}/approve")
    return im


def project_with_images(c, name: str, n: int = 3, seed0: int = 0) -> tuple[str, list[dict], dict]:
    pid, scenes = new_project(c, name, n)
    imgs = {s["id"]: upload_image(c, pid, s["id"], scene_image(seed0 + i)) for i, s in enumerate(scenes)}
    return pid, scenes, imgs


def mp4(c, name: str) -> Path:
    out = data_dir(c) / name
    if not out.exists():
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24", "-t", "2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def flow_import(c, pid, path: Path, filename: str, sid: str, mode="video", image_id=None, take_code=None, mime="video/mp4"):
    data = {"scene_id": sid, "mode": mode}
    if image_id:
        data["image_id"] = image_id
    if take_code:
        data["take_code"] = take_code
    with open(path, "rb") as f:
        return c.post(f"/api/projects/{pid}/flow/import", files={"file": (filename, f, mime)}, data=data)


def match(c, pid, names, mode="video"):
    r = c.post(f"/api/projects/{pid}/flow/match", json={"mode": mode, "files": [{"name": n} for n in names]})
    assert r.status_code == 200, r.text
    return r.json()


def board(c, pid, mode="video"):
    return c.get(f"/api/projects/{pid}/flow-board", params={"mode": mode}).json()


def num(code: str) -> int:
    assert code.startswith("MV") and len(code) >= 5
    return int(code[2:])


# ---------------------------------------------------------------------------------------------- mã dự án

def test_project_codes_sequential_and_stable(fc):
    a, _ = new_project(fc, "Mã A", 1)
    b, _ = new_project(fc, "Mã B", 1)
    ca = board(fc, a)["project_code"]
    cb = board(fc, b, "image")["project_code"]
    assert ca != cb and num(cb) == num(ca) + 1
    assert board(fc, a, "image")["project_code"] == ca  # giữ nguyên khi mở lại
    assert fc.get(f"/api/projects/{a}").json()["project"]["settings"]["code"] == ca
    # dự án đã có mã giữ mã; dự án mới nhận số tiếp theo lớn nhất
    c, _ = new_project(fc, "Mã C", 1)
    assert num(board(fc, c)["project_code"]) == num(cb) + 1


# ---------------------------------------------------------------------------------------------- bảng + gói

def test_board_take_codes_pack_and_increment(fc):
    pid, scenes, imgs = project_with_images(fc, "Take bảng", 3, seed0=10)
    # cảnh 3: thêm cảnh 4 chưa có ảnh để xem imgV00 ở chế độ ảnh
    b = board(fc, pid)
    pc = b["project_code"]
    rows = b["rows"]
    assert [r["take_code"] for r in rows] == [f"{pc}_C0{i}_imgV01_take01" for i in (1, 2, 3)]
    assert rows[0]["suggested_filename"] == f"{pc}_C01_imgV01_take01.mp4"
    assert rows[0]["frame_filename"] == f"{pc}_C01_imgV01_take01.png" and rows[0]["take"] == 1
    bi = board(fc, pid, "image")
    assert bi["rows"][1]["take_code"] == f"{pc}_C02_imgV01_take01" and bi["rows"][1]["suggested_filename"].endswith(".png")
    # gói .zip: khung đầu đặt tên theo mã take, hướng dẫn dặn giữ nguyên tên
    z = zipfile.ZipFile(io.BytesIO(fc.get(f"/api/projects/{pid}/flow-pack", params={"mode": "video"}).content))
    frames = sorted(n for n in z.namelist() if n.startswith("frames/"))
    assert frames == [f"frames/{pc}_C0{i}_imgV01_take01.png" for i in (1, 2, 3)]
    guide = z.read("HUONG_DAN.txt").decode()
    assert pc in guide and "GIỮ NGUYÊN" in guide and f"{pc}_C01_imgV01_take01.mp4" in guide
    assert f"{pc}_C02_imgV01_take01.mp4" in z.read("chuyen_dong.csv").decode("utf-8")
    man = json.loads(z.read("manifest.json"))
    assert man["project_code"] == pc and man["scenes"][0]["take_code"] == f"{pc}_C01_imgV01_take01"
    zi = zipfile.ZipFile(io.BytesIO(fc.get(f"/api/projects/{pid}/flow-pack", params={"mode": "image"}).content))
    assert f"{pc}_C03_imgV01_take01.png" in zi.read("prompts.txt").decode() and pc in zi.read("HUONG_DAN.txt").decode()

    # nhập clip đúng mã -> ghi flow_take, take tiếp theo tăng
    sid = scenes[0]["id"]
    r = flow_import(fc, pid, mp4(fc, "takes_a.mp4"), rows[0]["suggested_filename"], sid)
    assert r.status_code == 200, r.text
    st = r.json()
    fi = st["flow_import"]
    assert fi["take_code"] == f"{pc}_C01_imgV01_take01" and fi["take"] == 1 and not fi["warnings"]
    cl = next(s for s in st["scenes"] if s["id"] == sid)["clips"][0]
    assert cl["provider"] == "google_flow" and cl["image_id"] == imgs[sid]["id"]
    assert cl["params"]["flow_take"] == {"code": fi["take_code"], "take": 1, "image_version": 1,
                                         "file_name": rows[0]["suggested_filename"], "project_code": pc, "scene_number": 1}
    assert cl["params"]["file"] == rows[0]["suggested_filename"]  # khóa cũ vẫn giữ
    b2 = board(fc, pid)
    assert b2["rows"][0]["take_code"] == f"{pc}_C01_imgV01_take02" and b2["rows"][1]["take"] == 1
    assert b2["rows"][0]["flow_takes"][0]["code"] == fi["take_code"]
    # tải lên theo từng hàng (không mã trong tên tệp, gửi take_code của hàng) -> take02
    r = flow_import(fc, pid, mp4(fc, "takes_a.mp4"), "download.mp4", sid, take_code=b2["rows"][0]["take_code"])
    assert r.json()["flow_import"]["take_code"] == f"{pc}_C01_imgV01_take02"
    # nhập lại đúng tệp take01 lần nữa -> không trùng số: thành take03 + cảnh báo
    r = flow_import(fc, pid, mp4(fc, "takes_a.mp4"), rows[0]["suggested_filename"], sid)
    fi = r.json()["flow_import"]
    assert fi["take"] == 3 and fi["warnings"]
    assert board(fc, pid)["rows"][0]["take"] == 4

    # ảnh: nhập ảnh Flow theo mã -> phiên bản ảnh mới mang flow_take, take tăng
    s2 = scenes[1]["id"]
    png = data_dir(fc) / "takes_flow.png"
    scene_image(99).save(png)
    code = bi["rows"][1]["take_code"]
    r = flow_import(fc, pid, png, code + ".png", s2, mode="image", mime="image/png")
    assert r.status_code == 200, r.text
    im = next(s for s in r.json()["scenes"] if s["id"] == s2)["images"][0]
    assert im["provider"] == "google_flow" and im["version"] == 2 and im["params"]["flow_take"]["code"] == code
    assert board(fc, pid, "image")["rows"][1]["take_code"] == f"{pc}_C02_imgV01_take02"


def test_board_image_mode_without_approved_image(fc):
    pid, scenes = new_project(fc, "Chưa có ảnh", 2)
    b = board(fc, pid, "image")
    pc = b["project_code"]
    assert b["rows"][0]["take_code"] == f"{pc}_C01_imgV00_take01"
    v = board(fc, pid, "video")
    assert v["rows"][0]["take_code"] is None and v["rows"][0]["suggested_filename"] is None


# ---------------------------------------------------------------------------------------------- nhận diện tệp

def test_match_statuses_and_old_image_import(fc):
    other, _ = new_project(fc, "Dự án khác", 1)
    other_code = board(fc, other)["project_code"]
    pid, scenes, imgs = project_with_images(fc, "Nhận diện", 3, seed0=20)
    pc = board(fc, pid)["project_code"]
    s1, s2, s3 = (s["id"] for s in scenes)
    names = [f"{pc}_C01_imgV01_take01.mp4", "C02_ban2.mp4", "download (3).mp4",
             f"{other_code}_C01_imgV01_take01.mp4", f"{pc}_C09_imgV01_take01.mp4",
             f"{pc.lower()}-c03-imgv01-take01 (1).mp4", f"{pc}_C02_imgV07_take01.mp4"]
    m = match(fc, pid, names)
    assert m["project_code"] == pc and len(m["scenes"]) == 3
    f = {x["name"]: x for x in m["files"]}
    ok = f[names[0]]
    assert ok["status"] == "ok" and ok["scene_id"] == s1 and ok["image_id"] == imgs[s1]["id"] and ok["take"] == 1
    assert ok["parts"] == {"project_code": pc, "scene_number": 1, "image_version": 1, "take": 1, "text": names[0][:-4].lower()}
    assert ok["candidates"][0]["scene_id"] == s1 and ok["candidates"][0]["image_url"]
    ren = f["C02_ban2.mp4"]
    assert ren["status"] == "khong_ro" and ren["scene_id"] == s2 and ren["image_id"] == imgs[s2]["id"] and ren["take"] == 1
    assert f["download (3).mp4"]["status"] == "khong_ro" and f["download (3).mp4"]["scene_id"] is None
    wrong = f[names[3]]
    assert wrong["status"] == "sai_du_an" and wrong["scene_id"] is None and wrong["other_project"]["name"] == "Dự án khác"
    assert f[names[4]]["status"] == "khong_khop" and f[names[4]]["scene_id"] is None
    assert f[names[5]]["status"] == "ok" and f[names[5]]["scene_id"] == s3  # chữ thường, gạch nối, hậu tố (1)
    assert f[names[6]]["status"] == "khong_khop"  # cảnh 2 không có ảnh v07
    # nhiều mã cảnh trong tên tệp không mã take -> nhiều khả năng
    amb = match(fc, pid, ["C01_C03.mp4"])["files"][0]
    assert amb["status"] == "nhieu_kha_nang" and {c["scene_id"] for c in amb["candidates"]} == {s1, s3}

    # cảnh 3 đổi sang ảnh v02 -> tệp làm từ v01 là "ảnh cũ"; nhập vẫn gắn v01 và đánh dấu cảnh cần cập nhật
    v2 = upload_image(fc, pid, s3, scene_image(77))
    assert v2["version"] == 2
    old = match(fc, pid, [f"{pc}_C03_imgV01_take01.mp4"])["files"][0]
    assert old["status"] == "anh_cu" and old["scene_id"] == s3 and old["image_id"] == imgs[s3]["id"]
    assert old["image_version"] == 1 and old["approved_image_version"] == 2
    r = flow_import(fc, pid, mp4(fc, "takes_b.mp4"), f"{pc}_C03_imgV01_take01.mp4", s3, image_id=old["image_id"],
                    take_code=old["take_code"])
    assert r.status_code == 200, r.text
    st = r.json()
    sc = next(s for s in st["scenes"] if s["id"] == s3)
    assert sc["clips"][0]["image_id"] == imgs[s3]["id"] and sc["clips"][0]["image_version"] == 1
    assert sc["data"]["needs_update"] is True and st["flow_import"]["needs_update"] is True
    assert any("cập nhật" in w for w in st["flow_import"]["warnings"])
    # bảng: take tiếp theo của cảnh 3 theo ảnh duyệt mới v02
    assert board(fc, pid)["rows"][2]["take_code"] == f"{pc}_C03_imgV02_take01"
    # mã đã nhập rồi -> báo trùng, đề xuất take mới
    dup = match(fc, pid, [f"{pc}_C03_imgV01_take01.mp4"])["files"][0]
    assert dup["duplicate"] is True and dup["take"] == 2

    # hai tệp cùng mã trong một lần kéo thả -> tệp sau được đề xuất take mới
    two = match(fc, pid, [f"{pc}_C02_imgV01_take01.mp4", f"{pc}_C02_imgV01_take01 (1).mp4", "C02_khac.mp4"])["files"]
    assert [x["take"] for x in two] == [1, 2, 3] and [x["duplicate"] for x in two] == [False, True, False]

    # sai dự án: người dựng vẫn chọn nhập -> dùng mã mới của dự án này
    r = flow_import(fc, pid, mp4(fc, "takes_b.mp4"), names[3], s1)
    assert r.json()["flow_import"]["take_code"] == f"{pc}_C01_imgV01_take01"


def test_reordered_scenes_keep_issued_codes(fc):
    pid, scenes, imgs = project_with_images(fc, "Đổi thứ tự", 3, seed0=40)
    pc = board(fc, pid)["project_code"]  # phát mã C01..C03 cho các cảnh
    s1, s2, s3 = (s["id"] for s in scenes)
    fc.post(f"/api/projects/{pid}/scenes/reorder", json={"order": [s2, s1, s3]})
    # chưa mở lại bảng: mã C01 cũ vẫn chỉ đúng cảnh s1 (nay ở vị trí 2)
    m = match(fc, pid, [f"{pc}_C01_imgV01_take01.mp4"])["files"][0]
    assert m["status"] == "ok" and m["scene_id"] == s1
    r = flow_import(fc, pid, mp4(fc, "takes_c.mp4"), f"{pc}_C01_imgV01_take01.mp4", s1)
    assert r.json()["flow_import"]["take_code"] == f"{pc}_C01_imgV01_take01"  # giữ đúng mã trong tên tệp
    # mở lại bảng sau khi đổi thứ tự: C01_imgV01 giờ đã phát cho 2 cảnh -> nhiều khả năng, so khung hình để chọn
    board(fc, pid)
    m = match(fc, pid, [f"{pc}_C01_imgV01_take02.mp4"])["files"][0]
    assert m["status"] == "nhieu_kha_nang" and {c["scene_id"] for c in m["candidates"]} == {s1, s2}


# ---------------------------------------------------------------------------------------------- so khung hình

def test_rank_frame_against_scene_images(fc):
    pid, scenes, imgs = project_with_images(fc, "So khung", 4, seed0=60)
    for target in (1, 3):
        sid = scenes[target]["id"]
        src = data_dir(fc) / imgs[sid]["url"].removeprefix("/media/")
        with Image.open(src) as im:
            w, h = im.size
            frame = im.convert("RGB").crop((int(w * 0.06), int(h * 0.04), int(w * 0.96), int(h * 0.95))).resize((640, 360))
        buf = io.BytesIO()
        frame.save(buf, "JPEG", quality=70)
        r = fc.post(f"/api/projects/{pid}/flow/rank", files={"file": ("khung.jpg", buf.getvalue(), "image/jpeg")})
        assert r.status_code == 200, r.text
        rk = r.json()["ranking"]
        assert len(rk) == 4 and rk[0]["scene_id"] == sid and rk[0]["score"] > rk[1]["score"] + 0.05
        assert rk[0]["match_image_id"] == imgs[sid]["id"] and rk[0]["image_url"] and rk[0]["code"] == f"C0{target + 1}"
    # giới hạn trong vài cảnh
    r = fc.post(f"/api/projects/{pid}/flow/rank", files={"file": ("khung.jpg", buf.getvalue(), "image/jpeg")},
                data={"scene_ids": f"{scenes[0]['id']},{scenes[3]['id']}"})
    assert [x["scene_id"] for x in r.json()["ranking"]] == [scenes[3]["id"], scenes[0]["id"]]
    # khung từ ảnh cũ v01 sau khi đã duyệt v02: tìm đúng phiên bản ảnh
    sid = scenes[2]["id"]
    upload_image(fc, pid, sid, scene_image(123))
    src = data_dir(fc) / imgs[sid]["url"].removeprefix("/media/")
    buf = io.BytesIO()
    Image.open(src).convert("RGB").resize((800, 450)).save(buf, "PNG")
    top = fc.post(f"/api/projects/{pid}/flow/rank", files={"file": ("f.png", buf.getvalue(), "image/png")}).json()["ranking"][0]
    assert top["scene_id"] == sid and top["match_image_version"] == 1 and top["match_is_approved"] is False
    # không phải ảnh -> 400
    r = fc.post(f"/api/projects/{pid}/flow/rank", files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 400

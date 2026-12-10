"""Ảnh bìa — "✨ Claude đề xuất": gọi Claude API (máy chủ giả lập tests/mock_services.py) với ảnh nền + thông tin bài,
làm sạch 3 phương án, lưu ở mục "ai" của bản ghi (không đổi thiết kế / rev), ghi chi phí, báo lỗi rõ ràng khi thiếu
khóa / bị từ chối / bị cắt / giới hạn tốc độ."""
import unicodedata

import httpx
import pytest
from test_thumbnails import NAME, create, img_bytes

from anhbia import ai as A


def claude_requests(mock_url):
    return [r["body"] for r in httpx.get(f"{mock_url}/_mock/requests").json() if r["kind"] == "anthropic"]


def test_status(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    st = client.get("/api/thumbnails/ai-status").json()
    assert st["configured"] is False and "ANTHROPIC_API_KEY" in st["status"] and st["model"] == "claude-opus-5-5"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    st = client.get("/api/thumbnails/ai-status").json()
    assert st["configured"] is True and "claude-opus-5-5" in st["status"]


def test_not_configured(client, monkeypatch, mock_url):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    t = create(client)
    n = len(claude_requests(mock_url))
    r = client.post(f"/api/thumbnails/{t['id']}/suggest", json={})
    assert r.status_code == 400 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    assert len(claude_requests(mock_url)) == n
    assert client.post("/api/thumbnails/thb_khong_co/suggest", json={}).status_code == 404


def test_suggest(client, key, mock, mock_url):
    t = create(client, content=img_bytes(3000, 1688), singer="Thúy Lan", composer="Ngô Thụy Miên")
    tid = t["id"]
    title = [[{"text": "Giọt", "style": "script"}], [{"text": "Nước", "style": "serif"}],
             [{"text": "Mắt  Ngà", "style": "script"}]]
    design = {"v": 1, "template": "mv", "side": "right", "theme": "tim",
              "fields": {"title": title, "singer": "Thúy Lan", "composer": " ", "kicker": "MV OFFICIAL", "tracks": []}}
    t = client.put(f"/api/thumbnails/{tid}", json={"design": design, "base_rev": t["rev"]}).json()
    rev = t["rev"]

    r = client.post(f"/api/thumbnails/{tid}/suggest", json={"note": "  muốn tông   ấm  "})
    assert r.status_code == 200, r.text
    out = r.json()
    res = out["result"]
    assert len(res["proposals"]) == 3 and res["image_notes"] and res["background_advice"]
    assert "no text" in res["background_prompt"]
    p0 = res["proposals"][0]
    assert p0["template"] == "mv" and p0["side"] in ("left", "right") and p0["theme"] == "tim"
    assert " ".join(w["text"] for line in p0["title_lines"] for w in line) == NAME
    assert all(w["style"] in ("script", "serif") for line in p0["title_lines"] for w in line)
    assert p0["singer"] == "Thúy Lan" and res["proposals"][1]["template"] == "mv-credit"
    assert res["proposals"][1]["composer"] == "Ngô Thụy Miên"
    assert out["input_tokens"] == 2400 and out["output_tokens"] == 1500
    assert out["cost_usd"] == pytest.approx((2400 * 4 + 1500 * 20) / 1e6, abs=1e-4)
    assert out["calls"] == 1 and out["model"] == "claude-opus-5-5" and out["note"] == "muốn tông ấm"

    # yêu cầu gửi Claude: ảnh nền thu nhỏ ≤ 1280, effort, fallback, bối cảnh có gợi ý / thiết kế / danh mục / ghi chú
    req = claude_requests(mock_url)[-1]
    assert tuple(req["image_size"]) == (1280, 720)
    assert req["effort"] == "medium" and "server-side-fallback" in (req["beta"] or "") and req["fallbacks"] == "default"
    assert "Nhạc Trịnh Tân Thời" in req["system"]
    ctx = req["context"]
    assert ctx["goi_y_san"] == {"title": NAME, "singer": "Thúy Lan", "composer": "Ngô Thụy Miên"}
    assert "du_an" not in ctx and ctx["ten_anh_bia"] == NAME
    # chữ nhân viên đã gõ trong khung sửa: tên bài ghép từ các dòng, bỏ mục trống (nhạc sĩ chỉ có khoảng trắng)
    assert ctx["thiet_ke_hien_tai"] == {"mau": "mv", "chu_ben": "right", "tong": "tim", "ten_bai": NAME,
                                        "ca_si": "Thúy Lan", "dong_nho": "MV OFFICIAL", "so_bai_trong_danh_sach": 0}
    assert ctx["ghi_chu_cua_nhan_vien"] == "muốn tông ấm"
    assert ctx["danh_muc"]["bai_hat"] and ctx["danh_muc"]["ca_si"]

    # lưu ở bản ghi, KHÔNG đổi thiết kế / rev (không đụng bản nhân viên đang sửa)
    t = client.get(f"/api/thumbnails/{tid}").json()
    assert t["rev"] == rev and t["design"]["theme"] == "tim"
    assert t["ai"]["last"]["result"] == res and t["ai"]["calls"] == 1 and t["ai"]["cost_usd"] == out["cost_usd"]
    out2 = client.post(f"/api/thumbnails/{tid}/suggest").json()
    assert out2["calls"] == 2 and out2["total_cost_usd"] == pytest.approx(2 * out["cost_usd"], abs=1e-4)


def test_suggest_new_style_fields(client, key, mock, mock_url):
    """Phương án có thêm: font dòng nhỏ, giãn dòng, họa tiết, dòng nhỏ dưới tên ca sĩ; nền vẽ sẵn chỉ khi đã tách nền."""
    t = create(client)
    res = client.post(f"/api/thumbnails/{t['id']}/suggest").json()["result"]
    p0, p1, p2 = res["proposals"]
    assert (p0["caps_font"], p0["line_gap"], p0["ornament"], p0["kicker_below"]) == ("cormorant-sc", 1.0, "none", False)
    assert p1["ornament"] == "star" and p1["kicker_below"] is True
    assert p2["background_scene"] == ""  # chưa tách nền: máy chủ bỏ nền vẽ sẵn Claude "lỡ" chọn
    req = claude_requests(mock_url)[-1]
    assert "THEO NGHĨA" in req["system"] and "Một Cõi | Đi Về" in req["system"] and "Thủy Tinh" in req["system"] and req["n_images"] == 1


def test_review(client, key, mock, mock_url):
    """Lượt xem lại: Claude nhìn ảnh nền + 3 bản vẽ thử + cảnh báo tự động, trả 3 phương án đã chỉnh."""
    import base64
    t = create(client, singer="Ngọc Miên")
    props = client.post(f"/api/thumbnails/{t['id']}/suggest").json()["result"]["proposals"]
    shot = "data:image/jpeg;base64," + base64.b64encode(img_bytes(1280, 720)).decode()
    body = {"note": "đẹp hơn", "review": {"images": [shot] * 3, "proposals": props,
                                          "issues": [["Hai dòng tên bài chồng lên nhau"], [], []]}}
    out = client.post(f"/api/thumbnails/{t['id']}/suggest", json=body).json()
    res = out["result"]
    assert res["reviewed"] is True and len(res["proposals"]) == 3
    assert res["proposals"][0]["label"].endswith("(đã chỉnh)") and res["proposals"][0]["line_gap"] == 1.4
    req = claude_requests(mock_url)[-1]
    assert req["n_images"] == 4 and req["ask"].startswith("Ảnh 1 là ảnh nền gốc")
    assert len(req["context"]["phuong_an_truoc"]) == 3
    assert req["context"]["canh_bao_tu_dong"] == [["Hai dòng tên bài chồng lên nhau"], [], []]
    assert out["calls"] == 2
    # dữ liệu xem lại sai: báo lỗi, không gọi Claude
    n = len(claude_requests(mock_url))
    for bad in ({"images": [shot], "proposals": props}, {"images": ["không phải ảnh"], "proposals": props[:1]},
                {"images": [], "proposals": []}):
        r = client.post(f"/api/thumbnails/{t['id']}/suggest", json={"review": bad})
        assert r.status_code == 400, r.text
    assert len(claude_requests(mock_url)) == n
    # chạy nền cũng nhận lượt xem lại
    j = client.post(f"/api/thumbnails/{t['id']}/suggest-jobs", json=body).json()
    assert j["status"] in ("queued", "running", "done")


def test_suggest_without_hints(client, key, mock, mock_url):
    # không có gợi ý, không có thiết kế: Claude vẫn nhận tên ảnh bìa; bối cảnh không có mục rỗng
    t = create(client, name=None, filename="mua_chieu.jpg")
    assert client.post(f"/api/thumbnails/{t['id']}/suggest").status_code == 200
    ctx = claude_requests(mock_url)[-1]["context"]
    assert ctx["ten_anh_bia"] == "Mua chieu" and "goi_y_san" not in ctx and "thiet_ke_hien_tai" not in ctx
    assert "ghi_chu_cua_nhan_vien" not in ctx


@pytest.mark.parametrize("mode,msg", [
    ("refusal", "từ chối"), ("max_tokens", "bị cắt"), ("bad_json", "không đọc được"),
    ("empty", "không trả về phương án"), ("rate_limit", "giới hạn tốc độ"),
])
def test_errors(client, key, mock, mode, msg):
    t = create(client)
    mock(anthropic_mode=mode)
    r = client.post(f"/api/thumbnails/{t['id']}/suggest", json={})
    assert r.status_code == 400 and msg in r.json()["detail"], r.text
    assert client.get(f"/api/thumbnails/{t['id']}").json()["ai"] == {}


def test_clean_proposal():
    raw = {"title_lines": [[{"text": "  Giọt ", "style": "script"}, {"text": "", "style": "serif"}], [],
                           [{"text": "Nước  Mắt", "style": "bold"}]] + [[{"text": "A", "style": "serif"}]] * 5,
           "template": "poster", "side": "center", "theme": "cam", "serif_font": "comic", "script_font": "pinyon",
           "text_scale": 9, "glow": -1, "shade": "x", "label": "", "kicker": "MV  OFFICIAL", "sparkle": False}
    p = A.clean_proposal(raw)
    assert [[w["text"] for w in line] for line in p["title_lines"]][:2] == [["Giọt"], ["Nước Mắt"]]
    assert len(p["title_lines"]) == 4 and p["title_lines"][1][0]["style"] == "serif"
    assert (p["template"], p["side"], p["theme"], p["serif_font"], p["script_font"]) == \
           ("mv", "right", "tim", "playfair", "pinyon")
    assert (p["text_scale"], p["glow"], p["shade"]) == (1.2, 0.5, 0.25)
    assert p["label"] == "Phương án" and p["kicker"] == "MV OFFICIAL" and p["sparkle"] is False and p["swash"] is True
    # NFD (bàn phím Mac) -> NFC
    nfd = "Mưa Chiều"
    q = A.clean_proposal({"title_lines": [[{"text": unicodedata.normalize("NFD", nfd), "style": "serif"}]]})
    assert q["title_lines"][0][0]["text"] == unicodedata.normalize("NFC", nfd)
    assert A.clean_proposal({"title_lines": [[{"text": " ", "style": "serif"}]]}) is None


def test_key_entered_in_app(client, monkeypatch, mock, mock_url):
    """Bản exe: quản trị nhập khóa trong app (lưu ở data_dir), không bao giờ trả lại khóa; biến môi trường được ưu tiên."""
    from test_thumbnails import data_dir
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = client.put("/api/thumbnails/ai-key", json={"key": "abc"})
    assert r.status_code == 400 and "sk-ant-" in r.json()["detail"]
    r = client.put("/api/thumbnails/ai-key", json={"key": "  sk-ant-tu-app  "})
    st = r.json()
    assert r.status_code == 200 and st["configured"] is True and st["key_source"] == "file" and "sk-ant" not in r.text
    p = data_dir(client) / "claude_api_key.txt"
    assert p.read_text() == "sk-ant-tu-app" and (p.stat().st_mode & 0o077) == 0
    assert "sk-ant" not in client.get("/api/thumbnails/ai-status").text
    t = create(client)
    assert client.post(f"/api/thumbnails/{t['id']}/suggest", json={}).status_code == 200
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-env")
    assert client.get("/api/thumbnails/ai-status").json()["key_source"] == "env"
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    st = client.put("/api/thumbnails/ai-key", json={"key": ""}).json()
    assert st["configured"] is False and not p.exists()


def test_mau_tham_khao(client, key, mock, mock_url):
    """Mẫu tham khảo: vài ảnh bìa nhiều lượt xem của kênh tương tự, chọn hợp bài (mùa, hình ảnh), gửi kèm bối cảnh
    và ghi ở kết quả để nhân viên mở được video gốc."""
    t = create(client, name="Xuân Này Con Không Về", singer="Thúy Lan")
    out = client.post(f"/api/thumbnails/{t['id']}/suggest").json()
    ctx = claude_requests(mock_url)[-1]["context"]
    refs = ctx["mau_tham_khao"]
    assert 3 <= len(refs) <= 6
    assert all(r["kenh"] and r["luot_xem"] and r["chu_tieu_de"] for r in refs)
    assert "xuân" in refs[0]["chu_tieu_de"].lower()                  # bài Xuân → mẫu Xuân đứng đầu
    assert max(sum(r["kenh"] == k for r in refs) for k in {r["kenh"] for r in refs}) <= 2
    assert "mau_tham_khao" in claude_requests(mock_url)[-1]["system"]
    credits = out["result"]["refs"]
    assert len(credits) == len(refs) and all(c["video"] and c["views"] > 0 and c["channel"] for c in credits)


def test_chon_mau_theo_bai():
    from anhbia import refs as R
    assert len(R.REFS) >= 100 and all(r["lines"] and r["theme"] in A.THEMES for r in R.REFS)
    assert R.tags("Hai Mùa Noel")[0] == {"noel"} and R.tags("Ngày Xuân Tái Ngộ")[0] == {"xuan"}
    assert "tet" in R.tags("Tết này con sẽ về")[0] and R.tags("Thu Hát Cho Người")[0] == {"thu"}
    assert R.tags("Thương Nhớ")[0] == set()                            # "thu" không khớp nhầm trong từ khác
    dong = R.pick("Đêm Đông")
    assert {"dong", "noel"} & dong[0]["_season"]
    assert not any({"tet", "noel"} & r["_season"] for r in R.pick("Một Cõi Đi Về"))   # bài không mùa: không lấy mẫu Tết
    assert all(r["kind"] != "single" for r in R.pick("Tình Ca Xưa", album=True)[:3])
    assert all(any(x["style"] != "sans" for x in r["lines"]) for r in R.pick("Cát Bụi")[:4])


def test_qua_4_dong_khong_mat_chu():
    p = {"title_lines": [[{"text": w, "style": "script"}] for w in "Xuân Này Con Không Về".split()]}
    lines = A.clean_proposal(p)["title_lines"]
    assert len(lines) == 4 and " ".join(w["text"] for l in lines for w in l) == "Xuân Này Con Không Về"


def test_hieu_ung_va_dong_nhan_mau():
    base = {"title_lines": [[{"text": "Xuân Này", "style": "script"}], [{"text": "Con", "style": "serif"}],
                            [{"text": "Không Về", "style": "serif"}]], "theme": "kim"}
    p = A.clean_proposal({**base, "drop_shadow": 0.5, "outline": 7, "accent_line": 2, "accent_theme": "do", "tagline": "BOLERO XƯA"})
    assert p["drop_shadow"] == 0.5 and p["outline"] == 1.0 and p["tagline"] == "BOLERO XƯA"
    assert p["accent_line"] == 2 and p["accent_theme"] == "do"
    # dòng không có thật / tông trùng tông chung / tông lạ: không nhấn
    for bad in ({"accent_line": 5, "accent_theme": "do"}, {"accent_line": 1, "accent_theme": "kim"},
                {"accent_line": 0, "accent_theme": "cam"}, {"accent_line": "x"}, {}):
        q = A.clean_proposal({**base, **bad})
        assert q["accent_line"] == -1 and q["accent_theme"] == "kim"
    assert A.clean_proposal(base)["drop_shadow"] == 0 and A.clean_proposal(base)["outline"] == 0
    # tông / font mới hợp lệ
    q = A.clean_proposal({**base, "theme": "vangdam", "serif_font": "spectral-sc", "script_font": "pacifico", "caps_font": "oswald"})
    assert (q["theme"], q["serif_font"], q["script_font"], q["caps_font"]) == ("vangdam", "spectral-sc", "pacifico", "oswald")
    # schema đòi đủ trường mới
    req = A.SCHEMA["properties"]["proposals"]["items"]["required"]
    assert {"drop_shadow", "outline", "accent_line", "accent_theme", "tagline"} <= set(req)


def test_thu_vien_mo_rong():
    from anhbia import refs as R
    assert len(R.REFS) >= 400 and len({r["ch"] for r in R.REFS}) >= 100
    assert len({r["id"] for r in R.REFS}) == len(R.REFS)
    some = [r for r in R.REFS if r.get("effects")]
    assert len(some) >= 200
    out = R.for_claude(some[:3])
    assert all("hieu_ung" in o for o in out)

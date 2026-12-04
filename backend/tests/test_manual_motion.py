"""App tập trung kịch bản / cảnh / nhân vật / ảnh; chuyển động (ảnh -> video, hát nhép) do nhân viên tự làm:
tắt tạo video trong app, gói làm chuyển động (khung đầu + đoạn nhạc / giọng đúng mốc + chỉ dẫn), nhập clip theo công cụ
(ghi lượt hát nhép thủ công), bộ Premiere có ảnh gốc + chỉ dẫn để thay ảnh tĩnh bằng clip tự làm."""
import csv
import io
import json
import subprocess
import uuid
import wave
import zipfile
from pathlib import Path

import pytest

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


def data_dir(client):
    return Path(client.get("/api/settings").json()["data_dir"])


@pytest.fixture(scope="module")
def fc(client):
    from bokin import flow_routes
    from bokin.main import app
    if not any(getattr(r, "path", "").startswith("/api/projects/{pid}/flow/") for r in app.routes):
        app.include_router(flow_routes.router)
    return client


@pytest.fixture
def video_off(monkeypatch):
    from bokin.config import get_settings
    monkeypatch.setitem(get_settings().data.setdefault("video", {}), "app_generation", False)


@pytest.fixture(scope="module")
def singer(fc):
    """Bài thử 31 s có stem giọng đã khớp: cảnh hát (hát nhép) + cảnh dạo, mọi cảnh đã duyệt ảnh."""
    c = fc
    pid = c.post("/api/projects", json={"name": "Tự làm chuyển động", "brief": {"idea": "ca sĩ hát", "mv_type": "Một ca sĩ hát nhép"}}
                 ).json()["project"]["id"]
    lt = SAMPLES / "lipsync_test"
    with open(lt / "mix.mp3", "rb") as f:
        c.post(f"/api/projects/{pid}/audio", files={"file": ("mix.mp3", f, "audio/mpeg")})
    c.put(f"/api/projects/{pid}/lyrics", json={"raw": (lt / "lyrics.lrc").read_text()})
    with open(lt / "vocal.wav", "rb") as f:
        c.post(f"/api/projects/{pid}/audio/vocal", files={"file": ("vocal.wav", f, "audio/wav")})
    assert c.post(f"/api/projects/{pid}/audio/vocal/check").json()["project"]["audio"]["vocal_check"]["ok"]
    c.post(f"/api/projects/{pid}/audio/voice")
    c.post(f"/api/projects/{pid}/lyrics/snap-voice")
    st = c.post(f"/api/projects/{pid}/scenes/segment", json={"count": 4}).json()
    for s in st["scenes"]:
        c.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(c, pid)
    st = c.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        c.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    # cảnh hát -> hát nhép (như chế độ ca sĩ); cảnh dạo giữ chuyển động thường
    for s in st["scenes"]:
        if s["data"].get("section") != "dao":
            c.patch(f"/api/projects/{pid}/scenes/{s['id']}", json={"data": {"lipsync": True}})
    st = c.get(f"/api/projects/{pid}").json()
    hat = [s for s in st["scenes"] if s["data"].get("lipsync")]
    dao = [s for s in st["scenes"] if not s["data"].get("lipsync")]
    assert hat and dao, [s["data"].get("section") for s in st["scenes"]]
    return pid, st


def wav_info(data: bytes) -> tuple[int, int, float]:
    with wave.open(io.BytesIO(data)) as w:
        return w.getnchannels(), w.getframerate(), w.getnframes() / w.getframerate()


def test_default_config_turns_app_video_off():
    from bokin.config import DEFAULTS
    assert DEFAULTS["video"]["app_generation"] is False


def test_app_video_off_blocks_generation(fc, singer, video_off):
    pid, st = singer
    s = fc.get("/api/settings").json()
    assert s["video_generation"] is False
    vids = s["providers"]["video"]
    assert vids and all(p.get("manual") for p in vids) and any(p["default"] for p in vids)
    sid = st["scenes"][0]["id"]
    for prov in ("sketch", "ken_burns", "elevenlabs"):
        r = fc.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": prov, "variants": 1,
                                                                  "idempotency_key": key()})
        assert r.status_code == 400 and "App không tự tạo video" in r.json()["detail"], (prov, r.text)
    assert not fc.get(f"/api/projects/{pid}/jobs", params={"active": True}).json()
    # ảnh vẫn tạo bình thường
    r = fc.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    assert r.status_code == 200, r.text
    wait_jobs(fc, pid)


def test_app_video_on_by_config(fc):
    s = fc.get("/api/settings").json()
    assert s["video_generation"] is True  # conftest bật lại cho các bài thử tạo video
    assert any(not p.get("manual") for p in s["providers"]["video"])


def test_motion_pack_contents(fc, singer, video_off):
    pid, st = singer
    st = fc.get(f"/api/projects/{pid}").json()
    scenes = [s for s in st["scenes"] if s.get("approved_image_id")]
    r = fc.get(f"/api/projects/{pid}/flow-pack", params={"mode": "video"})
    assert r.status_code == 200, r.text
    assert "lam_chuyen_dong.zip" in r.headers.get("content-disposition", "")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"HUONG_DAN.txt", "chuyen_dong.csv", "prompts.txt", "manifest.json"} <= names
    man = json.loads(z.read("manifest.json"))
    assert man["mode"] == "video" and len(man["scenes"]) == len(scenes)
    by_id = {s["id"]: s for s in scenes}
    for m in man["scenes"]:
        s = by_id[m["scene_id"]]
        assert m["start"] == s["start"] and m["end"] == s["end"]
        assert m["frames"] == round((s["end"] - s["start"]) * 24) and m["frame_start"] == round(s["start"] * 24)
        ch, sr, dur = wav_info(z.read(m["audio_mix"]))
        assert ch == 2 and sr == 48000 and abs(dur - (s["end"] - s["start"])) < 0.03
        if s["data"].get("lipsync"):
            assert m["lipsync"] and m["audio_vocal"].endswith("_giong.wav")
            ch, sr, dur = wav_info(z.read(m["audio_vocal"]))
            assert ch == 1 and sr == 48000 and abs(dur - (s["end"] - s["start"])) < 0.03
        else:
            assert not m["lipsync"] and m["audio_vocal"] is None
        assert f"frames/{m['take_code']}.png" in names
    rows = list(csv.DictReader(io.StringIO(z.read("chuyen_dong.csv").decode("utf-8-sig"))))
    assert len(rows) == len(scenes)
    for col in ("ma_canh", "ten_tep_tai_ve", "bat_dau_giay", "can_giay", "so_khung", "hat_nhep", "audio_hat_nhep",
                "chu_the", "moi_truong", "may_quay", "prompt_tieng_anh", "loi_hat"):
        assert col in rows[0], col
    lip_rows = [x for x in rows if x["hat_nhep"] == "co"]
    assert lip_rows and all(x["audio_hat_nhep"].endswith("_giong.wav") for x in lip_rows)
    guide = z.read("HUONG_DAN.txt").decode()
    for w in ("Kling", "Runway", "Nhập clip đã làm", "Premiere", "hát nhép", "GIỮ NGUYÊN"):
        assert w in guide, w
    # đoạn audio từng cảnh tải riêng được
    hat = next(s for s in scenes if s["data"].get("lipsync"))
    r = fc.get(f"/api/projects/{pid}/scenes/{hat['id']}/audio-slice", params={"source": "vocal"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and "_giong.wav" in r.headers["content-disposition"]
    assert wav_info(r.content)[0] == 1
    assert fc.get(f"/api/projects/{pid}/scenes/{hat['id']}/audio-slice", params={"source": "x"}).status_code == 400


def test_import_by_tool_records_manual_lipsync(fc, singer, video_off):
    pid, st = singer
    st = fc.get(f"/api/projects/{pid}").json()
    hat = next(s for s in st["scenes"] if s["data"].get("lipsync"))
    dao = next(s for s in st["scenes"] if not s["data"].get("lipsync"))
    b = fc.get(f"/api/projects/{pid}/flow-board", params={"mode": "video"}).json()
    row = next(r for r in b["rows"] if r["scene_id"] == hat["id"])
    assert row["lipsync"] and row["audio_vocal"] and row["frames"] > 0
    mp4 = data_dir(fc) / "tu_lam.mp4"
    dur = hat["end"] - hat["start"]
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=1280x720:rate=24", "-t", f"{dur + 0.5:.2f}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4)], check=True)

    def imp(sid, name, **data):
        with open(mp4, "rb") as f:
            return fc.post(f"/api/projects/{pid}/flow/import", files={"file": (name, f, "video/mp4")},
                           data={"scene_id": sid, "mode": "video", **data})

    r = imp(hat["id"], row["suggested_filename"], tool="kling")
    assert r.status_code == 200, r.text
    fi = r.json()["flow_import"]
    assert fi["take_code"] == row["take_code"]
    cl = next(s for s in r.json()["scenes"] if s["id"] == hat["id"])["clips"][0]
    assert cl["provider"] == "kling" and cl["source"] == "ai" and cl["image_id"] == hat["approved_image_id"]
    lt = cl["params"]["lipsync_take"]
    assert cl["params"]["lipsync"] is True and lt["manual"] is True and lt["tool"] == "kling"
    assert lt["audio"] == {"source": "vocal", "start": hat["start"], "end": hat["end"]}
    assert lt["frames"]["start"] == round(hat["start"] * 24) and lt["frames"]["fps"] == 24
    assert cl["params"]["made_with"] == "kling"
    # cảnh dạo dựng tay: không phải AI, không hát nhép
    r = imp(dao["id"], "canh_dao.mp4", tool="dung_tay")
    assert r.status_code == 200, r.text
    cd = next(s for s in r.json()["scenes"] if s["id"] == dao["id"])["clips"][0]
    assert cd["provider"] == "dung_tay" and cd["source"] == "upload" and not cd["params"].get("lipsync")
    # bỏ chọn hát nhép cho cảnh hát (vd. cảnh ca sĩ quay lưng)
    r = imp(hat["id"], "khong_hat.mp4", tool="runway", lipsync="false")
    c2 = next(c for c in next(s for s in r.json()["scenes"] if s["id"] == hat["id"])["clips"] if c["provider"] == "runway")
    assert not c2["params"].get("lipsync")
    assert imp(hat["id"], "x.mp4", tool="photoshop").status_code == 400
    # duyệt clip hát nhép tự làm -> bản xuất phát 1x từ đầu cảnh, tính là hát nhép AI
    fc.post(f"/api/projects/{pid}/scenes/{hat['id']}/clips/approve", json={"clip_id": cl["id"]})
    plan = fc.get(f"/api/projects/{pid}/export/plan", params={"kind": "final"}).json()
    seg = next(x for x in plan["snapshot"] if x["scene_id"] == hat["id"])
    assert seg.get("lipsync") is not None and seg["lipsync"]["take"] == lt["take"], seg


def test_premiere_kit_has_original_images_and_notes(fc, singer, video_off):
    pid, st = singer
    st = fc.get(f"/api/projects/{pid}").json()
    r = fc.post(f"/api/projects/{pid}/export", json={"kind": "premiere", "idempotency_key": key()})
    assert r.status_code == 200, r.text
    wait_jobs(fc, pid)
    ex = next(e for e in fc.get(f"/api/projects/{pid}").json()["exports"] if e["kind"] == "premiere")
    z = zipfile.ZipFile(data_dir(fc) / ex["path"])
    names = z.namelist()
    root = names[0].split("/")[0]
    origs = [n for n in names if n.startswith(f"{root}/anh_goc/")]
    assert len(origs) == len([s for s in st["scenes"] if s.get("approved_image_id")])
    rows = list(csv.DictReader(io.StringIO(z.read(f"{root}/chuyen_dong.csv").decode("utf-8-sig"))))
    assert len(rows) == len(st["scenes"])
    assert {x["anh_goc"] for x in rows if x["anh_goc"]} == {n[len(root) + 1:] for n in origs}
    assert any(x["hat_nhep"] == "co" for x in rows) and all(x["bat_dau_tc"].count(":") == 3 for x in rows)
    assert any(x["da_co_clip"] == "co" for x in rows)  # cảnh hát đã có clip tự làm ở bài trước
    guide = z.read(f"{root}/HUONG_DAN.txt").decode()
    assert "anh_goc" in guide and "Replace" in guide
    assert f"{root}/timeline_premiere.xml" in names

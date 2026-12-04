"""Nghiệm thu thí điểm chế độ "Một ca sĩ hát nhép" trên app đang chạy (qua HTTP API), ghi báo cáo JSON.

Luồng đúng như người dựng BOKIN làm:
  nhập bản thu (+ stem giọng nếu có) -> kiểm tra stem khớp bản phối -> phân tích giọng thật -> mốc câu bám giọng
  -> ảnh ca sĩ (khóa cấp dự án) -> chia cảnh theo câu hát + nhạc dạo -> phương án cảnh -> ảnh mọi cảnh -> xuất nháp
  -> cảnh hát: hát nhép theo đúng đoạn audio trên timeline; cảnh dạo: chuyển động không hát
  -> phân tích khẩu hình từng câu (dịch khung nếu lệch đều) -> xuất MP4 1080p24 + bộ Premiere
  -> đo lệch đầu/giữa/cuối trên bản xuất -> kiểm tra ffprobe, âm thanh gốc, XML -> số liệu thí điểm.

Ví dụ (bài thử 31 s có stem giọng):
  python tools/pilot_singer.py --base http://127.0.0.1:8010 --song lipsync_test --image local_sd
Bài dài (chỉ có bản phối):
  python tools/pilot_singer.py --base http://127.0.0.1:8010 --song que_nha_4phut --image local_sd
Bài thật của BOKIN + ảnh thật ca sĩ + hát nhép AI (khi đã có quyền):
  python tools/pilot_singer.py --mix bai.wav --lrc bai.lrc --stem giong.wav --title "Tên bài" \
      --singer-photos ca_si_1.jpg ca_si_2.jpg --image gemini --lip elevenlabs
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
REPORT: dict = {"steps": [], "started": time.strftime("%Y-%m-%d %H:%M:%S")}
B = ""
C: httpx.Client | None = None

SONGS = {
    "lipsync_test": {"mix": "lipsync_test/mix.mp3", "lrc": "lipsync_test/lyrics.lrc", "stem": "lipsync_test/vocal.wav",
                     "title": "Bên Hiên Mẹ Chờ (bài thử hát nhép)"},
    "bolero_tron": {"mix": "bolero_tron/mix.mp3", "lrc": "bolero_tron/lyrics.lrc", "stem": "bolero_tron/vocal.wav",
                    "title": "Mẹ Ơi Con Về Rồi"},
    "que_nha_4phut": {"mix": "que_nha_4phut.mp3", "lrc": "que_nha_4phut.lrc", "stem": None, "title": "Quê Nhà"},
    "me_oi_con_ve_57s": {"mix": "me_oi_con_ve_57s.mp3", "lrc": "me_oi_con_ve_57s.lrc", "stem": None, "title": "Mẹ Ơi Con Về"},
}
SINGER_PROMPTS = [
    "close-up portrait photo of a Vietnamese female bolero singer about 35, oval face, long black hair, soft smile, "
    "wearing an elegant red ao dai, looking at camera, mouth slightly open singing, studio stage light, plain dark background",
    "medium close-up photo of the same Vietnamese female bolero singer about 35, long black hair, red ao dai, "
    "three-quarter view, singing into a vintage microphone, warm stage light",
]


def key() -> str:
    return uuid.uuid4().hex


def api(method: str, path: str, **kw):
    for i in range(30):  # web khởi động lại (worker vẫn chạy) -> chờ rồi gửi lại; tệp tải lên phải tua về đầu
        try:
            r = C.request(method, path, **kw)  # type: ignore[union-attr]
            break
        except httpx.ConnectError:
            for f in (kw.get("files") or {}).values():
                f[1].seek(0)
            time.sleep(2)
    else:
        raise RuntimeError(f"Không kết nối được {B}")
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} -> {r.status_code} {r.text[:400]}")
    return r.json()


def step(name: str, t0: float, **extra):
    d = {"buoc": name, "giay": round(time.time() - t0, 1), **extra}
    REPORT["steps"].append(d)
    print(f"[{d['giay']:7.1f}s] {name} {json.dumps(extra, ensure_ascii=False)[:400]}", flush=True)


def wait(job_ids: list[str], timeout: float = 14400) -> list[dict]:
    end = time.time() + timeout
    while time.time() < end:
        jobs = [api("GET", f"/api/jobs/{j}") for j in job_ids]
        if all(j["status"] in ("succeeded", "failed", "cancelled", "unknown") for j in jobs):
            bad = [j for j in jobs if j["status"] != "succeeded"]
            if bad:
                print("  ! lỗi:", [(b["kind"], b["status"], b.get("error")) for b in bad], flush=True)
            return jobs
        time.sleep(2)
    raise TimeoutError(job_ids)


def state(pid):
    return api("GET", f"/api/projects/{pid}")


def ffprobe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries",
                          "stream=codec_type,codec_name,width,height,r_frame_rate,nb_read_frames,duration,sample_rate,channels"
                          ":format=duration", "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def main():
    global B
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8010")
    ap.add_argument("--song", choices=list(SONGS), default="lipsync_test")
    ap.add_argument("--mix", help="bài thật: tệp bản phối (thay cho --song)")
    ap.add_argument("--lrc", help="bài thật: lời .lrc/.txt (chỉ để hiển thị, mốc câu bám giọng thật)")
    ap.add_argument("--stem", help="bài thật: stem giọng ca sĩ (tùy chọn, chỉ dùng khi khớp bản phối)")
    ap.add_argument("--title", default="Bài thử", help="bài thật: tên bài")
    ap.add_argument("--singer-photos", nargs="+", help="ảnh thật của ca sĩ (thay cho ảnh tạo bằng AI cục bộ)")
    ap.add_argument("--budget-usd", type=float, help="ngân sách tiền API của dự án (cần tài khoản quản trị); vượt thì app từ chối")
    ap.add_argument("--budget-flow", type=float, help="ngân sách credit Flow của dự án")
    ap.add_argument("--script", default="template")
    ap.add_argument("--image", default="local_sd")
    ap.add_argument("--lip", default="lipsync_test", help="dịch vụ hát nhép cho cảnh hát")
    ap.add_argument("--broll", default="local_motion", help="dịch vụ chuyển động cho cảnh nhạc dạo")
    ap.add_argument("--clips-dir", help="app tắt tạo video: thư mục clip nhân viên đã làm (tên tệp = mã lượt trong gói)")
    ap.add_argument("--clip-tool", default="flow", help="công cụ đã dùng cho các clip trong --clips-dir (flow, kling, runway…)")
    ap.add_argument("--ref-server", default="http://127.0.0.1:8082")
    ap.add_argument("--scenes", type=int, default=0, help="số cảnh (0 = tự gợi ý)")
    ap.add_argument("--max-lip", type=float, default=8.0, help="cảnh hát dài hơn -> tách ở điểm nghỉ (giới hạn model hát nhép)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--user", default="thi_diem")
    ap.add_argument("--password-env", default="BOKIN_PILOT_PASSWORD", help="mật khẩu đọc từ biến môi trường")
    a = ap.parse_args()
    global C
    B = a.base.rstrip("/")
    C = httpx.Client(base_url=B, timeout=900)
    me = api("GET", "/api/auth/me")
    if me.get("auth"):
        import os
        pw = os.environ.get(a.password_env) or ""
        if me.get("needs_setup"):
            api("POST", "/api/auth/setup", json={"username": a.user, "password": pw, "display_name": "Người dựng thí điểm"})
        else:
            api("POST", "/api/auth/login", json={"username": a.user, "password": pw})
    if a.mix:  # bài thật của BOKIN: đường dẫn tuyệt đối
        if not a.lrc:
            ap.error("--mix cần kèm --lrc")
        song = {"mix": str(Path(a.mix).resolve()), "lrc": str(Path(a.lrc).resolve()),
                "stem": str(Path(a.stem).resolve()) if a.stem else None, "title": a.title}
        a.song = Path(a.mix).stem
    else:
        song = SONGS[a.song]
    out = Path(a.out or ROOT / "docs" / "nghiem_thu" / f"thi_diem_hat_nhep_{a.song}.json")
    REPORT.update(song=a.song, providers={"script": a.script, "image": a.image, "lip": a.lip, "broll": a.broll})
    T = time.time()
    S = ROOT / "samples"

    # 1) dự án + bản thu + lời + stem giọng
    st = api("POST", "/api/projects", json={"name": f"{song['title']} — thí điểm hát nhép", "brief": {
        "title": song["title"], "idea": "Ca sĩ bolero hát về người mẹ ở quê chờ con", "genre": "Bolero",
        "mv_type": "Một ca sĩ hát nhép", "setting": "Sân khấu ấm + hiên nhà quê, ngõ trúc, ruộng lúa",
        "region": "Nam Bộ (miền Tây)", "era": "Hiện đại (2020s)", "visual_style": "Điện ảnh chân thực, màu phim ấm"}})
    pid = st["project"]["id"]
    REPORT["project_id"] = pid
    if a.budget_usd is not None or a.budget_flow is not None:
        bud = {k: v for k, v in (("budget", a.budget_usd), ("budget_flow_credits", a.budget_flow)) if v is not None}
        api("PATCH", f"/api/projects/{pid}", json={"settings": bud})
        REPORT["ngan_sach"] = bud
    with open(S / song["mix"], "rb") as f:
        st = api("POST", f"/api/projects/{pid}/audio", files={"file": (Path(song["mix"]).name, f, "audio/mpeg")})
    api("PUT", f"/api/projects/{pid}/lyrics", json={"raw": (S / song["lrc"]).read_text(encoding="utf-8")})
    assert st["project"]["settings"]["mode"] == "singer"
    REPORT["audio_duration"] = st["project"]["audio"]["duration"]
    step("Tạo dự án (mặc định 'Một ca sĩ hát nhép') + nhập bản thu + lời", T, duration=REPORT["audio_duration"])

    t = time.time()
    if song["stem"]:
        with open(S / song["stem"], "rb") as f:
            api("POST", f"/api/projects/{pid}/audio/vocal", files={"file": (Path(song["stem"]).name, f, "audio/wav")})
        chk = api("POST", f"/api/projects/{pid}/audio/vocal/check")["project"]["audio"]["vocal_check"]
        if not chk["ok"]:
            chk = api("POST", f"/api/projects/{pid}/audio/vocal/fix")["project"]["audio"]["vocal_check"]
        step("Kiểm tra stem giọng khớp bản phối", t, ok=chk["ok"], lech_ms=chk["offset_ms"],
             chenh_do_dai=chk["duration_diff"], tuong_quan=chk["correlation"])
        REPORT["vocal_check"] = chk
    t = time.time()
    v = api("POST", f"/api/projects/{pid}/audio/voice")["project"]["audio"]["voice"]
    st = api("POST", f"/api/projects/{pid}/lyrics/snap-voice")
    lines = st["project"]["lyrics"]["lines"]
    step("Phân tích giọng thật + mốc câu bám giọng", t, nguon=v["source"], tin_cay=v["confidence"],
         het_dao_dau=v["intro_end"], chu_ngan=len(v["sustains"]), khoang_nghi=len(v["pauses"]),
         cau_vao_cham=[l["text"][:30] for l in lines if l.get("late")])
    REPORT["voice"] = {k: v[k] for k in ("source", "confidence", "intro_end", "outro_start", "sustains", "pauses", "fast")}

    # 2) ca sĩ: ảnh tham chiếu thật (AI cục bộ) -> khóa cấp dự án
    t = time.time()
    tmp = ROOT / "data" / "pilot_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    photos = [Path(x).resolve() for x in (a.singer_photos or [])]
    for i, prompt in enumerate(photos or SINGER_PROMPTS):
        p = tmp / f"ca_si_{i}.png"
        if photos:
            p = photos[i]
        elif a.image == "local_sd":
            r = httpx.post(a.ref_server + "/generate", json={"prompt": prompt, "negative_prompt": "text, watermark, two people, closed mouth",
                                                            "seed": 31 + i, "width": 512, "height": 640, "steps": 8}, timeout=1200)
            r.raise_for_status()
            p.write_bytes(r.content)
        else:
            from PIL import Image
            Image.new("RGB", (512, 640), (190, 150, 130)).save(p)
        with open(p, "rb") as f:
            mime = "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else "image/png"
            api("POST", f"/api/projects/{pid}/refs", files={"file": (p.name, f, mime)},
                data={"entity_type": "character", "entity_key": "ca_si", "label": "Ca sĩ chính" if i == 0 else "Ca sĩ — góc nghiêng"})
    st = api("POST", f"/api/projects/{pid}/singer", json={"name": "Ca sĩ chính", "locked": True})
    singer_refs = {r["id"] for r in st["refs"] if r["entity_key"] == "ca_si"}
    step("Ảnh ca sĩ + khóa ca sĩ cấp dự án", t, so_anh=len(photos or SINGER_PROMPTS), anh_that=bool(photos), khoa=st["project"]["settings"]["singer"]["locked"])

    # 3) chia cảnh theo câu hát + nhạc dạo; phương án cảnh
    t = time.time()
    st = api("POST", f"/api/projects/{pid}/scenes/segment", json={"count": a.scenes} if a.scenes else {})
    split = []
    for x in [x for x in st["scenes"] if x["data"]["section"] == "hat" and x["end"] - x["start"] > a.max_lip + 0.05]:
        r = C.post(f"/api/projects/{pid}/scenes/{x['id']}/split-pause", json={"max_len": a.max_lip})  # type: ignore[union-attr]
        split.append((x["number"], r.status_code == 200))
    st = state(pid) if split else st
    sc = st["scenes"]
    REPORT["tach_diem_nghi"] = split
    step("Chia cảnh theo câu hát + nhạc dạo", t, so_canh=len(sc), tach_o_diem_nghi=split,
         canh=[(s["number"], s["start"], s["end"], s["data"]["section"]) for s in sc])
    t = time.time()
    j = api("POST", f"/api/projects/{pid}/script/scenes", json={"provider": a.script, "idempotency_key": key(), "n": 2})
    wait([j["id"]])
    st = state(pid)
    for s in st["scenes"]:
        if s["data"].get("options"):
            api("POST", f"/api/projects/{pid}/scenes/{s['id']}/choose", json={"option_id": s["data"]["options"][0]["id"]})
    st = state(pid)
    mouth = sum(1 for s in st["scenes"] if s["data"]["section"] == "hat" and "mouth" in (s["data"].get("image_prompt") or "").lower())
    step("Phương án cảnh (cảnh hát: thấy rõ miệng ca sĩ)", t, canh_hat_co_yeu_cau_thay_mieng=mouth,
         canh_hat=sum(1 for s in st["scenes"] if s["data"]["section"] == "hat"))

    # 4) ảnh mọi cảnh -> duyệt -> xuất nháp (rà toàn bài bằng ảnh)
    t = time.time()
    jobs = []
    for s in st["scenes"]:
        jobs += [x["id"] for x in api("POST", f"/api/projects/{pid}/scenes/{s['id']}/images/generate",
                                      json={"provider": a.image, "count": 1, "idempotency_key": key()})["jobs"]]
    res = wait(jobs)
    st = state(pid)
    for s in st["scenes"]:
        if s["images"]:
            api("POST", f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve", params={"expected": ""})
    st = state(pid)
    step("Tạo + duyệt ảnh mọi cảnh", t, so_anh=len(jobs), loi=sum(1 for r in res if r["status"] != "succeeded"),
         co_anh_ca_si=sum(1 for s in st["scenes"] if s["images"] and set(s["images"][0].get("refs") or []) & singer_refs))
    t = time.time()
    j = api("POST", f"/api/projects/{pid}/export", json={"kind": "draft", "idempotency_key": key()})
    wait([j["id"]])
    step("Xuất nháp ảnh tĩnh (rà toàn bài)", t, file=state(pid)["exports"][0]["path"])

    # 5) cảnh hát: hát nhép theo đúng đoạn audio; cảnh dạo: chuyển động không hát
    t = time.time()
    st = state(pid)
    sung = [s["id"] for s in st["scenes"] if s["data"]["section"] == "hat"]
    dao = [s["id"] for s in st["scenes"] if s["data"]["section"] != "hat"]
    est, res = {}, []
    if api("GET", "/api/settings").get("video_generation", True):
        est = api("POST", f"/api/projects/{pid}/motion/estimate", json={"scene_ids": sung, "provider": a.lip, "variants": 1})
        jobs = []
        if sung:
            jobs += [x["id"] for x in api("POST", f"/api/projects/{pid}/motion/generate", json={
                "scene_ids": sung, "provider": a.lip, "variants": 1, "idempotency_key": key()})["jobs"]]
        if dao:
            jobs += [x["id"] for x in api("POST", f"/api/projects/{pid}/motion/generate", json={
                "scene_ids": dao, "provider": a.broll, "variants": 1, "idempotency_key": key()})["jobs"]]
        res = wait(jobs)
    else:
        # app không tự tạo video: tải gói làm chuyển động cho nhân viên; có thư mục clip đã làm thì nhập theo mã lượt
        pack = ROOT / "data" / "thi_diem" / f"{a.song}_lam_chuyen_dong.zip"
        pack.parent.mkdir(parents=True, exist_ok=True)
        r = C.get(f"/api/projects/{pid}/flow-pack", params={"mode": "video"})  # type: ignore[union-attr]
        r.raise_for_status()
        pack.write_bytes(r.content)
        with zipfile.ZipFile(pack) as z:
            man = json.loads(z.read("manifest.json"))
        step("App tắt tạo video — tải gói làm chuyển động", t, goi=str(pack), canh=len(man["scenes"]),
             hat_nhep=sum(1 for m in man["scenes"] if m["lipsync"]))
        REPORT["motion_pack"] = {"file": str(pack), "scenes": man["scenes"]}
        if a.clips_dir:
            t = time.time()
            files = sorted(f for f in Path(a.clips_dir).iterdir() if f.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv"))
            m = api("POST", f"/api/projects/{pid}/flow/match", json={"mode": "video", "files": [{"name": f.name} for f in files]})
            for f, info in zip(files, m["files"]):
                if not info.get("scene_id"):
                    res.append({"status": "failed", "file": f.name, "error": info.get("message")})
                    continue
                with open(f, "rb") as fh:
                    api("POST", f"/api/projects/{pid}/flow/import", files={"file": (f.name, fh, "video/mp4")},
                        data={"scene_id": info["scene_id"], "mode": "video", "tool": a.clip_tool})
                res.append({"status": "succeeded", "file": f.name})
            step("Nhập clip nhân viên đã làm", t, tep=len(files), khong_khop=sum(1 for r in res if r["status"] != "succeeded"))
        else:
            print("  (không có --clips-dir: bản xuất dùng ảnh tĩnh; nhân viên làm chuyển động theo gói rồi nhập về)", flush=True)
        t = time.time()
    st = state(pid)
    for s in st["scenes"]:
        if s["clips"]:
            api("POST", f"/api/projects/{pid}/scenes/{s['id']}/clips/approve", json={"clip_id": s["clips"][-1]["id"], "expected": ""})
    st = state(pid)
    takes = [(s["number"], (s["approved_clip"] or {}).get("params", {}).get("lipsync_take")) for s in st["scenes"] if s["id"] in sung]
    step("Hát nhép cảnh hát + chuyển động cảnh dạo", t, canh_hat=len(sung), canh_dao=len(dao),
         loi=sum(1 for r in res if r["status"] != "succeeded"), uoc_tinh=est.get("cost_total"),
         ban_ghi_luot=[(n, tk and {"tool": tk["tool"], "audio": tk["audio"], "frames": tk["frames"]}) for n, tk in takes[:3]])
    REPORT["lipsync_takes"] = takes

    # 6) phân tích khẩu hình từng câu; lệch đều -> dịch khung -> đo lại
    t = time.time()
    sung = [s["id"] for s in st["scenes"] if s["id"] in sung and s.get("approved_clip_id")]  # chỉ cảnh đã có clip
    jobs = [api("POST", f"/api/projects/{pid}/scenes/{sid}/lipsync/check", json={"idempotency_key": key()})["id"] for sid in sung]
    wait(jobs)
    st = state(pid)
    fixed = []
    for s in st["scenes"]:
        au = s["data"].get("lipsync_auto") or {}
        if s["id"] in sung and au.get("verdict") == "lech_deu" and au.get("suggested_offset") is not None:
            api("PATCH", f"/api/projects/{pid}/scenes/{s['id']}", json={"data": {"lipsync_offset_frames": au["suggested_offset"]}})
            fixed.append(s["id"])
    if fixed:
        wait([api("POST", f"/api/projects/{pid}/scenes/{sid}/lipsync/check", json={"idempotency_key": key()})["id"] for sid in fixed])
    st = state(pid)
    per_line = [{"canh": s["number"], "tu": s["start"], "den": s["end"], "loi": " / ".join(l["text"] for l in s["lyrics"])[:60],
                 **{k: (s["data"].get("lipsync_auto") or {}).get(k) for k in ("verdict", "lag_frames", "corr")},
                 "dich_khung": s["data"].get("lipsync_offset_frames") or 0}
                for s in st["scenes"] if s["id"] in sung]
    step("Phân tích khẩu hình từng câu (tự động — gợi ý)", t, dat=sum(1 for r in per_line if r["verdict"] == "ok"),
         tong=len(per_line), da_dich_khung=len(fixed))
    REPORT["per_line"] = per_line

    # 7) xuất MP4 + bộ Premiere, đo lệch đầu/giữa/cuối trên bản xuất
    t = time.time()
    j = api("POST", f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()})
    wait([j["id"]])
    ex = state(pid)["exports"][0]
    step("Xuất MV 1080p24", t, file=ex["path"], dat=ex["report"]["ok"], timing=ex["report"].get("timing"))
    REPORT["export"] = {k: ex.get(k) for k in ("id", "path", "report")}
    t = time.time()
    j = api("POST", f"/api/projects/{pid}/export", json={"kind": "premiere", "idempotency_key": key()})
    wait([j["id"]])
    kit = state(pid)["exports"][0]
    step("Xuất bộ dựng Premiere", t, file=kit["path"])
    t = time.time()
    wait([api("POST", f"/api/projects/{pid}/lipsync/drift", json={"idempotency_key": key()})["id"]])
    drift = state(pid)["project"]["settings"].get("lipsync_drift")
    step("Lệch đầu/giữa/cuối trên bản xuất", t, ok=drift and drift.get("ok"), chenh_khung=drift and drift.get("drift_frames"),
         dong=drift and [(r["position"], r["start"], r["lag_frames"], r["corr"] and round(r["corr"], 3)) for r in drift["rows"]])
    REPORT["drift"] = drift

    # 8) kiểm tra kỹ thuật bản xuất: ffprobe, khung, độ dài, âm thanh gốc
    data_dir = Path(api("GET", "/api/settings")["data_dir"])
    mp4 = data_dir / ex["path"]
    pr = ffprobe(mp4)
    vs = next(s for s in pr["streams"] if s["codec_type"] == "video")
    au = next(s for s in pr["streams"] if s["codec_type"] == "audio")
    frames = int(vs["nb_read_frames"])
    num, den = (int(x) for x in vs["r_frame_rate"].split("/"))
    fps = num / den
    adur = REPORT["audio_duration"]
    from bokin import vocal
    mix_vs_mp4 = vocal.check_stem_alignment(S / song["mix"], mp4, fps=24)
    REPORT["ky_thuat"] = {
        "file": str(mp4), "kich_thuoc_MB": round(mp4.stat().st_size / 1e6, 1),
        "video": f"{vs['codec_name']} {vs['width']}x{vs['height']} {fps:g}fps", "audio": f"{au['codec_name']} {au.get('sample_rate')}Hz {au.get('channels')}ch",
        "so_khung": frames, "do_dai_video": round(frames / fps, 3), "do_dai_ban_thu": adur,
        "chenh_do_dai_giay": round(frames / fps - adur, 3), "chenh_do_dai_khung": round((frames / fps - adur) * fps, 2),
        "am_thanh_so_voi_ban_thu": {"lech_ms": mix_vs_mp4["offset_ms"], "tuong_quan": mix_vs_mp4["correlation"],
                                     "chenh_do_dai": mix_vs_mp4["duration_diff"]},
        "dat": vs["codec_name"] == "h264" and au["codec_name"] == "aac" and vs["width"] == 1920 and vs["height"] == 1080
        and abs(fps - 24) < 1e-6 and abs(frames / fps - adur) <= 1 / fps + 1e-6 and abs(mix_vs_mp4["offset_ms"]) < 21,
    }
    print("KỸ THUẬT", json.dumps(REPORT["ky_thuat"], ensure_ascii=False), flush=True)

    # 9) bộ Premiere: XML đọc được, đủ clip, media có trong bộ, CSV vào/ra
    kz = data_dir / kit["path"]
    kinfo: dict = {"file": str(kz)}
    with zipfile.ZipFile(kz) as z:
        names = z.namelist()
        xmln = next(n for n in names if n.endswith(".xml"))
        root = ET.fromstring(z.read(xmln))
        items = root.findall(".//video//clipitem")
        paths = [p.text for p in root.findall(".//pathurl")]
        csvn = next(n for n in names if n.endswith(".csv"))
        csv_rows = z.read(csvn).decode("utf-8-sig").strip().splitlines()
        missing = [p for p in paths if p and not any(n.endswith(Path(p.replace("file://", "")).name) for n in names)]
        kinfo.update(so_file=len(names), xml=xmln, clip_trong_xml=len(items), dong_csv=len(csv_rows) - 1,
                     media_thieu=missing, nhac_goc=any("audio" in n.lower() or n.lower().endswith((".mp3", ".wav")) for n in names),
                     duong_dan_mau=paths[:2])
        # mô phỏng NOI_LAI_MEDIA.bat trên máy Windows khác (cùng biểu thức chính quy với script PowerShell)
        import re
        from urllib.parse import quote, unquote
        pat = r"<pathurl>[^<]*/([^/<]+)</pathurl>"
        has_script = any(n.endswith("noi_lai_media_windows.ps1") for n in names) and \
            pat in z.read(next(n for n in names if n.endswith(".ps1"))).decode("ascii")
        win = "file://localhost/" + "/".join(quote(x, safe="") for x in r"D:/BOKIN/Du an/kit".split("/"))
        new_xml = re.sub(pat, lambda m: f"<pathurl>{win}/{m.group(1)}</pathurl>", z.read(xmln).decode("utf-8"))
        rel = [e.text.rsplit("/", 1)[1] for e in ET.fromstring(new_xml).iter("pathurl")]
        kinfo["noi_lai_media"] = {"co_script": has_script, "so_duong_dan": len(rel),
                                  "thieu_sau_khi_noi": [x for x in rel if not any(n.endswith("/" + unquote(x)) for n in names)]}
    kinfo["dat"] = (kinfo["clip_trong_xml"] == len(state(pid)["scenes"]) and not missing and kinfo["nhac_goc"]
                    and kinfo["noi_lai_media"]["co_script"] and not kinfo["noi_lai_media"]["thieu_sau_khi_noi"])
    REPORT["premiere"] = kinfo
    print("PREMIERE", json.dumps(kinfo, ensure_ascii=False), flush=True)

    REPORT["pilot"] = api("GET", f"/api/projects/{pid}/pilot")
    REPORT["tong_giay"] = round(time.time() - T, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Đã ghi báo cáo", out, "| project", pid)


if __name__ == "__main__":
    main()

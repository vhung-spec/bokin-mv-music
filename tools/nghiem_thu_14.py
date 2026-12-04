"""Nghiệm thu BOKIN MV Studio 1.4 trên BẢN SAO một dự án làm bằng 1.3 (chạy qua HTTP API, BẬT đăng nhập).

KHÔNG chạy trên dữ liệu thật: sao chép thư mục dữ liệu sang chỗ khác rồi chạy app với BOKIN_DATA_DIR trỏ vào bản sao
(xem docs/VAN_HANH.md, mục "Nghiệm thu 1.4"). Kịch bản ghi kết quả từng trường hợp ra JSON; phần nào GIẢ LẬP (clip do
ffmpeg dựng từ ảnh khung đầu của gói thay cho công cụ ngoài, dịch vụ trả phí giả lập) đều ghi rõ "gia_lap".

  TH1  Mở / sửa / đóng gói / mở lại: so ID cảnh, phiên bản, khung cắt, lịch sử, nhạc (dấu vân tay CSDL)
  TH2  Duyệt toàn bài: "Cần sửa" sai trang phục, 2 cảnh lặp góc, 1 điểm cắt xấu -> sửa theo ghi chú -> duyệt lại
  TH3  Giao cảnh hát V1 -> đổi V2 / dời điểm cắt -> nhận clip từ gói cũ -> 2 người duyệt cùng lúc -> trả sửa có mốc
       -> lượt mới -> nộp lại -> duyệt
  TH4  Clip hát ngắn hơn cảnh -> cảnh báo phần thiếu; xuất 1080p24 H.264/AAC, nháp 720p, dọc 9:16, vuông 1:1,
       karaoke + phụ đề, bộ Premiere (ffprobe từng tệp)
  TH5  Ngắt worker giữa lúc tác vụ trả phí (giả lập) đang chạy -> chạy lại -> không gửi trùng, không tính tiền hai lần
       (cần --mock và --worker-cmd; app chạy với [workers] embedded = false)

Biến môi trường: BOKIN_NT_ADMIN_PW = mật khẩu tài khoản quản trị của bản sao; BOKIN_NT_PW = mật khẩu đặt cho 3 tài
khoản thử (lan: người làm clip, duyet1 / duyet2: người duyệt). Mật khẩu không bao giờ ghi vào báo cáo.

Ví dụ:
  BOKIN_NT_ADMIN_PW=... BOKIN_NT_PW=... python tools/nghiem_thu_14.py --base http://127.0.0.1:8040 --project pj_xxx \
      --admin thi_diem --db <bản sao>/bokin.db --data <bản sao> --fp-truoc fp_truoc_nang_cap.json \
      --mock http://127.0.0.1:8199 --worker-cmd "backend/.venv/bin/python -m bokin.worker" \
      --out docs/nghiem_thu/nghiem_thu_14.json
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
import zipfile
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_fingerprint as fpmod  # noqa: E402

REPORT: dict = {"bat_dau": time.strftime("%Y-%m-%d %H:%M:%S"), "truong_hop": []}
WORK = Path(tempfile.mkdtemp(prefix="bokin_nt14_"))
FPS = 24


def key() -> str:
    return uuid.uuid4().hex


class User:
    """Một người đăng nhập (cookie riêng) — để thử hai người duyệt cùng lúc."""

    def __init__(self, base: str, username: str, password: str):
        self.name = username
        self.c = httpx.Client(base_url=base, timeout=900, follow_redirects=True)
        r = self.c.post("/api/auth/login", json={"username": username, "password": password})
        if r.status_code != 200:
            raise RuntimeError(f"Đăng nhập {username} thất bại: {r.status_code} {r.text[:200]}")

    def raw(self, method: str, path: str, **kw) -> httpx.Response:
        return self.c.request(method, path, **kw)

    def j(self, method: str, path: str, **kw):
        r = self.raw(method, path, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{self.name}: {method} {path} -> {r.status_code} {r.text[:400]}")
        return r.json()


class Case:
    def __init__(self, ma: str, ten: str):
        self.d = {"ma": ma, "ten": ten, "kiem": [], "gia_lap": [], "ghi_chu": [], "giay": 0.0}

    def ok(self, what: str, cond: bool, detail=None) -> bool:
        self.d["kiem"].append({"kiem": what, "dat": bool(cond), **({"chi_tiet": detail} if detail is not None else {})})
        print(("  ĐẠT   " if cond else "  CHƯA  ") + what + (f"  [{detail}]" if detail is not None and not cond else ""))
        return bool(cond)

    def sim(self, text: str):
        self.d["gia_lap"].append(text)

    def note(self, text: str):
        self.d["ghi_chu"].append(text)


@contextmanager
def case(ma: str, ten: str):
    c = Case(ma, ten)
    print(f"\n== {ma} {ten}")
    t0 = time.time()
    try:
        yield c
    except Exception as e:  # ghi lỗi rồi chạy tiếp trường hợp sau
        c.ok(f"chạy hết kịch bản (lỗi: {e})", False, traceback.format_exc()[-1500:])
    c.d["giay"] = round(time.time() - t0, 1)
    c.d["ket_qua"] = "ĐẠT" if c.d["kiem"] and all(k["dat"] for k in c.d["kiem"]) else "CHƯA ĐẠT"
    REPORT["truong_hop"].append(c.d)


# ------------------------------------------------------------------ tiện ích

def state(u: User, pid: str) -> dict:
    return u.j("GET", f"/api/projects/{pid}")


def wait_jobs(u: User, pid: str, ids: list[str] | None = None, timeout: float = 3600) -> list[dict]:
    t0 = time.time()
    while time.time() - t0 < timeout:
        jobs = state(u, pid)["jobs"]
        mine = [j for j in jobs if ids is None or j["id"] in ids]
        if all(j["status"] in ("succeeded", "failed", "cancelled") for j in mine):
            return mine
        time.sleep(1.5)
    raise TimeoutError("Tác vụ chưa xong")


def ffprobe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), {})
    num, den = (v.get("r_frame_rate") or "0/1").split("/")
    return {"video": v.get("codec_name"), "w": v.get("width"), "h": v.get("height"),
            "fps": round(int(num) / max(1, int(den)), 3), "pix_fmt": v.get("pix_fmt"), "audio": a.get("codec_name"),
            "audio_hz": int(a.get("sample_rate") or 0), "duration": round(float(d["format"]["duration"]), 3)}


def make_clip(frame: Path, audio: Path | None, seconds: float, out: Path) -> Path:
    """GIẢ LẬP công cụ ngoài: clip H.264 từ ảnh khung đầu (+ đoạn nhạc của gói), đúng số giây yêu cầu."""
    cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-i", str(frame)]
    if audio:
        cmd += ["-i", str(audio)]
    cmd += ["-t", f"{seconds:.3f}", "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
            "zoompan=z='min(zoom+0.0008,1.08)':d=1:s=1280x720:fps=24", "-r", str(FPS), "-c:v", "libx264",
            "-pix_fmt", "yuv420p"]
    cmd += (["-c:a", "aac", "-shortest"] if audio else ["-an"]) + [str(out)]
    subprocess.run(cmd, check=True)
    return out


def download_pack(u: User, pid: str, aids: list[str], tag: str) -> tuple[Path, dict]:
    r = u.raw("GET", f"/api/projects/{pid}/assignments/pack", params={"ids": ",".join(aids)})
    if r.status_code != 200:
        raise RuntimeError(f"tải gói -> {r.status_code} {r.text[:200]}")
    d = WORK / f"goi_{tag}"
    d.mkdir(exist_ok=True)
    (d / "goi.zip").write_bytes(r.content)
    with zipfile.ZipFile(d / "goi.zip") as z:
        z.extractall(d)
        man = json.loads(z.read(next(n for n in z.namelist() if n.endswith("manifest.json"))))
    return d, man


def entry_files(d: Path, e: dict) -> tuple[Path, Path | None]:
    frame = next(d.rglob(f"{e['take_code']}.*"))
    audio = None
    if e.get("audio_vocal") or e.get("audio_mix"):
        audio = next(d.rglob(Path(e.get("audio_mix") or e["audio_vocal"]).name), None)
    return frame, audio


def import_clip(u: User, pid: str, sid: str, path: Path, filename: str, tool: str = "kling") -> dict:
    with open(path, "rb") as f:
        r = u.raw("POST", f"/api/projects/{pid}/flow/import", files={"file": (filename, f, "video/mp4")},
                  data={"scene_id": sid, "mode": "video", "tool": tool})
    if r.status_code != 200:
        raise RuntimeError(f"nhập clip -> {r.status_code} {r.text[:300]}")
    return r.json()


def board(u: User, pid: str) -> dict:
    return u.j("GET", f"/api/projects/{pid}/assignments")


def row(b: dict, sid: str) -> dict:
    return next(r for r in b["rows"] if r["scene_id"] == sid)


def regen_image(u: User, pid: str, sid: str, prompt_note: str) -> dict:
    """Sửa theo ghi chú: ghi lại mô tả + tạo ảnh mới (dịch vụ 'sketch' — thẻ phác thảo, không AI) rồi duyệt."""
    jobs = u.j("POST", f"/api/projects/{pid}/scenes/{sid}/images/generate",
               json={"provider": "sketch", "idempotency_key": key(), "prompt": prompt_note})["jobs"]
    wait_jobs(u, pid, [j["id"] for j in jobs])
    st = state(u, pid)
    s = next(x for x in st["scenes"] if x["id"] == sid)
    im = max(s["images"], key=lambda i: i["version"])
    u.raw("POST", f"/api/projects/{pid}/scenes/{sid}/unlock")
    u.j("POST", f"/api/projects/{pid}/scenes/{sid}/images/{im['id']}/approve")
    return im


# ------------------------------------------------------------------ các trường hợp

def th1(admin: User, a, pid: str) -> None:
    with case("TH1", "Bản sao dự án 1.3: mở, sửa, đóng gói, mở lại") as c:
        db, data = Path(a.db), Path(a.data)
        st = state(admin, pid)
        c.note(f"Dự án '{st['project']['name']}': {len(st['scenes'])} cảnh, {st['project']['audio']['duration']:.1f} s nhạc")
        fp_now = fpmod.snapshot(db, data, pid)
        if a.fp_truoc and Path(a.fp_truoc).exists():
            fp0 = json.loads(Path(a.fp_truoc).read_text(encoding="utf-8"))
            d = fpmod.diff(fp0, fp_now)
            c.ok("Mở bằng 1.4: ID cảnh, khung cắt, ảnh/clip đang chọn, lịch sử, nhạc y như lúc còn 1.3", not d, d)
        # các khu vực mới đọc được dữ liệu cũ
        for path, what in ((f"/api/projects/{pid}/review", "Duyệt"), (f"/api/projects/{pid}/assignments", "Giao clip"),
                           (f"/api/projects/{pid}/export/check", "Kiểm tra xuất"), (f"/api/projects/{pid}/ops", "Đo lường")):
            c.ok(f"Khu vực {what} mở được trên dự án cũ", admin.raw("GET", path).status_code == 200)
        b = board(admin, pid)
        legacy = [r for r in b["rows"] if r["work"] == "da_co_clip"]
        c.ok("Cảnh đã có clip từ 1.3 (chưa có lượt giao) hiện 'Đã có clip (trước 1.4)'", len(legacy) > 0, len(legacy))
        # sửa: mô tả + mục đích một cảnh
        s3 = st["scenes"][2]
        admin.j("PATCH", f"/api/projects/{pid}/scenes/{s3['id']}",
                json={"data": {"desc": {"purpose": "Nghiệm thu 1.4: nhấn nỗi chờ của mẹ"}}})
        st2 = state(admin, pid)
        c.ok("Sửa mô tả cảnh được và lưu ngay",
             next(x for x in st2["scenes"] if x["id"] == s3["id"])["data"]["desc"].get("purpose", "").startswith("Nghiệm thu"))
        audit_before = len(admin.j("GET", f"/api/projects/{pid}/audit", params={"limit": 1000}))
        fp_a = fpmod.snapshot(db, data, pid)
        # đóng gói -> xóa -> mở lại
        r = admin.raw("GET", f"/api/projects/{pid}/bundle", params={"exports": "none"})
        c.ok("Đóng gói .bokin.zip", r.status_code == 200 and len(r.content) > 100_000, f"{len(r.content) / 1e6:.1f} MB")
        z = WORK / "du_an.bokin.zip"
        z.write_bytes(r.content)
        admin.j("DELETE", f"/api/projects/{pid}")
        with open(z, "rb") as f:
            r = admin.raw("POST", "/api/projects/import", files={"file": ("du_an.bokin.zip", f, "application/zip")})
        c.ok("Mở lại gói (cùng ID dự án)", r.status_code == 200 and r.json()["project"]["id"] == pid, r.status_code)
        fp_b = fpmod.snapshot(db, data, pid)
        d = fpmod.diff(fp_a, fp_b)
        c.ok("Sau đóng gói / mở lại: ID, phiên bản, khung cắt, lịch sử, nhạc giữ nguyên", not d, d)
        audit_after = len(admin.j("GET", f"/api/projects/{pid}/audit", params={"limit": 1000}))
        c.note(f"Nhật ký thao tác: {audit_before} dòng trước khi đóng gói, {audit_after} sau khi mở lại "
               "(nhật ký nằm ở máy chủ, không đi theo gói — đóng gói / mở lại thêm dòng mới)")
        st3 = state(admin, pid)
        c.ok("Mục đích cảnh vừa sửa còn nguyên sau khi mở lại",
             next(x for x in st3["scenes"] if x["id"] == s3["id"])["data"]["desc"].get("purpose", "").startswith("Nghiệm thu"))


def th2(admin: User, rv1: User, rv2: User, pid: str) -> None:
    with case("TH2", "Duyệt toàn bài: Cần sửa (trang phục, 2 cảnh lặp góc, điểm cắt) -> sửa theo ghi chú") as c:
        st = state(admin, pid)
        sc = st["scenes"]
        a, b1, b2, d = sc[4], sc[7], sc[8], sc[12]
        mid = lambda s: round((s["start"] + s["end"]) / 2, 2)  # noqa: E731
        notes = [
            {"kind": "fix", "tag": "trang_phuc", "scene_id": a["id"], "t": mid(a), "text": "Áo không đúng đoạn này — phải áo dài trắng"},
            {"kind": "fix", "tag": "lap_goc", "scene_id": b1["id"], "t": mid(b1), "text": "Cận mặt giống hệt cảnh sau"},
            {"kind": "fix", "tag": "lap_goc", "scene_id": b2["id"], "t": mid(b2), "text": "Lặp góc với cảnh trước, đổi sang toàn cảnh"},
            {"kind": "fix", "tag": "diem_cat", "scene_id": d["id"], "t": round(d["end"] - 0.1, 2), "text": "Cắt giữa chữ, dời sau chữ 'về'"},
        ]
        for n in notes:
            rv1.j("POST", f"/api/projects/{pid}/comments", json=n)
        rv1.j("POST", f"/api/projects/{pid}/review", json={"decision": "needs_fix", "note": "4 chỗ cần sửa",
                                                           "watched": {"from": 0, "to": st["project"]["audio"]["duration"],
                                                                       "seconds": st["project"]["audio"]["duration"]}})
        rev = admin.j("GET", f"/api/projects/{pid}/review")
        c.ok("Người duyệt ghi 'Cần sửa' tại mốc thời gian, chọn loại lỗi", rev["status"]["state"] in ("needs_fix", "can_sua")
             or rev["reviews"][0]["decision"] == "needs_fix", rev["status"])
        st = state(admin, pid)
        fixes = [x for x in st["comments"] if x.get("kind") == "fix" and x["status"] == "open"]
        c.ok("4 ghi chú Cần sửa đang mở, đúng mốc + cảnh", len(fixes) >= 4 and
             all(any(abs((f.get("t") or -1) - n["t"]) < 0.01 and f.get("scene_id") == n["scene_id"] for f in fixes) for n in notes))
        # sửa theo ghi chú
        admin.j("PATCH", f"/api/projects/{pid}/scenes/{a['id']}", json={"data": {"desc": {"costume": "áo dài lụa trắng"}}})
        im_a = regen_image(admin, pid, a["id"], "ca sĩ mặc áo dài lụa trắng")
        admin.j("PATCH", f"/api/projects/{pid}/scenes/{b2['id']}", json={"data": {"desc": {"shot_size": "toàn cảnh"}}})
        im_b = regen_image(admin, pid, b2["id"], "toàn cảnh hiên nhà, ca sĩ nhỏ trong khung")
        new_end = round(d["end"] + 0.25, 3)
        admin.j("POST", f"/api/projects/{pid}/scenes/{d['id']}/cut", json={"end": new_end})
        st = state(admin, pid)
        dn = next(x for x in st["scenes"] if x["id"] == d["id"])
        nxt = st["scenes"][[x["id"] for x in st["scenes"]].index(d["id"]) + 1]
        c.ok("Dời điểm cắt: cảnh sau bắt đầu đúng chỗ cảnh trước kết thúc",
             abs(dn["end"] - nxt["start"]) < 1e-6 and abs(dn["end"] - new_end) < 0.05, [dn["end"], nxt["start"]])
        c.ok("Ảnh sửa là phiên bản mới, ảnh cũ còn trong lịch sử", im_a["version"] >= 2 and im_b["version"] >= 2,
             [im_a["version"], im_b["version"]])
        c.sim("Ảnh sửa tạo bằng dịch vụ 'sketch' (thẻ phác thảo) thay cho dịch vụ ảnh AI — luồng sửa giống hệt")
        for f in fixes:
            admin.j("PATCH", f"/api/comments/{f['id']}", json={"status": "resolved", "resolved_note": "Đã sửa theo ghi chú"})
        st = state(admin, pid)
        c.ok("Đóng hết ghi chú Cần sửa kèm lời đáp", not [x for x in st["comments"] if x.get("kind") == "fix" and x["status"] == "open"])
        chk = admin.j("GET", f"/api/projects/{pid}/export/check")
        c.note(f"Kiểm tra xuất sau khi sửa: {json.dumps(chk['counts'], ensure_ascii=False)}")
        rv2.j("POST", f"/api/projects/{pid}/review", json={"decision": "approved", "note": "Đã xem lại các chỗ sửa",
                                                           "watched": {"from": 0, "to": st["project"]["audio"]["duration"],
                                                                       "seconds": st["project"]["audio"]["duration"]}})
        rev = admin.j("GET", f"/api/projects/{pid}/review")
        c.ok("Người duyệt thứ hai duyệt lại sau khi sửa", rev["reviews"][0]["decision"] == "approved", rev["reviews"][0].get("decision"))
        c.note("Bấm ghi chú -> nhảy về đúng mốc: kiểm bằng giao diện (ảnh duyet_*.jpg, tools/nghiem_thu_14_giao_dien.js)")


def pick_sung(st: dict, n: int, exclude: set[str]) -> list[dict]:
    out = [s for s in st["scenes"] if (s.get("data") or {}).get("lipsync") and s.get("approved_image_id")
           and s["id"] not in exclude and s["end"] - s["start"] >= 3.0]
    return out[:n]


def th3(admin: User, lan: User, rv1: User, rv2: User, pid: str, lan_id: str) -> dict:
    res = {}
    with case("TH3", "Giao cảnh hát V1 -> đổi V2 / dời cắt -> nhận clip gói cũ -> 2 người duyệt -> trả sửa -> lượt mới") as c:
        st = state(admin, pid)
        used = {st["scenes"][i]["id"] for i in (4, 7, 8, 12, 13)}
        A, B = pick_sung(st, 2, used)
        res.update(A=A["id"], B=B["id"])
        out = admin.j("POST", f"/api/projects/{pid}/assignments", json={
            "scene_ids": [A["id"], B["id"]], "assignee_id": lan_id, "due": time.strftime("%Y-%m-%d"), "tool": "kling", "end_frame": True})
        c.ok("Giao 2 cảnh hát cho nhân viên (lượt 1)", len(out["created"]) == 2, out.get("skipped"))
        b = board(lan, pid)
        mine = [r for r in b["rows"] if r.get("assignee_id") == lan_id and r["work"] == "da_giao"]
        c.ok("Nhân viên thấy 2 cảnh ở 'Việc của tôi'", {r["scene_id"] for r in mine} >= {A["id"], B["id"]})
        rA, rB = row(b, A["id"])["current"], row(b, B["id"])["current"]
        c.ok("Lượt lưu nguồn: ảnh V1, mốc + khung, hát nhép", rA["source"]["image_version"] >= 1 and rA["source"]["lipsync"]
             and rA["source"]["frame_end"] - rA["source"]["frame_start"] == round(A["end"] * FPS) - round(A["start"] * FPS))
        pack, man = download_pack(lan, pid, [rA["id"], rB["id"]], "luot1")
        ents = {e["scene_id"]: e for e in man["scenes"]}
        c.ok("Gói lượt 1: ảnh khung đầu, đoạn nhạc đúng mốc, phiếu việc, prompt tiếng Anh, mã lượt",
             all(ents[x]["take_code"] == r["code"] and ents[x]["prompt_en"] and (ents[x]["audio_mix"] or ents[x]["audio_vocal"])
                 for x, r in ((A["id"], rA), (B["id"], rB))))
        # sau khi giao: A đổi ảnh V2, B dời điểm cắt
        imA2 = regen_image(admin, pid, A["id"], "đổi ảnh sau khi đã giao (V2)")
        admin.j("POST", f"/api/projects/{pid}/scenes/{B['id']}/cut", json={"end": round(B["end"] - 0.5, 3)})
        b = board(admin, pid)
        c.ok("Bảng báo 'Nguồn đổi sau khi giao' cho cả 2 cảnh",
             all(row(b, x)["source_state"] == "doi" for x in (A["id"], B["id"])), [row(b, x).get("source_changes") for x in (A["id"], B["id"])])
        # nhân viên nộp clip làm từ GÓI CŨ (ảnh V1, mốc cũ)
        for sid in (A["id"], B["id"]):
            e = ents[sid]
            frame, audio = entry_files(pack, e)
            clip = make_clip(frame, audio, e["seconds"], WORK / f"{e['take_code']}.mp4")
            import_clip(lan, pid, sid, clip, clip.name)
        c.sim("Clip nhân viên = ffmpeg dựng từ ảnh khung đầu + đoạn nhạc trong gói (thay cho Kling)")
        b = board(admin, pid)
        rA, rB = row(b, A["id"])["current"], row(b, B["id"])["current"]
        c.ok("Clip gói cũ gắn đúng lượt 1 (không tạo lượt lạ)", rA["round"] == 1 and rB["round"] == 1 and
             rA["status"] == "nop" and rB["status"] == "nop", [rA["status"], rB["status"]])
        c.ok("Clip A gắn với ảnh V1 (nguồn lúc giao), không phải V2", rA["source"]["image_version"] < imA2["version"])
        # hai người duyệt mở cùng lúc
        b1, b2 = board(rv1, pid), board(rv2, pid)
        a1, a2 = row(b1, A["id"])["current"], row(b2, A["id"])["current"]
        r = rv1.raw("POST", f"/api/assignments/{a1['id']}/approve", json={"expected_rev": a1["rev"]})
        c.ok("Duyệt khi nguồn đã đổi phải xác nhận 'Vẫn duyệt'", r.status_code == 400 and "Nguồn đã đổi" in r.text, r.status_code)
        r1 = rv1.raw("POST", f"/api/assignments/{a1['id']}/approve", json={"expected_rev": a1["rev"], "accept_source_change": True})
        r2 = rv2.raw("POST", f"/api/assignments/{a2['id']}/return", json={"expected_rev": a2["rev"], "reason": "khau_hinh",
                                                                       "note": "thử trả cùng lúc", "t": A["start"] + 1})
        c.ok("Hai người duyệt cùng lúc: người trước được, người sau nhận xung đột (409) kèm ai đã làm gì",
             r1.status_code == 200 and r2.status_code == 409, [r1.status_code, r2.status_code, r2.text[:160]])
        res["conflict_msg"] = r2.json().get("detail") if r2.status_code == 409 else None
        # trả sửa B tại mốc
        bB = row(board(rv2, pid), B["id"])["current"]
        t_ret = round(B["start"] + 1.2, 2)
        out = rv2.j("POST", f"/api/assignments/{bB['id']}/return", json={"expected_rev": bB["rev"], "reason": "khau_hinh",
                                                                         "note": "Môi lệch ở chữ thứ hai", "t": t_ret})
        nxt = out["next"]
        c.ok("Trả sửa ghi lý do + ghi chú + mốc, tự mở lượt 2 cho cùng người",
             nxt and nxt["round"] == 2 and nxt["status"] == "giao" and nxt.get("assignee_id") == lan_id, nxt and nxt.get("round"))
        tk = lan.j("GET", f"/api/projects/{pid}/scenes/{B['id']}/ticket")["ticket"]
        c.ok("Phiếu việc lượt 2 có mục TRẢ SỬA: lý do, ghi chú, mốc", (tk.get("tra_sua") or {}).get("t") == t_ret
             and "Môi lệch" in (tk.get("tra_sua") or {}).get("note", ""), tk.get("tra_sua"))
        pack2, man2 = download_pack(lan, pid, [nxt["id"]], "luot2")
        e2 = man2["scenes"][0]
        Bnow = next(x for x in state(admin, pid)["scenes"] if x["id"] == B["id"])
        c.ok("Gói lượt 2 lấy mốc MỚI (sau khi dời cắt) và mã take02", e2["take_code"].endswith("take02")
             and abs(e2["end"] - Bnow["end"]) < 1e-6, [e2["take_code"], e2["end"], Bnow["end"]])
        txt = next(pack2.rglob("prompts.txt")).read_text(encoding="utf-8")
        c.ok("prompts.txt lượt 2 ghi rõ TRẢ SỬA + mốc", "TRẢ SỬA lượt 1" in txt and f"{t_ret:.2f}s" in txt)
        frame, audio = entry_files(pack2, e2)
        clip = make_clip(frame, audio, e2["seconds"], WORK / f"{e2['take_code']}.mp4")
        import_clip(lan, pid, B["id"], clip, clip.name)
        cur = row(board(rv1, pid), B["id"])["current"]
        c.ok("Nộp lại vào lượt 2", cur["round"] == 2 and cur["status"] == "nop")
        rv1.j("POST", f"/api/assignments/{cur['id']}/approve", json={"expected_rev": cur["rev"]})
        b = board(admin, pid)
        rB = row(b, B["id"])
        c.ok("Lượt 2 duyệt; lịch sử lượt: lượt 1 trả sửa, lượt 2 duyệt", rB["work"] == "da_duyet" and
             [r["status"] for r in rB["rounds"]] == ["tra", "duyet"], [r["status"] for r in rB["rounds"]])
        st = state(admin, pid)
        sB = next(x for x in st["scenes"] if x["id"] == B["id"])
        c.ok("Clip duyệt thành clip đang dùng của cảnh", sB["approved_clip_id"] == cur["clip_id"])
        res["rounds_B"] = [{k: r.get(k) for k in ("round", "status", "code", "return_reason", "return_t", "reviewed_by")} for r in rB["rounds"]]
    return res


def th4(admin: User, lan: User, rv1: User, a, pid: str, lan_id: str, skip: set[str]) -> dict:
    res = {}
    with case("TH4", "Clip hát ngắn -> cảnh báo phần thiếu; xuất 1080p24, nháp 720p, dọc, vuông, karaoke, Premiere") as c:
        st = state(admin, pid)
        C = pick_sung(st, 1, skip | {st["scenes"][i]["id"] for i in (4, 7, 8, 12, 13)})[0]
        res["C"] = C["id"]
        out = admin.j("POST", f"/api/projects/{pid}/assignments", json={"scene_ids": [C["id"]], "assignee_id": lan_id, "tool": "hedra"})
        aid = out["created"][0]
        pack, man = download_pack(lan, pid, [aid], "ngan")
        e = man["scenes"][0]
        frame, audio = entry_files(pack, e)
        short = round(e["seconds"] * 0.6, 2)
        clip = make_clip(frame, audio, short, WORK / f"{e['take_code']}.mp4")
        import_clip(lan, pid, C["id"], clip, clip.name, tool="hedra")
        r = row(board(rv1, pid), C["id"])
        miss = r.get("missing") or (r.get("current") or {}).get("missing")
        c.ok("Clip hát ngắn hơn cảnh: báo phần thiếu (giây, đang hát)", bool(miss) and miss["while_singing"]
             and abs(miss["seconds"] - (e["seconds"] - short)) < 0.1, miss)
        c.note("Xem lặp 1x + vạch phần thiếu trên giao diện: ảnh gv_thieu_doan.jpg")
        # trả sửa để clip ngắn không vào bản xuất
        cur = r["current"]
        rv1.j("POST", f"/api/assignments/{cur['id']}/return", json={"expected_rev": cur["rev"], "reason": "thieu_doan",
                                                                    "note": f"Thiếu {miss['seconds']:.1f}s cuối", "t": miss["from"]})
        # xuất
        chk = admin.j("GET", f"/api/projects/{pid}/export/check")
        ack = [x["scene_id"] for x in (chk.get("groups") or {}).get("still_temp", [])]
        c.note(f"Trước khi xuất: {json.dumps(chk['counts'], ensure_ascii=False)}; {len(ack)} cảnh ảnh tạm được xác nhận xuất")
        plan = [("final", "16:9", True, "MV 1080p24 + karaoke"), ("draft", "16:9", False, "nháp 720p"),
                ("final", "9:16", False, "dọc 9:16"), ("final", "1:1", False, "vuông 1:1"),
                ("premiere", "16:9", None, "bộ Premiere")]
        jobs = []
        for kind, aspect, kar, label in plan:
            j = admin.j("POST", f"/api/projects/{pid}/export", json={"kind": kind, "idempotency_key": key(), "aspect": aspect,
                                                                    "karaoke": kar, "temp_ack": ack})
            jobs.append((j["id"], kind, aspect, kar, label))
        done = {j["id"]: j for j in wait_jobs(admin, pid, [x[0] for x in jobs], timeout=7200)}
        st = state(admin, pid)
        exports = {x["job_id"]: x for x in st["exports"]}
        dur = st["project"]["audio"]["duration"]
        res["xuat"] = []
        for jid, kind, aspect, kar, label in jobs:
            ex = exports.get(jid)
            if not c.ok(f"Xuất {label}", done[jid]["status"] == "succeeded" and ex, done[jid].get("message")):
                continue
            path = Path(a.data) / ex["path"]
            if kind == "premiere":
                with zipfile.ZipFile(path) as z:
                    names = z.namelist()
                has = {k: any(k in n for n in names) for k in (".xml", ".srt", "NOI_LAI_MEDIA", ".mp4")}
                c.ok("Bộ Premiere: XML timeline + media + phụ đề + script nối lại media", all(has.values()), has)
                res["xuat"].append({"loai": label, "tep": path.name, "so_tep": len(names), "co": has})
                continue
            p = ffprobe(path)
            want = {("final", "16:9"): (1920, 1080), ("draft", "16:9"): (1280, 720), ("final", "9:16"): (1080, 1920),
                    ("final", "1:1"): (1080, 1080)}[(kind, aspect)]
            good = (p["video"] == "h264" and p["audio"] == "aac" and (p["w"], p["h"]) == want and abs(p["fps"] - 24) < 0.01
                    and abs(p["duration"] - dur) < 0.1 and p["pix_fmt"] == "yuv420p")
            c.ok(f"{label}: H.264 + AAC, {want[0]}x{want[1]}, 24 khung/giây, dài đúng bài ±0,1 s", good, p)
            srt = path.with_suffix(".srt")
            if kind == "final" and aspect == "16:9":
                c.ok("Có phụ đề .srt cho YouTube và .ass karaoke", srt.exists() and path.with_suffix(".ass").exists())
            res["xuat"].append({"loai": label, "tep": path.name, **p, "srt": srt.exists()})
        c.note("Mở bộ Premiere trên Windows thật: CHƯA làm (máy chủ không có Windows / Premiere) — xem mục Còn chờ")
    return res


def th5(admin: User, a, pid: str) -> None:
    with case("TH5", "Ngắt worker khi tác vụ trả phí đang chạy -> chạy lại không gửi trùng (dịch vụ GIẢ LẬP)") as c:
        if not (a.mock and a.worker_cmd):
            c.ok("Có --mock và --worker-cmd", False, "bỏ qua")
            return
        c.sim(f"Dịch vụ ảnh trả phí = máy chủ giả lập {a.mock} (tools/mock_services.py, cùng giao thức ElevenLabs Flows)")
        mock = httpx.Client(base_url=a.mock, timeout=30)
        mock.post("/_mock/delay", params={"seconds": 12})
        worker = subprocess.Popen(shlex.split(a.worker_cmd), cwd=a.worker_cwd or None, start_new_session=True)
        try:
            # tác vụ trả phí khác còn trong hàng đợi thì cho chạy xong trước, để chỉ đếm yêu cầu của tác vụ thử
            pending = [x["id"] for x in state(admin, pid)["jobs"] if x.get("provider") == "elevenlabs"
                       and x["status"] not in ("succeeded", "failed", "cancelled")]
            if pending:
                c.note(f"Chờ {len(pending)} tác vụ trả phí cũ trong hàng đợi chạy xong trước khi đếm")
                wait_jobs(admin, pid, pending, timeout=600)
            before = [x for x in mock.get("/_mock/requests").json() if x["kind"] == "el_image"]
            st = state(admin, pid)
            s = st["scenes"][1]
            spent0 = st["budget"]["spent"]
            k0 = key()  # khóa chống trùng của lần bấm (app lưu tác vụ theo "<khóa>:<số thứ tự ảnh>")
            j = admin.j("POST", f"/api/projects/{pid}/scenes/{s['id']}/images/generate",
                        json={"provider": "elevenlabs", "idempotency_key": k0})["jobs"][0]
            t0 = time.time()
            while time.time() - t0 < 120:
                jj = admin.j("GET", f"/api/jobs/{j['id']}")
                if jj.get("provider_job_id"):
                    break
                time.sleep(0.5)
            c.ok("Tác vụ đã gửi sang dịch vụ (có mã việc của dịch vụ)", bool(jj.get("provider_job_id")), jj["status"])
            os.killpg(worker.pid, signal.SIGKILL)  # mất điện / tắt ngang
            worker.wait()
            c.note(f"Đã tắt ngang worker lúc tác vụ ở trạng thái '{jj['status']}'")
            worker = subprocess.Popen(shlex.split(a.worker_cmd), cwd=a.worker_cwd or None, start_new_session=True)
            done = wait_jobs(admin, pid, [j["id"]], timeout=600)[0]
            c.ok("Chạy lại worker: tác vụ hoàn tất", done["status"] == "succeeded", done.get("message"))
            after = [x for x in mock.get("/_mock/requests").json() if x["kind"] == "el_image"]
            c.ok("Dịch vụ chỉ nhận ĐÚNG 1 yêu cầu tạo ảnh (không gửi trùng)", len(after) - len(before) == 1, len(after) - len(before))
            # bấm lại cùng khóa chống trùng -> trả tác vụ cũ
            again = admin.j("POST", f"/api/projects/{pid}/scenes/{s['id']}/images/generate",
                            json={"provider": "elevenlabs", "idempotency_key": k0})["jobs"][0]
            c.ok("Bấm lại cùng yêu cầu (cùng khóa) trả về tác vụ cũ, không tạo mới", again["id"] == j["id"])
            st = state(admin, pid)
            c.ok("Tiền ước tính chỉ tính một lần", abs((st["budget"]["spent"] - spent0) - (done.get("cost_estimate") or 0)) < 1e-6,
                 [spent0, st["budget"]["spent"], done.get("cost_estimate")])
        finally:
            try:
                os.killpg(worker.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            mock.post("/_mock/delay", params={"seconds": 1.5})


def prep_ui(admin: User, lan: User, pid: str, lan_id: str, out: Path) -> None:
    """Chuẩn bị cho kiểm tra giao diện: một cảnh hát có clip nộp NGẮN đang chờ duyệt (vạch phần thiếu + nghe lặp 1x)."""
    st = state(admin, pid)
    taken = {r["scene_id"] for r in board(admin, pid)["rows"] if r["round"]}
    D = pick_sung(st, 1, taken)[0]
    aid = admin.j("POST", f"/api/projects/{pid}/assignments", json={"scene_ids": [D["id"]], "assignee_id": lan_id, "tool": "hedra"})["created"][0]
    pack, man = download_pack(lan, pid, [aid], "giao_dien")
    e = man["scenes"][0]
    frame, audio = entry_files(pack, e)
    clip = make_clip(frame, audio, round(e["seconds"] * 0.7, 2), WORK / f"{e['take_code']}.mp4")
    import_clip(lan, pid, D["id"], clip, clip.name, tool="hedra")
    rounds = {r["scene_id"]: len(r["rounds"]) for r in board(admin, pid)["rows"]}
    out.write_text(json.dumps({"pid": pid, "scene_thieu": D["id"], "scene_thieu_so": D.get("number"),
                               "scene_hai_luot": next((k for k, v in rounds.items() if v >= 2), None)}, ensure_ascii=False))
    print("Đã chuẩn bị giao diện ->", out)


def ensure_user(admin: User, username: str, role: str, name: str, pw: str) -> str:
    users = {u["username"]: u for u in admin.j("GET", "/api/users")}
    if username in users:
        admin.j("PATCH", f"/api/users/{users[username]['id']}", json={"password": pw, "role": role, "active": True})
        return users[username]["id"]
    return admin.j("POST", "/api/users", json={"username": username, "password": pw, "role": role, "display_name": name})["id"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--project", required=True)
    ap.add_argument("--admin", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--fp-truoc", default=None, help="dấu vân tay chụp khi dự án còn ở 1.3 (tools/project_fingerprint.py)")
    ap.add_argument("--mock", default=None)
    ap.add_argument("--worker-cmd", default=None)
    ap.add_argument("--worker-cwd", default=None)
    ap.add_argument("--only", default="1,2,3,4,5")
    ap.add_argument("--chuan-bi-giao-dien", default=None, help="chỉ chuẩn bị dữ liệu cho tools/nghiem_thu_14_giao_dien.js, ghi JSON ra đây")
    ap.add_argument("--out", default=str(ROOT / "docs" / "nghiem_thu" / "nghiem_thu_14.json"))
    a = ap.parse_args()
    admin_pw, pw = os.environ.get("BOKIN_NT_ADMIN_PW"), os.environ.get("BOKIN_NT_PW")
    if not admin_pw or not pw:
        sys.exit("Cần BOKIN_NT_ADMIN_PW và BOKIN_NT_PW")
    me = httpx.get(a.base + "/api/auth/me").json()
    if not me.get("auth"):
        sys.exit("App đang TẮT đăng nhập — nghiệm thu 1.4 chạy với [auth] enabled = true")
    admin = User(a.base, a.admin, admin_pw)
    lan_id = ensure_user(admin, "lan", "editor", "Lan (làm clip)", pw)
    ensure_user(admin, "duyet1", "reviewer", "Duyệt 1", pw)
    ensure_user(admin, "duyet2", "reviewer", "Duyệt 2", pw)
    lan, rv1, rv2 = User(a.base, "lan", pw), User(a.base, "duyet1", pw), User(a.base, "duyet2", pw)
    REPORT.update({"may_chu": a.base, "du_an": a.project, "tai_khoan": {"quan_tri": a.admin, "lam_clip": "lan",
                                                                         "duyet": ["duyet1", "duyet2"]}})
    only = set(a.only.split(","))
    pid = a.project
    if a.chuan_bi_giao_dien:
        prep_ui(admin, lan, pid, lan_id, Path(a.chuan_bi_giao_dien))
        return
    if "1" in only:
        th1(admin, a, pid)
    if "2" in only:
        th2(admin, rv1, rv2, pid)
    t3 = th3(admin, lan, rv1, rv2, pid, lan_id) if "3" in only else {}
    if "4" in only:
        REPORT["xuat"] = th4(admin, lan, rv1, a, pid, lan_id, {t3.get("A"), t3.get("B")} - {None})
    if "5" in only:
        th5(admin, a, pid)
    if t3:
        REPORT["th3"] = t3
    REPORT["do_luong"] = admin.j("GET", f"/api/projects/{pid}/ops")
    REPORT["ket_thuc"] = time.strftime("%Y-%m-%d %H:%M:%S")
    if Path(a.out).exists() and only != {"1", "2", "3", "4", "5"}:  # chạy từng phần -> gộp vào báo cáo đã có
        old = json.loads(Path(a.out).read_text(encoding="utf-8"))
        mine = {t["ma"] for t in REPORT["truong_hop"]}
        cases = [t for t in old.get("truong_hop", []) if t["ma"] not in mine] + REPORT["truong_hop"]
        REPORT.update({**{k: v for k, v in old.items() if k not in REPORT}, "bat_dau": old.get("bat_dau", REPORT["bat_dau"]),
                       "truong_hop": sorted(cases, key=lambda t: t["ma"])})
    REPORT["tong"] = {"dat": sum(1 for t in REPORT["truong_hop"] if t["ket_qua"] == "ĐẠT"), "so_truong_hop": len(REPORT["truong_hop"])}
    Path(a.out).write_text(json.dumps(REPORT, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nKết quả:", REPORT["tong"], "->", a.out)


if __name__ == "__main__":
    main()

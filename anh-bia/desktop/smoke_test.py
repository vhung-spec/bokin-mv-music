"""Chạy thử bản đóng gói (AnhBia.exe / AnhBia) ở chế độ không cửa sổ, như máy nhân viên mở lần đầu:
mở máy chủ, giao diện, tạo ảnh bìa, tìm mặt, tự TẢI model tách nền thật (~171 MB, kiểm md5) rồi tách nền.

    python desktop/smoke_test.py dist/AnhBia/AnhBia.exe <ảnh nền .jpg>
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

exe, photo = sys.argv[1], sys.argv[2]
port = 8791
home = Path(tempfile.mkdtemp(prefix="anhbia_thử_dữ_liệu_"))  # tên có dấu: như tài khoản Windows "Nguyễn"
base = f"http://127.0.0.1:{port}"


def get(path, raw=False):
    with urllib.request.urlopen(base + path, timeout=30) as r:
        data = r.read()
    return data if raw else json.loads(data)


def post_file(path, file, fields):
    b = uuid.uuid4().hex
    body = b""
    for k, v in fields.items():
        body += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    body += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="nen.jpg"\r\n'
             f"Content-Type: image/jpeg\r\n\r\n").encode() + Path(file).read_bytes() + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(base + path, body, {"Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def check(what, cond, detail=""):
    print(("ĐẠT   " if cond else "LỖI   ") + what + (f"  {detail}" if detail else ""), flush=True)
    if not cond:
        log = home / "anhbia.log"
        print(log.read_text(encoding="utf-8", errors="replace")[-4000:] if log.exists() else "(không có nhật ký)")
        raise SystemExit(1)


proc = subprocess.Popen([exe, "--headless", "--port", str(port)], env={**os.environ, "ANHBIA_HOME": str(home)})
try:
    t0 = time.time()
    h = None
    while time.time() - t0 < 90 and h is None:
        try:
            h = get("/api/health")
        except OSError:
            time.sleep(0.5)
    check("Máy chủ app chạy", h and h.get("app") == "anh-bia", f"{time.time() - t0:.1f} giây")
    check("Không cần đăng nhập (bản một máy)", get("/api/auth/me")["auth"] is False)
    html = get("/", raw=True).decode()
    check("Có giao diện", "<div id=\"root\">" in html or "id=root" in html)
    asset = html.split('src="', 1)[1].split('"', 1)[0]
    check("Có mã giao diện (JS)", len(get(asset, raw=True)) > 100_000, asset)
    check("Danh mục tên bài mặc định", len(get("/api/thumbnails/catalog")["songs"]) > 10)
    seg = get("/api/thumbnails/segment-status")
    check("Tách nền bật, sẵn sàng tải model", seg["enabled"] and seg["ready"], seg["status"])
    t = post_file("/api/thumbnails", photo, {"name": "Mưa Chiều", "singer": "Thúy Lan"})
    check("Tạo ảnh bìa + tìm mặt (OpenCV)", t["id"] and len(t["faces"]) >= 1, f"{len(t['faces'])} mặt")
    t0 = time.time()
    while time.time() - t0 < 600:
        c = get(f"/api/thumbnails/{t['id']}")["cutout"]
        if c.get("status") in ("done", "error"):
            break
        time.sleep(2)
    check("Tự tải model + tách nền ca sĩ (onnxruntime)", c.get("status") == "done", json.dumps(c, ensure_ascii=False))
    check("Mặt nạ PNG tải được", get(c["url"], raw=True)[:4] == b"\x89PNG")
    check("Model lưu ở thư mục dữ liệu", (home / "data" / "models" / "isnet-general-use.onnx").is_file())
    print(f"Tách nền {c['seconds']} giây (gồm nạp model); khung người {c['bbox']}")
finally:
    proc.terminate()
    try:
        proc.wait(15)
    except subprocess.TimeoutExpired:
        proc.kill()
print("Bản đóng gói chạy tốt.")

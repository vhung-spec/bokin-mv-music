"""Ảnh bìa YouTube — bản chạy trên máy Windows (AnhBia.exe, đóng gói bằng PyInstaller: xem anhbia.spec).

Bấm AnhBia.exe:
  1. chạy máy chủ app (FastAPI) ngay trên máy, chỉ máy này truy cập được (127.0.0.1);
  2. mở app trong cửa sổ riêng của Microsoft Edge (chế độ --app, không thanh địa chỉ); không có Edge thì Chrome, rồi
     trình duyệt mặc định;
  3. hiện cửa sổ nhỏ "Ảnh bìa YouTube đang chạy": Mở app / Mở thư mục dữ liệu / Thoát.
Đóng cửa sổ app = thoát hẳn. Bấm AnhBia.exe lần nữa khi app đang chạy thì chỉ mở lại cửa sổ.

Dữ liệu (ảnh, thiết kế, model tách nền, khóa Claude nhập trong app, nhật ký) ở %LOCALAPPDATA%\\AnhBia
(đổi bằng biến ANHBIA_HOME). Cấu hình: config.toml trong thư mục đó — mặc định tắt đăng nhập vì chỉ máy này dùng.
Muốn cho cả phòng dùng chung qua mạng LAN: sửa config.toml (host = "0.0.0.0", [auth] enabled = true).

Tham số: --headless (chỉ chạy máy chủ, không cửa sổ — dùng để kiểm thử), --port N, --browser (mở bằng trình duyệt mặc định).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "Ảnh bìa YouTube"
FROZEN = getattr(sys, "frozen", False)
BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))  # chứa frontend/dist (+ anhbia khi đóng gói)

DESKTOP_CONFIG = """# Cấu hình app Ảnh bìa YouTube trên máy này (bản Windows). Sửa xong thì thoát app và mở lại.
# Đầy đủ các mục: xem config.example.toml đi kèm hoặc README.

[server]
host = "127.0.0.1"   # "0.0.0.0" = cho máy khác trong mạng LAN mở http://<ip-máy-này>:8010 (nhớ bật [auth])
port = 8010

[auth]
# Tắt đăng nhập vì chỉ máy này mở được app. Cho dùng chung qua LAN thì đặt true (lần đầu sẽ tạo tài khoản quản trị).
enabled = false

[segment]
# Tách nền ca sĩ: lần đầu tự tải model (~171 MB) về thư mục dữ liệu. Máy mạnh (RAM >= 16 GB) có thể dùng
# model = "birefnet-lite" cho tóc đẹp hơn (chậm hơn ~10 lần).
model = "isnet-general-use"
"""


def home() -> Path:
    base = os.environ.get("ANHBIA_HOME") or os.path.join(os.environ.get("LOCALAPPDATA") or Path.home(), "AnhBia")
    p = Path(base)
    (p / "data").mkdir(parents=True, exist_ok=True)
    return p


def setup_env(h: Path) -> Path:
    cfg = h / "config.toml"
    if not cfg.exists():
        cfg.write_text(DESKTOP_CONFIG, encoding="utf-8")
    os.environ["ANHBIA_ROOT"] = str(BUNDLE)
    os.environ["ANHBIA_CONFIG"] = str(cfg)
    os.environ["ANHBIA_DATA_DIR"] = str(h / "data")
    if FROZEN and str(BUNDLE) not in sys.path:
        sys.path.insert(0, str(BUNDLE))
    elif not FROZEN:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    return cfg


def setup_logging(h: Path) -> Path:
    log = h / "anhbia.log"
    if log.exists() and log.stat().st_size > 5 * 1024 * 1024:
        log.replace(h / "anhbia.log.1")
    f = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - mở suốt thời gian chạy
    if sys.stdout is None or FROZEN:  # bản exe không có cửa sổ dòng lệnh: stdout = None
        sys.stdout = f
        sys.stderr = f
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(f)], force=True)
    return log


def health(port: int, timeout: float = 1.0) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception:  # noqa: BLE001
        return None


def port_free(host: str, port: int) -> bool:
    s = socket.socket()
    if os.name != "nt":  # như uvicorn: cổng còn TIME_WAIT vẫn dùng được (Windows: REUSEADDR cho chiếm cổng đang dùng)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def pick_port(host: str, want: int) -> tuple[int, bool]:
    """(cổng, đã có app đang chạy ở cổng đó)."""
    h = health(want)
    if h and h.get("app") == "anh-bia":
        return want, True
    if port_free(host, want):
        return want, False
    s = socket.socket()
    s.bind((host, 0))
    p = s.getsockname()[1]
    s.close()
    return p, False


def find_browser() -> str | None:
    cands = []
    for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands += [Path(base) / "Microsoft/Edge/Application/msedge.exe", Path(base) / "Google/Chrome/Application/chrome.exe"]
    for c in cands:
        if c.is_file():
            return str(c)
    for name in ("msedge", "google-chrome", "chromium", "chromium-browser"):
        w = shutil.which(name)
        if w:
            return w
    return None


def open_window(url: str, h: Path, prefer_browser: bool) -> subprocess.Popen | None:
    """Cửa sổ app riêng (Edge / Chrome --app, hồ sơ riêng để biết khi nào cửa sổ đóng). Không được thì trình duyệt mặc định."""
    exe = None if prefer_browser else find_browser()
    if exe:
        try:
            flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
            return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={h / 'cua-so'}", "--no-first-run",
                                     "--no-default-browser-check", "--window-size=1500,920"], creationflags=flags)
        except OSError:
            logging.exception("Không mở được %s", exe)
    webbrowser.open(url)
    return None


class Server:
    def __init__(self, host: str, port: int):
        import uvicorn

        from anhbia.main import app
        self.server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_config=None, access_log=False))
        self.thread = threading.Thread(target=self.server.run, name="anhbia-server", daemon=True)

    def start(self, port: int, timeout: float = 60) -> bool:
        self.thread.start()
        end = time.time() + timeout
        while time.time() < end and self.thread.is_alive():
            if health(port, 0.5):
                return True
            time.sleep(0.2)
        return False

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)


def panel(url: str, h: Path, log: Path, win: subprocess.Popen | None, prefer_browser: bool, srv: Server) -> None:
    """Cửa sổ điều khiển nhỏ (Tkinter có sẵn trong Python)."""
    import tkinter as tk
    from tkinter import ttk
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    root = tk.Tk()
    root.title(APP_NAME)
    root.resizable(False, False)
    ico = BUNDLE / "anhbia.ico"
    if ico.is_file():
        try:
            root.iconbitmap(str(ico))
        except tk.TclError:
            pass
    frm = ttk.Frame(root, padding=16)
    frm.grid()
    ttk.Label(frm, text=f"{APP_NAME} đang chạy", font=("Segoe UI", 13, "bold")).grid(column=0, row=0, columnspan=3, sticky="w")
    ttk.Label(frm, text=f"Địa chỉ: {url}\nDữ liệu: {h}\nĐóng cửa sổ app hoặc bấm Thoát để tắt hẳn.",
              justify="left").grid(column=0, row=1, columnspan=3, sticky="w", pady=(6, 12))
    state = {"win": win, "opened": time.time()}

    def reopen():
        state["win"] = open_window(url, h, prefer_browser)
        state["opened"] = time.time()

    def open_dir():
        if os.name == "nt":
            os.startfile(str(h))  # noqa: S606
        else:
            webbrowser.open(h.as_uri())

    def quit_all():
        w = state["win"]
        if w and w.poll() is None:
            w.terminate()
        root.destroy()

    ttk.Button(frm, text="Mở app", command=reopen).grid(column=0, row=2, padx=(0, 8))
    ttk.Button(frm, text="Mở thư mục dữ liệu", command=open_dir).grid(column=1, row=2, padx=(0, 8))
    ttk.Button(frm, text="Thoát", command=quit_all).grid(column=2, row=2)
    root.protocol("WM_DELETE_WINDOW", quit_all)

    def watch():
        w = state["win"]
        # cửa sổ app đóng -> thoát hẳn (trừ khi tiến trình trả về ngay: trình duyệt giao cho cửa sổ đang mở sẵn)
        if w and w.poll() is not None and time.time() - state["opened"] > 8:
            quit_all()
            return
        if not srv.thread.is_alive():
            ttk.Label(frm, text=f"Máy chủ app đã dừng — xem nhật ký {log}", foreground="#b00").grid(column=0, row=3, columnspan=3)
        root.after(1000, watch)

    if win:  # có cửa sổ app thì thu nhỏ bảng điều khiển xuống thanh tác vụ
        root.iconify()
    root.after(1000, watch)
    root.mainloop()


def error_box(msg: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror(APP_NAME, msg)
        r.destroy()
    except Exception:  # noqa: BLE001
        print(msg, file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=APP_NAME)
    ap.add_argument("--headless", action="store_true", help="chỉ chạy máy chủ, không mở cửa sổ")
    ap.add_argument("--browser", action="store_true", help="mở bằng trình duyệt mặc định thay vì cửa sổ app")
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()

    h = home()
    setup_env(h)
    log = setup_logging(h)
    from anhbia.config import get_settings
    s = get_settings()
    host = str(s.get("server", "host") or "127.0.0.1")
    port, running = pick_port("127.0.0.1" if host == "0.0.0.0" else host, a.port or int(s.get("server", "port") or 8010))
    url = f"http://127.0.0.1:{port}/"
    if running:  # đã có app đang chạy: chỉ mở cửa sổ
        if not a.headless:
            open_window(url, h, a.browser)
        return 0
    logging.info("Khởi động %s ở %s, dữ liệu %s", APP_NAME, url, h)
    try:
        srv = Server(host, port)
        ok = srv.start(port)
    except Exception as e:  # noqa: BLE001
        logging.exception("Không khởi động được máy chủ")
        error_box(f"Không khởi động được app: {e}\n\nNhật ký: {log}")
        return 1
    if not ok:
        error_box(f"Máy chủ app không chạy được.\n\nNhật ký: {log}")
        return 1
    if a.headless:
        print(f"READY {url}", flush=True)
        try:
            while srv.thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        srv.stop()
        return 0
    win = open_window(url, h, a.browser)
    try:
        panel(url, h, log, win, a.browser, srv)
    finally:
        srv.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Ảnh bìa YouTube — bản chạy trên máy Windows (AnhBia.exe, đóng gói bằng PyInstaller: xem anhbia.spec).

Bấm AnhBia.exe:
  1. hiện cửa sổ nhỏ "Ảnh bìa YouTube" (đang khởi động… / đang chạy: Mở app / Mở thư mục dữ liệu / Thoát);
  2. chạy máy chủ app (FastAPI) ngay trên máy, chỉ máy này truy cập được (127.0.0.1);
  3. mở app trong cửa sổ riêng của Microsoft Edge (chế độ --app, không thanh địa chỉ); không có Edge thì Chrome, rồi
     trình duyệt mặc định.
Đóng cửa sổ app: máy chủ vẫn chạy (bấm AnhBia.exe hoặc "Mở app" để mở lại); không còn cửa sổ app nào ~15 phút thì tự
tắt. Bấm "Thoát" để tắt ngay. Chỉ một bản chạy một lúc: bấm AnhBia.exe lần nữa chỉ mở lại cửa sổ app.

Dữ liệu (ảnh, thiết kế, model tách nền, khóa Claude nhập trong app, nhật ký) ở %LOCALAPPDATA%\\AnhBia
(đổi bằng biến ANHBIA_HOME). Cấu hình: config.toml trong thư mục đó — mặc định tắt đăng nhập vì chỉ máy này dùng.
Muốn cho cả phòng dùng chung qua mạng LAN: sửa config.toml (host = "0.0.0.0" VÀ [auth] enabled = true).

Tham số: --headless (chỉ chạy máy chủ, không cửa sổ — dùng để kiểm thử), --port N, --browser (mở bằng trình duyệt
mặc định), --selftest-ui (mở bảng điều khiển + máy chủ rồi tự thoát sau vài giây, không mở trình duyệt — kiểm thử CI).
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
MUTEX = "AnhBiaRunning"   # trùng AppMutex trong installer.iss: bộ cài / gỡ cài biết app đang chạy
IDLE_QUIT = 15 * 60       # không còn cửa sổ app nào (giao diện gọi /api/ping mỗi phút) quá lâu thì tự tắt
FROZEN = getattr(sys, "frozen", False)
BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))  # chứa frontend/dist (+ anhbia khi đóng gói)
log = logging.getLogger("anhbia.desktop")

DESKTOP_CONFIG = """# Cấu hình app Ảnh bìa YouTube trên máy này (bản Windows). Sửa xong thì thoát app và mở lại.
# Đầy đủ các mục: xem config.example.toml trong thư mục cài app (_internal) hoặc README.

[server]
host = "127.0.0.1"   # "0.0.0.0" = cho máy khác trong mạng LAN mở http://<ip-máy-này>:8010 (BẮT BUỘC bật [auth])
port = 8010

[auth]
# Tắt đăng nhập vì chỉ máy này mở được app. Cho dùng chung qua LAN thì đặt true (lần đầu sẽ tạo tài khoản quản trị).
enabled = false

[segment]
# Tách nền ca sĩ: lần đầu tự tải model (~171 MB) về thư mục dữ liệu. Máy mạnh (RAM >= 16 GB) có thể dùng
# model = "birefnet-lite" cho tóc đẹp hơn (chậm hơn ~10 lần).
model = "isnet-general-use"
# -1 = dùng nửa số lõi CPU cho tách nền, chừa phần còn lại cho trình duyệt: kéo chữ không bị giật trong vài giây máy
# đang tách nền (đo trên máy 4 lõi: giật 0,7 giây -> 0,2 giây; tách nền 2,0 -> 2,7 giây). 0 = dùng hết các lõi.
threads = -1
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
    log_file = h / "anhbia.log"
    try:  # chỉ bản chạy chính mới xoay nhật ký; tệp đang mở ở chỗ khác thì thôi
        if log_file.exists() and log_file.stat().st_size > 5 * 1024 * 1024:
            log_file.replace(h / "anhbia.log.1")
    except OSError:
        pass
    f = open(log_file, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - mở suốt thời gian chạy
    if sys.stdout is None or FROZEN:  # bản exe không có cửa sổ dòng lệnh: stdout = None
        sys.stdout = f
        sys.stderr = f
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(f)], force=True)
    return log_file


# ---------------------------------------------------------------- một bản chạy

class SingleInstance:
    """Một bản chạy cho mỗi thư mục dữ liệu. Windows: mutex có tên (thêm mutex chung MUTEX cho bộ cài biết app đang
    chạy). Máy khác: khóa tệp."""

    def __init__(self, h: Path):
        self.first = True
        self._keep: list = []
        if os.name == "nt":
            import ctypes
            import hashlib
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateMutexW.restype = ctypes.c_void_p
            k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
            self._keep.append(k32.CreateMutexW(None, False, MUTEX))
            name = "AnhBia-" + hashlib.sha1(str(h.resolve()).lower().encode()).hexdigest()[:16]
            self._keep.append(k32.CreateMutexW(None, False, name))
            self.first = ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
        else:
            import fcntl
            self._f = open(h / ".lock", "w")  # noqa: SIM115 - giữ suốt thời gian chạy
            try:
                fcntl.flock(self._f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                self.first = False


def port_file(h: Path) -> Path:
    return h / "port"


_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # máy công ty có proxy: 127.0.0.1 đi thẳng


def health(port: int, timeout: float = 1.0, host: str = "127.0.0.1") -> dict | None:
    try:
        with _NO_PROXY.open(f"http://{host}:{port}/api/health", timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception:  # noqa: BLE001
        return None


def running_port(h: Path, wait: float) -> int | None:
    """Cổng của bản đang chạy (bản đó ghi vào tệp port khi sẵn sàng); đang khởi động thì chờ tối đa wait giây."""
    end = time.time() + wait
    while True:
        try:
            p = int(port_file(h).read_text().strip())
            hh = health(p)
            if hh and hh.get("app") == "anh-bia":
                return p
        except (OSError, ValueError):
            pass
        if time.time() > end:
            return None
        time.sleep(0.5)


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


def pick_port(host: str, want: int) -> int:
    if port_free(host, want):
        return want
    s = socket.socket()
    s.bind((host, 0))
    p = s.getsockname()[1]
    s.close()
    log.warning("Cổng %s đang bị chương trình khác dùng — chạy ở cổng %s", want, p)
    return p


# ---------------------------------------------------------------- cửa sổ app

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


WIN_W, WIN_H = 1500, 920  # cỡ cửa sổ app mong muốn (DIP); màn hình nhỏ hơn thì mở phóng to


def work_area() -> tuple[int, int, int, int] | None:
    """Vùng làm việc của màn hình chính (trừ thanh tác vụ), đơn vị DIP như cờ --window-size của Edge / Chrome."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        u32 = ctypes.windll.user32
        if not u32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):  # SPI_GETWORKAREA (pixel thật: app có DPI awareness)
            return None
        try:
            dpi = u32.GetDpiForSystem()
        except AttributeError:  # Windows cũ
            hdc = u32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 90)  # LOGPIXELSY
            u32.ReleaseDC(0, hdc)
        k = 96 / (dpi or 96)
        return round(r.left * k), round(r.top * k), round((r.right - r.left) * k), round((r.bottom - r.top) * k)
    except Exception:  # noqa: BLE001 — không đọc được thì để trình duyệt tự chọn
        log.debug("Không đọc được vùng làm việc màn hình", exc_info=True)
        return None


def window_flags(wa: tuple[int, int, int, int] | None) -> list[str]:
    """Cửa sổ vừa màn hình: đủ chỗ thì 1500×920 giữa màn hình, không thì mở phóng to. Bản cũ luôn mở 1500×920 nên
    trên màn 1366×768 / 1920×1080 phóng 125% phần dưới app nằm khuất sau thanh tác vụ (ngoài màn hình)."""
    if not wa:
        return ["--start-maximized"]
    x, y, w, h = wa
    if w < WIN_W + 40 or h < WIN_H + 40:
        return ["--start-maximized"]
    return [f"--window-size={WIN_W},{WIN_H}", f"--window-position={x + (w - WIN_W) // 2},{y + (h - WIN_H) // 2}"]


def fix_saved_placement(profile: Path) -> bool:
    """Edge nhớ vị trí / cỡ cửa sổ app lần trước (kể cả khi tràn ra ngoài màn hình do bản cũ). Cửa sổ đã lưu không
    nằm trọn trong vùng làm việc lúc lưu thì đặt lại thành phóng to, khung kẹp vào vùng làm việc. Trả về True nếu có sửa."""
    pref = profile / "Default" / "Preferences"
    try:
        data = json.loads(pref.read_text(encoding="utf-8"))
        places = (data.get("browser") or {}).get("app_window_placement") or {}
    except (OSError, ValueError, AttributeError):
        return False
    changed = False
    for v in places.values() if isinstance(places, dict) else []:
        try:
            wl, wt, wr, wb = (int(v[f"work_area_{k}"]) for k in ("left", "top", "right", "bottom"))
            l, t, r, b = (int(v[k]) for k in ("left", "top", "right", "bottom"))
        except (KeyError, TypeError, ValueError):
            continue
        if wr <= wl or wb <= wt or (wl <= l and wt <= t and r <= wr and b <= wb):
            continue
        w, hh = min(r - l, wr - wl), min(b - t, wb - wt)
        l, t = min(max(l, wl), wr - w), min(max(t, wt), wb - hh)
        v.update(left=l, top=t, right=l + w, bottom=t + hh, maximized=True)
        changed = True
    if changed:
        try:
            tmp = pref.with_suffix(".anhbia-tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, pref)
            log.info("Đã chỉnh cỡ cửa sổ app đã lưu cho vừa màn hình")
        except OSError:
            log.debug("Không ghi được Preferences của cửa sổ app", exc_info=True)
            return False
    return changed


def open_window(url: str, h: Path, prefer_browser: bool) -> None:
    """Cửa sổ app riêng (Edge / Chrome --app, hồ sơ riêng). Không được thì trình duyệt mặc định.
    Không theo dõi tiến trình trình duyệt (Edge hay giao việc cho tiến trình đang chạy rồi thoát ngay): biết cửa sổ
    còn mở hay không nhờ giao diện gọi /api/ping."""
    exe = None if prefer_browser else find_browser()
    if exe:
        try:
            flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
            fix_saved_placement(h / "cua-so")
            subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={h / 'cua-so'}", "--no-first-run",
                              "--no-default-browser-check", "--hide-crash-restore-bubble", *window_flags(work_area())],
                             creationflags=flags, close_fds=True)
            return
        except OSError:
            log.exception("Không mở được %s", exe)
    webbrowser.open(url)


# ---------------------------------------------------------------- máy chủ

class Server:
    def __init__(self, host: str, port: int, local: str = "127.0.0.1"):
        import uvicorn

        from anhbia.main import app
        self.app = app
        app.state.last_client = time.time()
        self.port = port
        self.local = local
        self.server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_config=None, access_log=False))
        self.thread = threading.Thread(target=self.server.run, name="anhbia-server", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def ready(self) -> bool:
        return bool(health(self.port, 0.5, self.local))

    def wait(self, timeout: float = 90) -> bool:
        end = time.time() + timeout
        while time.time() < end and self.thread.is_alive():
            if self.ready():
                return True
            time.sleep(0.2)
        return False

    def idle(self) -> float:
        return time.time() - getattr(self.app.state, "last_client", time.time())

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)


# ---------------------------------------------------------------- bảng điều khiển

def panel(srv: Server, url: str, h: Path, log_file: Path, a: argparse.Namespace, port_path: Path) -> int:
    """Cửa sổ nhỏ (Tkinter có sẵn trong Python): hiện ngay lúc bấm exe, báo đang khởi động / đang chạy / lỗi."""
    import tkinter as tk
    from tkinter import messagebox, ttk
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            log.debug("Không bật được DPI awareness")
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
    title = ttk.Label(frm, text=f"{APP_NAME} đang khởi động…", font=("Segoe UI", 13, "bold"))
    title.grid(column=0, row=0, columnspan=3, sticky="w")
    body = ttk.Label(frm, text=f"Lần đầu mở có thể mất tới nửa phút.\nDữ liệu: {h}", justify="left")
    body.grid(column=0, row=1, columnspan=3, sticky="w", pady=(6, 12))
    st = {"ready": False, "t0": time.time(), "code": 0}

    def open_app():
        if st["ready"]:
            open_window(url, h, a.browser)

    def open_dir():
        if os.name == "nt":
            os.startfile(str(h))  # noqa: S606
        else:
            webbrowser.open(h.as_uri())

    def quit_all(code: int = 0):
        st["code"] = code
        root.destroy()

    b_open = ttk.Button(frm, text="Mở app", command=open_app, state="disabled")
    b_open.grid(column=0, row=2, padx=(0, 8))
    ttk.Button(frm, text="Mở thư mục dữ liệu", command=open_dir).grid(column=1, row=2, padx=(0, 8))
    ttk.Button(frm, text="Thoát", command=quit_all).grid(column=2, row=2)
    root.protocol("WM_DELETE_WINDOW", quit_all)

    def tick():
        if not st["ready"]:
            if srv.ready():
                st["ready"] = True
                port_path.write_text(str(srv.port))
                log.info("Sẵn sàng ở %s", url)
                title.configure(text=f"{APP_NAME} đang chạy")
                body.configure(text=f"Địa chỉ: {url}\nDữ liệu: {h}\nĐóng cửa sổ app thì app vẫn chạy ngầm; bấm Thoát để"
                                    " tắt hẳn.")
                b_open.configure(state="normal")
                srv.app.state.last_client = time.time()
                if a.selftest_ui:
                    root.after(2000, quit_all)
                else:
                    open_window(url, h, a.browser)
                    root.iconify()
            elif not srv.thread.is_alive() or time.time() - st["t0"] > 120:
                log.error("Máy chủ app không khởi động được")
                messagebox.showerror(APP_NAME, f"Máy chủ app không chạy được.\n\nNhật ký: {log_file}")
                quit_all(1)
                return
        else:
            if not srv.thread.is_alive():
                messagebox.showerror(APP_NAME, f"Máy chủ app đã dừng bất thường.\n\nNhật ký: {log_file}")
                quit_all(1)
                return
            if srv.idle() > IDLE_QUIT:
                log.info("Không còn cửa sổ app nào %d phút — tự tắt", IDLE_QUIT // 60)
                quit_all()
                return
        root.after(500 if not st["ready"] else 5000, tick)

    srv.start()
    root.after(300, tick)
    root.mainloop()
    return st["code"]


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
    ap.add_argument("--selftest-ui", action="store_true", help="mở bảng điều khiển + máy chủ rồi tự thoát (kiểm thử)")
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()

    h = home()
    inst = SingleInstance(h)
    if not inst.first:  # đã có bản đang chạy (hoặc đang khởi động): chỉ mở lại cửa sổ app
        p = running_port(h, wait=120)
        if p and not a.headless:
            open_window(f"http://127.0.0.1:{p}/", h, a.browser)
        elif not p and not a.headless:
            error_box(f"{APP_NAME} đang chạy nhưng không trả lời.\nThoát bản đang chạy (hoặc khởi động lại máy) rồi mở lại.")
        return 0 if p else 1

    setup_env(h)
    log_file = setup_logging(h)
    pf = port_file(h)
    pf.unlink(missing_ok=True)
    try:
        from anhbia.config import get_settings
        s = get_settings()
    except Exception as e:  # noqa: BLE001 - cấu hình viết sai: báo rõ thay vì văng lỗi Python
        log.exception("Cấu hình lỗi")
        error_box(f"{e}\n\nSửa tệp {h / 'config.toml'} (hoặc xóa tệp đó để app tạo lại cấu hình mặc định) rồi mở lại.")
        return 1
    host = str(s.get("server", "host") or "127.0.0.1")
    if host not in ("127.0.0.1", "localhost", "::1") and not s.get("auth", "enabled", default=True):
        error_box(f"config.toml đang cho máy khác trong mạng mở app (host = \"{host}\") nhưng TẮT đăng nhập — ai trong "
                  f"mạng cũng sửa / xóa được dữ liệu.\n\nĐặt [auth] enabled = true (hoặc host = \"127.0.0.1\") trong\n"
                  f"{h / 'config.toml'}\nrồi mở lại app.")
        return 1
    local = "127.0.0.1" if host in ("0.0.0.0", "::", "localhost") else host
    port = pick_port(local, a.port or int(s.get("server", "port") or 8010))
    url = f"http://{local}:{port}/"
    log.info("Khởi động %s ở %s, dữ liệu %s", APP_NAME, url, h)
    try:
        srv = Server(host, port, local)
    except Exception as e:  # noqa: BLE001
        log.exception("Không khởi động được máy chủ")
        error_box(f"Không khởi động được app: {e}\n\nNhật ký: {log_file}")
        return 1
    try:
        if a.headless:
            srv.start()
            if not srv.wait():
                print("Máy chủ app không chạy được", file=sys.stderr, flush=True)
                return 1
            pf.write_text(str(port))
            print(f"READY {url}", flush=True)
            try:
                while srv.thread.is_alive():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                pass
            return 0
        return panel(srv, url, h, log_file, a, pf)
    finally:
        pf.unlink(missing_ok=True)
        srv.stop()
        log.info("Đã tắt")


if __name__ == "__main__":
    sys.exit(main())

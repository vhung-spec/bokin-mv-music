#!/usr/bin/env python3
"""Trình chạy Google Flow nền cho BOKIN MV Studio.

Chạy trên một máy có Google Chrome (máy chủ app hoặc một PC Windows). Dùng một hồ sơ Chrome RIÊNG đã đăng nhập
tài khoản Google có gói AI Pro/Ultra; mở Google Flow bằng Chrome chạy nền (không hiện giao diện), nhận việc tạo
ảnh/video từ app, tạo trong Flow bằng credit của gói, rồi gửi tệp kết quả về app.

Lệnh:
  login    mở Chrome (hiện cửa sổ) với hồ sơ riêng để đăng nhập Google một lần
  check    kiểm tra: đã đăng nhập chưa, mở được Flow chưa, thấy các nút cần dùng chưa (không tạo gì, không tốn credit)
  run      chạy nền: nhận việc từ app và làm liên tục (Ctrl+C để dừng)
  inspect  chụp màn hình + liệt kê nút/ô nhập của Flow để chỉnh selectors.json khi Flow đổi giao diện

Biến môi trường: BOKIN_SERVER (vd http://192.168.1.10:8000), BOKIN_FLOW_AGENT_TOKEN (giống trên máy chủ).

Lưu ý: tự động hóa trang web Flow không phải cách Google cung cấp chính thức (Flow không có API) — điều khoản của
Google không cho phép truy cập tự động, tài khoản có thể bị hạn chế. Nên dùng một tài khoản Google riêng cho việc này.
Trình chạy KHÔNG vượt kiểm tra chống bot: Google yêu cầu xác minh thì dừng nhận việc và báo về app.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from urllib.parse import urljoin

import httpx

VERSION = "1.0"
HERE = Path(__file__).resolve().parent


class NeedsLogin(Exception):
    pass


class NeedsAttention(Exception):
    pass


class UIMissing(Exception):
    """Không thấy nút/ô cần dùng (trước khi bấm Tạo: chưa tốn credit)."""


class FlowRejected(Exception):
    """Flow từ chối / lỗi sau khi bấm Tạo (chính sách, hết credit...)."""


class Cancelled(Exception):
    pass


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# =================================================================== máy chủ app

class Server:
    def __init__(self, url: str, token: str, agent_id: str):
        self.url = url.rstrip("/")
        self.agent_id = agent_id
        self.c = httpx.Client(base_url=self.url, headers={"X-Agent-Token": token}, timeout=60)

    def _post(self, path: str, **kw) -> dict:
        r = self.c.post(path, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"Máy chủ trả lỗi {r.status_code} ở {path}: {r.text[:200]}")
        return r.json()

    def hello(self, **info) -> None:
        self._post("/api/flow-agent/hello", json={"agent_id": self.agent_id, "version": VERSION,
                                                  "machine": platform.node(), **info})

    def claim(self) -> dict | None:
        return self._post("/api/flow-agent/claim", json={"agent_id": self.agent_id, "kinds": ["image", "video"]}).get("task")

    def state(self, tid: str, state: str | None = None, progress: float | None = None, message: str = "",
              flow_ref: str = "") -> bool:
        """Báo tiến độ; trả True nếu người dùng đã hủy việc trong app."""
        d = self._post(f"/api/flow-agent/tasks/{tid}/state", json={"state": state, "progress": progress,
                                                                   "message": message, "flow_ref": flow_ref})
        return bool(d.get("cancelled"))

    def download(self, url: str, dest: Path) -> Path:
        with self.c.stream("GET", url) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"Không tải được tệp đầu vào ({r.status_code})")
            with open(dest, "wb") as f:
                for ch in r.iter_bytes():
                    f.write(ch)
        return dest

    def result(self, tid: str, path: Path, meta: dict) -> None:
        with open(path, "rb") as f:
            self._post(f"/api/flow-agent/tasks/{tid}/result", files={"file": (path.name, f)},
                       data={"meta": json.dumps(meta, ensure_ascii=False)})

    def fail(self, tid: str, error: str, retry: bool = False, credits_maybe_spent: bool = False) -> None:
        self._post(f"/api/flow-agent/tasks/{tid}/fail", json={"error": error, "retry": retry,
                                                              "credits_maybe_spent": credits_maybe_spent})


# =================================================================== Chrome + Flow

def find_chrome(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit
    cands = []
    if sys.platform.startswith("win"):
        for base in (os.environ.get("PROGRAMFILES", r"C:\Program Files"), os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                     os.environ.get("LOCALAPPDATA", "")):
            cands.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    elif sys.platform == "darwin":
        cands.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    else:
        cands += [shutil.which(n) or "" for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")]
    return next((c for c in cands if c and os.path.exists(c)), None)


class FlowDriver:
    def __init__(self, profile: Path, mode: str = "offscreen", chrome: str | None = None, flow_url: str | None = None,
                 selectors: Path | None = None, state_file: Path | None = None):
        self.profile = profile
        self.mode = mode
        self.chrome = chrome
        self.sel = json.loads((selectors or HERE / "selectors.json").read_text(encoding="utf-8"))
        self.flow_url = flow_url or self.sel["flow_url"]
        self.state_file = state_file or profile.parent / f"{profile.name}_flow_state.json"  # theo từng hồ sơ Chrome
        self.pw = None
        self.ctx = None

    # ---------------------------------------------------------------- vòng đời
    def start(self):
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        args = ["--no-first-run", "--no-default-browser-check"]
        if self.mode == "offscreen":   # cửa sổ thật nhưng nằm ngoài màn hình: Flow chạy như trình duyệt thường
            args += ["--window-position=-32000,-32000", "--window-size=1600,1000"]
        kw = dict(user_data_dir=str(self.profile), headless=self.mode == "headless", accept_downloads=True,
                  viewport={"width": 1600, "height": 1000}, args=args, locale="vi-VN")
        exe = find_chrome(self.chrome)
        if exe:
            kw["executable_path"] = exe
        self.ctx = self.pw.chromium.launch_persistent_context(**kw)
        self.ctx.set_default_timeout(15000)
        return self

    def stop(self):
        try:
            if self.ctx:
                self.ctx.close()
        finally:
            if self.pw:
                self.pw.stop()
            self.ctx = self.pw = None

    @property
    def page(self):
        pages = [p for p in self.ctx.pages if not p.is_closed()]
        return pages[0] if pages else self.ctx.new_page()

    # ---------------------------------------------------------------- tìm phần tử
    def find(self, key: str, timeout: int = 4000, fmt: dict | None = None):
        from playwright.sync_api import TimeoutError as PWTimeout
        cands = self.sel.get(key) or []
        if not cands:
            return None
        per = max(300, timeout // len(cands))
        for c in cands:
            if fmt:
                c = c.format(**fmt)
            loc = self.page.locator(c).first
            try:
                loc.wait_for(state="visible", timeout=per)
                return loc
            except PWTimeout:
                continue
            except Exception:  # noqa: BLE001 (selector sai cú pháp…)
                continue
        return None

    def must(self, key: str, timeout: int = 8000, what: str = ""):
        loc = self.find(key, timeout)
        if loc is None:
            raise UIMissing(f"Không thấy {what or key} trên Flow — có thể Flow đã đổi giao diện; chạy 'inspect' và sửa selectors.json ({key})")
        return loc

    def count_visible(self, key: str) -> int:
        n = 0
        for c in self.sel.get(key) or []:
            try:
                loc = self.page.locator(c)
                n += sum(1 for i in range(min(loc.count(), 20)) if loc.nth(i).is_visible())
            except Exception:  # noqa: BLE001
                pass
        return n

    def text_of(self, key: str) -> str:
        loc = self.find(key, 800)
        try:
            return (loc.inner_text(timeout=1000) if loc else "").strip()[:300]
        except Exception:  # noqa: BLE001
            return ""

    # ---------------------------------------------------------------- Flow
    def _state(self) -> dict:
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}

    def _save_state(self, d: dict):
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")

    def check_page(self):
        p = self.page
        if "accounts.google.com" in p.url or self.find("signed_out", 2500):
            raise NeedsLogin("Chưa đăng nhập Google trong hồ sơ của trình chạy — chạy lệnh 'login'")
        if self.find("human_check", 800):
            raise NeedsAttention("Google yêu cầu xác minh (chống bot) — chạy lệnh 'login', xử lý trong cửa sổ Chrome rồi chạy lại")

    def open_flow(self):
        self.page.goto(self.flow_url, wait_until="domcontentloaded", timeout=60000)
        self.page.wait_for_timeout(2500)
        self.check_page()

    def ensure_project(self, name: str):
        st = self._state()
        url = (st.get("projects") or {}).get(name)
        if url:
            try:
                self.page.goto(url, wait_until="domcontentloaded", timeout=60000)
                self.page.wait_for_timeout(2000)
                self.check_page()
                if self.find("prompt_box", 6000):
                    return
            except (NeedsLogin, NeedsAttention):
                raise
            except Exception as e:  # noqa: BLE001 (dự án đã bị xóa / link hỏng -> tạo dự án mới)
                log("Không mở được dự án đã lưu, tạo dự án mới:", type(e).__name__)
            st.get("projects", {}).pop(name, None)
            self._save_state(st)
        self.open_flow()
        btn = self.find("new_project", 8000)
        if btn is None:
            if self.find("prompt_box", 2000):
                return  # đã ở trong một dự án
            raise UIMissing("Không thấy nút 'New project' trên Flow (sửa selectors.json: new_project)")
        before = self.page.url
        btn.click()
        try:
            self.page.wait_for_url(lambda u: u != before, timeout=20000)
        except Exception:  # noqa: BLE001
            pass
        self.must("prompt_box", 20000, "ô nhập prompt")
        st.setdefault("projects", {})[name] = self.page.url
        self._save_state(st)

    def set_mode(self, kind: str):
        key = "mode_frames_to_video" if kind == "video" else "mode_create_image"
        opt = self.find(key, 1500)
        if opt is None:
            menu = self.find("mode_menu", 5000)
            if menu is None:
                raise UIMissing(f"Không thấy menu chế độ của Flow (sửa selectors.json: mode_menu / {key})")
            menu.click()
            opt = self.must(key, 6000, "lựa chọn chế độ " + ("Frames to Video" if kind == "video" else "Create Image"))
        opt.click()
        self.page.wait_for_timeout(800)

    def upload(self, slot_key: str, path: Path):
        from playwright.sync_api import TimeoutError as PWTimeout
        p = self.page
        slot = self.find(slot_key, 5000)
        done = False
        if slot is not None:
            try:
                with p.expect_file_chooser(timeout=4000) as fc:
                    slot.click()
                fc.value.set_files(str(path))
                done = True
            except PWTimeout:
                opt = self.find("upload_option", 3000)
                if opt is not None:
                    with p.expect_file_chooser(timeout=6000) as fc:
                        opt.click()
                    fc.value.set_files(str(path))
                    done = True
        if not done:
            inp = p.locator("input[type=file]")
            if inp.count() == 0:
                raise UIMissing(f"Không thấy chỗ tải ảnh lên ({slot_key})")
            inp.last.set_input_files(str(path))
        crop = self.find("crop_save", 5000)
        if crop is not None:
            crop.click()
        p.wait_for_timeout(1500)

    def configure(self, model: str = ""):
        btn = self.find("settings_button", 2500)
        if btn is None:
            return
        btn.click()
        for key in ("aspect_16_9", "outputs_one"):
            o = self.find(key, 1500)
            if o is not None:
                try:
                    o.click()
                except Exception:  # noqa: BLE001
                    pass
        if model:
            o = self.find("model_option", 1500, {"model": re.escape(model)})
            if o is not None:
                o.click()
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(400)

    def fill_prompt(self, text: str):
        box = self.must("prompt_box", 10000, "ô nhập prompt")
        tag = box.evaluate("e => e.tagName.toLowerCase()")
        if tag in ("textarea", "input"):
            box.fill(text)
        else:
            box.click()
            self.page.keyboard.press("Control+A")
            self.page.keyboard.insert_text(text)

    def media_srcs(self, kind: str) -> list[str]:
        out: list[str] = []
        for c in self.sel["result_video" if kind == "video" else "result_image"]:
            try:
                srcs = self.page.locator(c).evaluate_all(
                    """(els, kind) => els.filter(e => {
                          if (kind === 'image') return (e.naturalWidth || 0) >= 400;
                          return true;
                       }).map(e => e.currentSrc || e.src || (e.querySelector('source') || {}).src || '')
                         .filter(s => s && !s.startsWith('data:image/svg'))""", kind)
                out += [s for s in srcs if s not in out]
            except Exception:  # noqa: BLE001
                pass
        return out

    def wait_result(self, kind: str, before: set[str], err_before: int, timeout: float, progress_cb) -> str:
        t0 = time.time()
        last = -1
        while time.time() - t0 < timeout:
            new = [s for s in self.media_srcs(kind) if s not in before]
            if new:
                self.page.wait_for_timeout(1500)  # để phần tử nạp xong nguồn
                new = [s for s in self.media_srcs(kind) if s not in before] or new
                return new[0]
            if self.find("credits_out", 300):
                raise FlowRejected("Hết credit gói Google AI (Flow báo không đủ tín dụng)")
            if self.count_visible("error_texts") > err_before:
                raise FlowRejected("Flow báo lỗi: " + (self.text_of("error_texts") or "không tạo được"))
            if self.find("human_check", 200):
                raise NeedsAttention("Google yêu cầu xác minh giữa chừng")
            pct = self.text_of("progress_text")
            m = re.match(r"(\d{1,3})%", pct)
            el = int(time.time() - t0)
            if m and int(m.group(1)) != last:
                last = int(m.group(1))
                progress_cb(min(0.9, 0.3 + 0.6 * last / 100), f"Flow đang tạo {last}% ({el}s)")
            elif el % 15 == 0:
                progress_cb(min(0.9, 0.3 + el / (timeout * 1.2)), f"Flow đang tạo… ({el}s)")
            time.sleep(1.5)
        raise FlowRejected(f"Quá {int(timeout)} giây chưa thấy kết quả trong Flow — xem trực tiếp trong dự án Flow")

    def fetch(self, src: str, out_dir: Path, kind: str) -> Path:
        if src.startswith("data:"):
            head, b64 = src.split(",", 1)
            raw, ctype = base64.b64decode(b64), head[5:].split(";")[0]
        elif src.startswith("blob:"):
            data_url = self.page.evaluate("""async (u) => { const r = await fetch(u); const b = await r.blob();
                return await new Promise(res => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.readAsDataURL(b); }); }""", src)
            head, b64 = data_url.split(",", 1)
            raw, ctype = base64.b64decode(b64), head[5:].split(";")[0]
        else:
            src = urljoin(self.page.url, src)
            r = self.ctx.request.get(src, timeout=180000)
            if not r.ok:
                raise FlowRejected(f"Không tải được kết quả từ Flow ({r.status})")
            raw, ctype = r.body(), (r.headers.get("content-type") or "").split(";")[0]
        if len(raw) < 1000:
            raise FlowRejected("Tệp kết quả từ Flow rỗng")
        ext = {"video/mp4": ".mp4", "video/webm": ".webm", "image/png": ".png", "image/jpeg": ".jpg",
               "image/webp": ".webp"}.get(ctype) or (".mp4" if kind == "video" else ".png")
        out = out_dir / f"flow_result{ext}"
        out.write_bytes(raw)
        return out

    # ---------------------------------------------------------------- một việc
    def run_task(self, task: dict, inputs: list[tuple[dict, Path]], report, work: Path) -> tuple[Path, str]:
        kind = task["kind"]
        report("running", 0.05, "Đang mở dự án trong Google Flow")
        self.ensure_project(task.get("project_name") or "BOKIN MV")
        self.set_mode(kind)
        report("running", 0.12, "Đang tải ảnh lên Flow")
        for meta, path in inputs:
            self.upload("first_frame_slot" if meta["role"] == "first_frame" else "ingredient_slot", path)
        self.configure(task.get("model") or "")
        self.fill_prompt(task["prompt"])
        before = set(self.media_srcs(kind))
        err_before = self.count_visible("error_texts")
        gen = self.must("generate", 8000, "nút Tạo/Generate")
        if report(None, 0.18, "Sắp bấm Tạo trong Flow"):   # còn hủy được: chưa tốn credit
            raise Cancelled()
        report("submitting", 0.2, "Đang bấm Tạo trong Flow")
        gen.click()
        report("submitted", 0.25, "Flow đã nhận yêu cầu", flow_ref=self.page.url)
        src = self.wait_result(kind, before, err_before, 900 if kind == "video" else 300,
                               lambda pr, msg: report(None, pr, msg))
        report(None, 0.92, "Đang lấy tệp kết quả từ Flow")
        path = self.fetch(src, work, kind)
        return path, self.page.url


# =================================================================== lệnh

def profile_dir(a) -> Path:
    p = Path(a.profile or (Path.home() / "BokinFlowAgent" / "chrome-profile")).expanduser().resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def cmd_login(a):
    prof = profile_dir(a)
    chrome = find_chrome(a.chrome)
    url = a.flow_url or json.loads((HERE / "selectors.json").read_text(encoding="utf-8"))["flow_url"]
    print(f"Hồ sơ Chrome của trình chạy: {prof}")
    print("1) Đăng nhập tài khoản Google có gói Google AI Pro/Ultra trong cửa sổ Chrome sắp mở.")
    print("2) Mở Google Flow, đồng ý điều khoản nếu được hỏi, tạo thử 1 dự án trống.")
    print("3) ĐÓNG cửa sổ Chrome đó để hoàn tất.\n")
    if chrome and not a.playwright_login:
        # Chrome bình thường (không điều khiển tự động) để người dùng tự đăng nhập Google
        subprocess.Popen([chrome, f"--user-data-dir={prof}", "--no-first-run", "--no-default-browser-check", url]).wait()
    else:
        d = FlowDriver(prof, "visible", a.chrome, a.flow_url).start()
        d.page.goto(url)
        print("Đang chờ đóng cửa sổ…")
        while d.ctx.pages:
            time.sleep(1)
        d.stop()
    return cmd_check(a)


def cmd_check(a):
    d = FlowDriver(profile_dir(a), a.mode, a.chrome, a.flow_url).start()
    ok = True
    try:
        d.open_flow()
        print("✓ Đã đăng nhập Google, mở được Flow")
        c = d.text_of("credits_text")
        if c:
            print("  Credit:", c)
        for key in ("new_project", "mode_menu", "prompt_box", "generate", "settings_button"):
            found = d.find(key, 3000) is not None
            print(("✓" if found else "✗"), key)
            ok &= found or key in ("mode_menu", "settings_button", "new_project")
    except (NeedsLogin, NeedsAttention) as e:
        print("✗", e)
        ok = False
    finally:
        d.stop()
    return 0 if ok else 1


def cmd_inspect(a):
    d = FlowDriver(profile_dir(a), a.mode, a.chrome, a.flow_url).start()
    out = Path(a.out or ".").resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        d.page.goto(a.url or d.flow_url, wait_until="domcontentloaded", timeout=60000)
        d.page.wait_for_timeout(int(a.wait * 1000))
        items = d.page.evaluate("""() => Array.from(document.querySelectorAll(
              'button,a,[role],input,textarea,select,[contenteditable=true],video,img')).filter(e => {
                const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; }).slice(0, 400).map(e => ({
              tag: e.tagName.toLowerCase(), role: e.getAttribute('role') || '', aria: e.getAttribute('aria-label') || '',
              text: (e.innerText || '').trim().slice(0, 80), placeholder: e.getAttribute('placeholder') || '',
              type: e.getAttribute('type') || '', src: (e.currentSrc || e.src || '').slice(0, 120) }))""")
        ts = time.strftime("%Y%m%d-%H%M%S")
        (out / f"flow_inspect_{ts}.json").write_text(json.dumps({"url": d.page.url, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
        d.page.screenshot(path=str(out / f"flow_inspect_{ts}.png"), full_page=True)
        print(f"Đã lưu {out / f'flow_inspect_{ts}.json'} và ảnh chụp .png ({len(items)} phần tử). Lưu ý: tệp có thể chứa tên/email tài khoản.")
    finally:
        d.stop()


def process(server: Server, d: FlowDriver, task: dict) -> None:
    tid = task["id"]
    log(f"Nhận việc {tid}: {task['kind']} {task.get('scene_code', '')}")
    work = Path(tempfile.mkdtemp(prefix="bokin_flow_"))
    submitted = {"v": False}

    def report(state, progress=None, message="", flow_ref=""):
        if state in ("submitting", "submitted"):
            submitted["v"] = True
        return server.state(tid, state, progress, message, flow_ref)

    try:
        inputs = []
        for i, inp in enumerate(task.get("inputs") or []):
            dest = work / f"{i}_{re.sub(r'[^A-Za-z0-9._-]', '_', inp['name'])}"
            inputs.append((inp, server.download(inp["url"], dest)))
        if report("running", 0.02, "Trình chạy đang chuẩn bị"):
            raise Cancelled()
        path, ref = d.run_task(task, inputs, report, work)
        server.result(tid, path, {"flow_ref": ref})
        log(f"Xong việc {tid}: {path.name} ({path.stat().st_size // 1024} KB)")
    except Cancelled:
        server.fail(tid, "Đã hủy trong app trước khi bấm Tạo (không tốn credit)")
    except UIMissing as e:
        server.fail(tid, str(e), credits_maybe_spent=submitted["v"])
        log("✗", e)
    except FlowRejected as e:
        server.fail(tid, str(e), credits_maybe_spent=True)
        log("✗", e)
    except (NeedsLogin, NeedsAttention) as e:
        if submitted["v"]:
            server.fail(tid, str(e), credits_maybe_spent=True)
        else:
            server.fail(tid, str(e), retry=True)  # chưa tạo gì: trả việc về hàng chờ
        raise
    except Exception as e:  # noqa: BLE001
        log("✗ lỗi:", e)
        traceback.print_exc()
        server.fail(tid, f"Lỗi trình chạy: {type(e).__name__}: {e}"[:900], retry=not submitted["v"],
                    credits_maybe_spent=submitted["v"])
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_run(a):
    server_url = a.server or os.environ.get("BOKIN_SERVER")
    token = a.token or os.environ.get("BOKIN_FLOW_AGENT_TOKEN")
    if not server_url or not token:
        print("Cần --server (hoặc BOKIN_SERVER) và BOKIN_FLOW_AGENT_TOKEN (giống trên máy chủ)")
        return 2
    agent_id = a.agent_id or f"{platform.node()}-flow"
    server = Server(server_url, token, agent_id)
    d = None
    status = {"logged_in": None, "flow_ok": False, "message": "Đang khởi động", "needs_attention": False}
    last_hello = 0.0
    done = 0
    log(f"Trình chạy Google Flow {VERSION} — máy chủ {server_url}, chế độ {a.mode}. Ctrl+C để dừng.")
    try:
        while True:
            try:
                if d is None:
                    d = FlowDriver(profile_dir(a), a.mode, a.chrome, a.flow_url).start()
                    try:
                        d.open_flow()
                        status.update(logged_in=True, flow_ok=True, needs_attention=False, message="Sẵn sàng",
                                      credits=d.text_of("credits_text") or None)
                    except NeedsLogin as e:
                        status.update(logged_in=False, flow_ok=False, message=str(e))
                    except NeedsAttention as e:
                        status.update(needs_attention=True, flow_ok=False, message=str(e))
                if time.time() - last_hello > 20:
                    server.hello(**status, browser="chrome" if find_chrome(a.chrome) else "chromium", mode=a.mode, busy=False)
                    last_hello = time.time()
                if not status["flow_ok"]:
                    time.sleep(a.poll * 6)
                    d.stop()
                    d = None
                    continue
                task = server.claim()
                if not task:
                    time.sleep(a.poll)
                    continue
                server.hello(**status, mode=a.mode, busy=True)
                try:
                    process(server, d, task)
                except NeedsLogin as e:
                    status.update(logged_in=False, flow_ok=False, message=str(e))
                except NeedsAttention as e:
                    status.update(needs_attention=True, flow_ok=False, message=str(e))
                last_hello = 0
                done += 1
                if a.once:
                    break
            except httpx.HTTPError as e:
                log("Mất kết nối máy chủ:", e)
                time.sleep(5)
    except KeyboardInterrupt:
        log("Dừng trình chạy.")
    finally:
        if d:
            d.stop()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Trình chạy Google Flow nền cho BOKIN MV Studio")
    ap.add_argument("command", choices=["login", "check", "run", "inspect"])
    ap.add_argument("--server", help="địa chỉ app, vd http://192.168.1.10:8000 (hoặc BOKIN_SERVER)")
    ap.add_argument("--token", help="mã trình chạy (khuyên dùng biến BOKIN_FLOW_AGENT_TOKEN)")
    ap.add_argument("--profile", help="thư mục hồ sơ Chrome riêng (mặc định ~/BokinFlowAgent/chrome-profile)")
    ap.add_argument("--mode", default="offscreen", choices=["offscreen", "headless", "visible"],
                    help="offscreen: cửa sổ Chrome chạy nền ngoài màn hình (mặc định); headless: không cửa sổ; visible: hiện để theo dõi")
    ap.add_argument("--chrome", help="đường dẫn chrome.exe nếu không tự tìm thấy")
    ap.add_argument("--flow-url", help="(kiểm thử) địa chỉ Flow khác")
    ap.add_argument("--agent-id")
    ap.add_argument("--poll", type=float, default=3.0)
    ap.add_argument("--once", action="store_true", help="làm 1 việc rồi thoát")
    ap.add_argument("--playwright-login", action="store_true", help="đăng nhập bằng trình duyệt Playwright thay cho Chrome thường")
    ap.add_argument("--url", help="inspect: trang cần xem (vd link dự án Flow)")
    ap.add_argument("--out", help="inspect: thư mục lưu kết quả")
    ap.add_argument("--wait", type=float, default=5)
    a = ap.parse_args(argv)
    return {"login": cmd_login, "check": cmd_check, "run": cmd_run, "inspect": cmd_inspect}[a.command](a) or 0


if __name__ == "__main__":
    sys.exit(main())

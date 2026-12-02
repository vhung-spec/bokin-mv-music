"""Trình chạy Google Flow nền (tools/flow_agent): app giao việc -> Chrome chạy nền (ở đây: Chromium headless)
thao tác trên trang Flow GIẢ LẬP -> gửi tệp về app -> ảnh/clip gắn đúng cảnh, đúng ảnh đã duyệt."""
import os
import socket
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import httpx
import pytest

from conftest import ROOT, SAMPLES, wait_jobs

pw = pytest.importorskip("playwright.sync_api")
sys.path.insert(0, str(ROOT / "tools" / "flow_agent"))
import flow_agent  # noqa: E402

CHROME = os.environ.get("BOKIN_TEST_CHROME") or ("/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else flow_agent.find_chrome())
if not CHROME:
    pytest.skip("Không có Chrome/Chromium để chạy trình chạy Flow", allow_module_level=True)

TOKEN = "test-agent-token"


def key():
    return uuid.uuid4().hex


@pytest.fixture(scope="module")
def app_url(client):
    import uvicorn
    from bokin.main import app
    os.environ["BOKIN_FLOW_AGENT_TOKEN"] = TOKEN
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True


def agent(args, mock_url, profile):
    return flow_agent.main(["run" if not args else args[0], "--flow-url", f"{mock_url}/fx/tools/flow", "--mode", "headless",
                            "--chrome", CHROME, "--profile", str(profile), "--poll", "0.3", *args[1:]])


def wait_queue(client, n, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        q = client.get("/api/flow-agent-status").json()["queue"]
        if q.get("queued", 0) >= n:
            return q
        time.sleep(0.3)
    raise TimeoutError(q)


def test_agent_api_requires_token(client, app_url):
    r = httpx.post(f"{app_url}/api/flow-agent/claim", json={"agent_id": "x"})
    assert r.status_code == 401
    r = httpx.post(f"{app_url}/api/flow-agent/claim", json={"agent_id": "x"}, headers={"X-Agent-Token": "sai"})
    assert r.status_code == 401


def test_flow_agent_end_to_end(client, app_url, mock_url):
    st = client.post("/api/projects", json={"name": "Flow tự động", "brief": {"idea": "mẹ chờ con"}}).json()
    pid = st["project"]["id"]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("a.mp3", f, "audio/mpeg")})
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": 3}).json()
    s1, s2 = st["scenes"][0], st["scenes"][1]
    # ảnh tham chiếu nhân vật
    from PIL import Image
    ref = Path(tempfile.mkdtemp()) / "me.png"
    Image.new("RGB", (500, 600), (190, 140, 110)).save(ref)
    with open(ref, "rb") as f:
        rid = client.post(f"/api/projects/{pid}/refs", files={"file": ("me.png", f, "image/png")},
                          data={"entity_type": "character", "entity_key": "me", "label": "Mẹ"}).json()["refs"][0]["id"]
    # cảnh 2 có ảnh đã duyệt (phác thảo) để làm video
    client.post(f"/api/projects/{pid}/scenes/{s2['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(client, pid)
    s2 = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == s2["id"])
    img2 = s2["images"][0]
    client.post(f"/api/projects/{pid}/scenes/{s2['id']}/images/{img2['id']}/approve")
    client.patch(f"/api/projects/{pid}/scenes/{s2['id']}", json={"data": {"motion": {"environment": "gió nhẹ"}}})
    client.patch(f"/api/projects/{pid}/scenes/{s1['id']}", json={"data": {"image_prompt": "Mother on the porch at dusk"}})

    # trình chạy chưa bật: dịch vụ báo chưa sẵn sàng nhưng vẫn nhận việc vào hàng chờ
    prov = {p["name"]: p for p in client.get("/api/settings").json()["providers"]["image"]}["flow_auto"]
    assert prov["available"] is True and "chưa bật" in prov["status"]
    ji = client.post(f"/api/projects/{pid}/scenes/{s1['id']}/images/generate",
                     json={"provider": "flow_auto", "idempotency_key": key(), "ref_ids": [rid]}).json()["jobs"][0]
    jv = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s2["id"]], "provider": "flow_auto",
                                                                   "variants": 1, "idempotency_key": key()}).json()["jobs"][0]
    wait_queue(client, 2)
    t0 = max([r["t"] for r in httpx.get(f"{mock_url}/_mock/requests").json()] or [0])
    profile = Path(tempfile.mkdtemp(prefix="flowprof_"))
    os.environ["BOKIN_FLOW_AGENT_TOKEN"] = TOKEN
    assert agent(["run", "--server", app_url, "--token", TOKEN, "--once"], mock_url, profile) == 0
    assert agent(["run", "--server", app_url, "--token", TOKEN, "--once"], mock_url, profile) == 0
    wait_jobs(client, pid, 120)

    ji = client.get(f"/api/jobs/{ji['id']}").json()
    jv = client.get(f"/api/jobs/{jv['id']}").json()
    assert ji["status"] == "succeeded", ji.get("error")
    assert jv["status"] == "succeeded", jv.get("error")
    log = [r["body"] for r in httpx.get(f"{mock_url}/_mock/requests").json() if r["t"] > t0 and r["kind"] == "flow_generate"]
    gi = next(x for x in log if x["mode"] == "image")
    gv = next(x for x in log if x["mode"] == "frames")
    assert gi["refs"] == 1 and gi["aspect"] == "16:9" and "porch" in gi["prompt"] and "16:9" in gi["prompt"]
    data = Path(client.get("/api/settings").json()["data_dir"])
    assert gv["frame_bytes"] == (data / img2["url"].removeprefix("/media/")).stat().st_size  # đúng tệp ảnh đã duyệt
    assert "gió nhẹ" in gv["prompt"]
    st = client.get(f"/api/projects/{pid}").json()
    im = next(x for x in st["scenes"] if x["id"] == s1["id"])["images"][0]
    assert im["provider"] == "flow_auto" and im["source"] == "ai" and im["refs"] == [rid]
    cl = next(x for x in st["scenes"] if x["id"] == s2["id"])["clips"][0]
    assert cl["provider"] == "flow_auto" and cl["image_id"] == img2["id"]
    # trạng thái trình chạy đã báo về
    ag = client.get("/api/flow-agent-status").json()["agents"]
    assert ag and ag[0]["logged_in"] is True and "credits" in (ag[0].get("credits") or "")

    # Flow từ chối (chính sách) -> lỗi rõ ràng, ghi có thể đã trừ credit
    client.patch(f"/api/projects/{pid}/scenes/{s1['id']}", json={"data": {"image_prompt": "BLOCKME"}})
    jb = client.post(f"/api/projects/{pid}/scenes/{s1['id']}/images/generate",
                     json={"provider": "flow_auto", "idempotency_key": key()}).json()["jobs"][0]
    wait_queue(client, 1)
    agent(["run", "--server", app_url, "--token", TOKEN, "--once"], mock_url, profile)
    wait_jobs(client, pid, 60)
    jb = client.get(f"/api/jobs/{jb['id']}").json()
    assert jb["status"] == "failed" and "violates" in jb["error"] and "credit" in jb["error"]

    # hủy trong app trước khi trình chạy nhận: trình chạy không làm việc đó
    jc = client.post(f"/api/projects/{pid}/scenes/{s1['id']}/images/generate",
                     json={"provider": "flow_auto", "idempotency_key": key()}).json()["jobs"][0]
    wait_queue(client, 1)
    client.post(f"/api/jobs/{jc['id']}/cancel")
    wait_jobs(client, pid, 30)
    r = httpx.post(f"{app_url}/api/flow-agent/claim", json={"agent_id": "t"}, headers={"X-Agent-Token": TOKEN}).json()
    assert r["task"] is None


def test_flow_agent_detects_signed_out(mock_url):
    profile = Path(tempfile.mkdtemp(prefix="flowprof_"))
    rc = flow_agent.main(["check", "--flow-url", f"{mock_url}/fx/tools/flow?signed_out=1", "--mode", "headless",
                          "--chrome", CHROME, "--profile", str(profile)])
    assert rc == 1


def test_stale_agent_marks_failed(client):
    from bokin import flow_agent_api as fa
    from bokin.db import get_db, new_id, now
    from bokin.providers.flow_auto import FlowAutoImageProvider
    jid = new_id("jb")
    get_db().insert("jobs", {"id": jid, "kind": "image", "status": "running", "provider": "flow_auto", "paid": 0,
                             "idempotency_key": key(), "request": {}, "progress": 0, "attempts": 1,
                             "created_at": now(), "updated_at": now()})
    tid = fa.create_task({"id": jid}, "image", {"prompt": "x", "inputs": []})
    fa._update(tid, status="submitted", heartbeat=time.time() - 9999)
    st = FlowAutoImageProvider({}).poll(tid)
    assert st["status"] == "failed" and "credit" in st["error"]

import os
import socket
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools"))
SAMPLES = ROOT / "samples"


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="session")
def mock_url():
    import mock_services
    port = free_port()
    mock_services.serve_in_thread(port)
    return f"http://127.0.0.1:{port}"


@pytest.fixture(scope="session")
def client(mock_url):
    tmp = tempfile.mkdtemp(prefix="bokin_test_")
    cfg = Path(tmp) / "config.toml"
    cfg.write_text(f"""
[app]
clip_workflow = true
[video]
app_generation = true
[image.comfyui]
url = "{mock_url}"
[video.comfyui]
url = "{mock_url}"
max_frames = 49
[image.elevenlabs]
base_url = "{mock_url}"
[video.elevenlabs]
base_url = "{mock_url}"
model = "veo-3.1-fast-generate-001"
[pricing.video_per_second]
elevenlabs = 0.15
[jobs]
poll_seconds = 0.3
[image.gemini]
base_url = "{mock_url}"
[video.google]
base_url = "{mock_url}"
[image.openai]
base_url = "{mock_url}/v1"
[script.openai]
base_url = "{mock_url}/v1"
[thumbnail_ai]
base_url = "{mock_url}"
[flow_agent]
enabled = true
[auth]
enabled = false
[youtube]
token_url = "{mock_url}/oauth2/token"
upload_base = "{mock_url}/upload"
api_base = "{mock_url}"
""", encoding="utf-8")
    os.environ["BOKIN_DATA_DIR"] = tmp
    os.environ["BOKIN_CONFIG"] = str(cfg)
    os.environ["ELEVENLABS_API_KEY"] = "test-key"
    os.environ["GEMINI_API_KEY"] = "test-gemini-key"
    os.environ["OPENAI_API_KEY"] = "sk-test"
    from bokin import config, db, jobs
    config.reset_settings()
    db.reset_db()
    jobs.reset_manager(None)
    from fastapi.testclient import TestClient
    from bokin.main import app
    with TestClient(app) as c:
        yield c


def wait_jobs(client, pid, timeout=300):
    import time
    end = time.time() + timeout
    while time.time() < end:
        act = client.get(f"/api/projects/{pid}/jobs", params={"active": True}).json()
        if not [j for j in act if j["status"] != "unknown"]:
            return
        time.sleep(0.3)
    raise TimeoutError("jobs still running")

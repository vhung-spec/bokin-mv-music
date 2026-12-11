import os
import socket
import sys
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # gói anhbia
sys.path.insert(0, str(HERE))         # mock_services, test_thumbnails (hàm dùng chung)

ENV_KEYS = ("ANHBIA_CONFIG", "ANHBIA_DATA_DIR")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def use_config(text: str) -> Path:
    """Thư mục dữ liệu tạm + config.toml tạm, đọc lại cấu hình và mở lại CSDL (cấu hình / CSDL là biến toàn cục)."""
    tmp = Path(tempfile.mkdtemp(prefix="anhbia_test_"))
    cfg = tmp / "config.toml"
    cfg.write_text(text, encoding="utf-8")
    os.environ["ANHBIA_DATA_DIR"] = str(tmp / "data")
    os.environ["ANHBIA_CONFIG"] = str(cfg)
    reload_globals()
    return tmp


def reload_globals() -> None:
    from anhbia import config, db
    if os.environ.get("ANHBIA_DATA_DIR"):
        config.reset_settings()
        db.reset_db()
    else:  # chưa có cấu hình test nào: để lần dùng sau tự đọc lại (không tạo anh-bia/data thật)
        if db._db is not None:
            db._db.close()
        config._settings, db._db = None, None


@pytest.fixture(scope="session")
def mock_url():
    import mock_services
    port = free_port()
    mock_services.serve_in_thread(port)
    return f"http://127.0.0.1:{port}"


@pytest.fixture(scope="session")
def client(mock_url):
    """App với [auth] enabled = false (mọi thứ mở), dịch vụ ngoài trỏ về máy chủ giả lập."""
    use_config(f"""
[auth]
enabled = false
[claude]
base_url = "{mock_url}"
[segment]
auto = false
ai = false
base_url = "{mock_url}/models/"
[youtube]
token_url = "{mock_url}/oauth2/token"
upload_base = "{mock_url}/upload"
api_base = "{mock_url}"
oembed_url = "{mock_url}/oembed"
""")
    from fastapi.testclient import TestClient

    from anhbia.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def auth_app():
    """App RIÊNG có bật đăng nhập, dữ liệu riêng (chưa có tài khoản nào). Trả lại cấu hình / CSDL cũ khi xong."""
    from anhbia import auth
    from anhbia.main import create_app
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    use_config("[auth]\nenabled = true\n[segment]\nauto = false\nai = false\n")
    auth._FAILS.clear()
    try:
        yield create_app()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        reload_globals()
        auth._FAILS.clear()


@pytest.fixture()
def key(monkeypatch):
    """Có khóa Claude API (giả): gọi máy chủ giả lập."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")


@pytest.fixture()
def mock(mock_url):
    """Đổi chế độ Claude giả lập: mock(anthropic_mode="refusal")…; trả về "ok" khi xong."""
    import httpx

    def state(**kw):
        httpx.post(f"{mock_url}/_mock/state", json=kw)
    state(anthropic_mode="ok", anthropic_delay=0)
    yield state
    state(anthropic_mode="ok")

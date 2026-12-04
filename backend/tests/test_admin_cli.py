"""Lệnh quản lý tài khoản trên máy chủ: tạo, đặt lại mật khẩu (mở khóa luôn), khóa / mở khóa, liệt kê."""
import pytest


@pytest.fixture
def no_users_left(client):
    """CSDL thử dùng chung cả phiên: bài đăng nhập lần đầu (test_phase3) cần bảng users trống -> dọn tài khoản tạo ở đây."""
    from bokin.db import get_db
    before = {u["id"] for u in get_db().all("users")}
    yield
    for u in get_db().all("users"):
        if u["id"] not in before:
            get_db().delete("users", u["id"])


def test_admin_cli_create_reset_lock(no_users_left, monkeypatch, capsys):
    from bokin import admin_cli, auth
    monkeypatch.setenv("BOKIN_TEST_PW", "mat-khau-dai-1")
    admin_cli.main(["tao", "duyet_cli", "--vai-tro", "reviewer", "--ten", "Duyệt CLI", "--mat-khau-tu-bien", "BOKIN_TEST_PW"])
    assert auth.login("duyet_cli", "mat-khau-dai-1")["role"] == "reviewer"
    admin_cli.main(["khoa", "duyet_cli"])
    assert not auth.login("duyet_cli", "mat-khau-dai-1")
    monkeypatch.setenv("BOKIN_TEST_PW", "mat-khau-moi-22")
    admin_cli.main(["dat-lai-mat-khau", "duyet_cli", "--mat-khau-tu-bien", "BOKIN_TEST_PW"])
    assert auth.login("duyet_cli", "mat-khau-moi-22") and not auth.login("duyet_cli", "mat-khau-dai-1")
    admin_cli.main(["danh-sach"])
    assert "duyet_cli" in capsys.readouterr().out
    monkeypatch.setenv("BOKIN_TEST_PW", "ngan")
    with pytest.raises(SystemExit, match="8 ký tự"):
        admin_cli.main(["dat-lai-mat-khau", "duyet_cli", "--mat-khau-tu-bien", "BOKIN_TEST_PW"])
    with pytest.raises(SystemExit, match="Không có"):
        admin_cli.main(["khoa", "khong_ai"])

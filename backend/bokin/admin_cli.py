"""Quản lý tài khoản từ dòng lệnh trên máy chủ (khi quên mật khẩu quản trị, hoặc tạo tài khoản hàng loạt).

Chạy trong thư mục backend, cùng cấu hình với app (BOKIN_CONFIG / BOKIN_DATA_DIR nếu có):
  .venv/bin/python -m bokin.admin_cli danh-sach
  .venv/bin/python -m bokin.admin_cli dat-lai-mat-khau thi_diem          # hỏi mật khẩu mới (không hiện ra màn hình)
  .venv/bin/python -m bokin.admin_cli tao lan --vai-tro editor --ten "Lan"
  .venv/bin/python -m bokin.admin_cli khoa lan | mo-khoa lan
Windows: backend\\.venv\\Scripts\\python -m bokin.admin_cli ...

Mật khẩu chỉ nhập qua bàn phím, hoặc đọc từ biến môi trường do bạn chỉ định (--mat-khau-tu-bien TEN_BIEN) khi chạy
bằng script — không bao giờ đặt mật khẩu trên dòng lệnh (lịch sử lệnh lưu lại)."""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from . import auth
from .db import get_db


def _password(args) -> str:
    if args.mat_khau_tu_bien:
        pw = os.environ.get(args.mat_khau_tu_bien, "")
        if not pw:
            sys.exit(f"Biến môi trường {args.mat_khau_tu_bien} trống")
        return pw
    a = getpass.getpass("Mật khẩu mới (tối thiểu 8 ký tự): ")
    if a != getpass.getpass("Nhập lại: "):
        sys.exit("Hai lần nhập không khớp")
    return a


def _user(name: str) -> dict:
    u = get_db().one("users", "username=?", (name.strip().lower(),))
    if not u:
        sys.exit(f"Không có tài khoản '{name}'")
    return u


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="bokin.admin_cli", description="Quản lý tài khoản BOKIN MV Studio")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("danh-sach", help="liệt kê tài khoản")
    for name, hlp in (("dat-lai-mat-khau", "đặt lại mật khẩu"), ("tao", "tạo tài khoản")):
        p = sub.add_parser(name, help=hlp)
        p.add_argument("username")
        p.add_argument("--mat-khau-tu-bien", default=None, help="đọc mật khẩu từ biến môi trường này")
        if name == "tao":
            p.add_argument("--vai-tro", default="editor", choices=sorted(auth.ROLES))
            p.add_argument("--ten", default="", help="tên hiển thị")
    for name in ("khoa", "mo-khoa"):
        sub.add_parser(name, help="khóa / mở khóa tài khoản").add_argument("username")
    args = ap.parse_args(argv)
    auth.ensure_schema()
    if args.cmd == "danh-sach":
        for u in get_db().all("users", order="created_at"):
            print(f"{u['username']:<20} {auth.ROLES.get(u['role'], u['role']):<12} {'đang dùng' if u['active'] else 'ĐÃ KHÓA':<10} "
                  f"{u['display_name']}  (đăng nhập gần nhất: {u.get('last_login') or '—'})")
        return
    try:
        if args.cmd == "tao":
            u = auth.create_user(args.username, _password(args), args.vai_tro, args.ten)
            print(f"Đã tạo {u['username']} ({auth.ROLES[u['role']]})")
        elif args.cmd == "dat-lai-mat-khau":
            u = auth.update_user(_user(args.username)["id"], {"password": _password(args), "active": True})
            print(f"Đã đặt lại mật khẩu cho {u['username']} (tài khoản được mở khóa)")
        else:
            u = auth.update_user(_user(args.username)["id"], {"active": args.cmd == "mo-khoa"})
            print(f"{'Đã mở khóa' if u['active'] else 'Đã khóa'} {u['username']}")
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()

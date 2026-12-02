#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dọn cache render và tệp tạm của BOKIN MV Studio để giải phóng ổ đĩa.

Xóa những gì app TẠO LẠI ĐƯỢC:
  - data/projects/*/cache/segments/*  đoạn render dùng lại khi xuất lại (cũ hơn --days ngày)
  - data/projects/**/*.part.mp4        render dở dang bị ngắt (cũ hơn --days ngày)
  - data/tmp/*                         tệp tải lên dở, gói .bokin.zip đã tải về (cũ hơn --tmp-days ngày)
Không đụng tới ảnh, clip, nhạc, ảnh tham chiếu, MP4 đã xuất hay CSDL.
Hệ quả duy nhất: lần "Xuất MV" sau của dự án bị dọn sẽ dựng lại mọi đoạn (lâu hơn).

Mặc định CHỈ LIỆT KÊ (chạy thử). Thêm --apply để xóa thật.

    python tools/cleanup_cache.py                 # xem sẽ xóa gì
    python tools/cleanup_cache.py --apply         # xóa
    python tools/cleanup_cache.py --days 3 --apply -q   # cho cron / Task Scheduler
    docker compose exec app python /app/tools/cleanup_cache.py --apply   # khi chạy bằng Docker

Chỉ dùng thư viện chuẩn (chạy được bằng python3 của hệ thống, không cần venv).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ACTIVE = ("queued", "submitting", "submitted", "running", "downloading")  # như backend/bokin/jobs.py

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass


def mb(n: int) -> str:
    return f"{n / 1048576:.1f} MB"


def resolve_data_dir(explicit: str | None) -> Path:
    """Giống backend/bokin/config.py: BOKIN_DATA_DIR > [server].data_dir trong config.toml > data."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    val = os.environ.get("BOKIN_DATA_DIR")
    if not val:
        val = "data"
        cfg = Path(os.environ.get("BOKIN_CONFIG") or REPO_ROOT / "config.toml")
        if cfg.is_file():
            try:
                import tomllib
                val = (tomllib.loads(cfg.read_text(encoding="utf-8")).get("server") or {}).get("data_dir") or "data"
            except Exception as e:
                print(f"Cảnh báo: không đọc được data_dir trong {cfg} ({e}); dùng 'data'.")
    p = Path(val).expanduser()
    return (p if p.is_absolute() else REPO_ROOT / p).resolve()


def exporting_projects(data_dir: Path) -> set[str] | None:
    """Dự án đang có tác vụ xuất video chưa xong: không dọn segments của chúng (đang được dùng)."""
    db = data_dir / "bokin.db"
    if not db.is_file():
        return set()
    try:
        con = sqlite3.connect(str(db), timeout=10)
        try:
            con.execute("PRAGMA query_only=1")
            rows = con.execute(f"SELECT DISTINCT project_id FROM jobs WHERE kind='export' AND status IN "
                               f"({','.join('?' * len(ACTIVE))})", ACTIVE).fetchall()
        finally:
            con.close()
            if os.name == "posix" and os.geteuid() == 0:  # chạy bằng root: trả -wal/-shm về chủ CSDL
                st = db.stat()
                for suf in ("-wal", "-shm"):
                    p = Path(str(db) + suf)
                    if p.exists() and p.stat().st_uid != st.st_uid:
                        os.chown(p, st.st_uid, st.st_gid)
        return {r[0] for r in rows if r[0]}
    except sqlite3.Error as e:
        print(f"Cảnh báo: không đọc được danh sách tác vụ trong {db} ({e}).")
        return None


def newest_mtime(p: Path) -> float:
    """Thời điểm sửa gần nhất của tệp, hoặc của tệp mới nhất bên trong thư mục."""
    t = p.lstat().st_mtime
    if p.is_dir() and not p.is_symlink():
        for dirpath, _, filenames in os.walk(p):
            for n in filenames:
                try:
                    t = max(t, os.lstat(os.path.join(dirpath, n)).st_mtime)
                except OSError:
                    pass
    return t


def tree_size(p: Path) -> tuple[int, int]:
    if not p.is_dir() or p.is_symlink():
        return 1, p.lstat().st_size
    n = size = 0
    for dirpath, _, filenames in os.walk(p):
        for f in filenames:
            try:
                size += os.lstat(os.path.join(dirpath, f)).st_size
                n += 1
            except OSError:
                pass
    return n, size


def main() -> int:
    ap = argparse.ArgumentParser(description="Dọn cache render và tệp tạm của BOKIN MV Studio "
                                             "(mặc định chỉ liệt kê, thêm --apply để xóa).")
    ap.add_argument("--data-dir", help="thư mục dữ liệu (mặc định: BOKIN_DATA_DIR hoặc data_dir trong config.toml)")
    ap.add_argument("--days", type=float, default=7, help="xóa cache render cũ hơn N ngày (mặc định 7)")
    ap.add_argument("--tmp-days", type=float, default=1, help="xóa mục trong data/tmp cũ hơn N ngày (mặc định 1)")
    ap.add_argument("--apply", action="store_true", help="xóa thật (không có thì chỉ chạy thử)")
    ap.add_argument("-q", "--quiet", action="store_true", help="chỉ in dòng tổng kết")
    ap.add_argument("-v", "--verbose", action="store_true", help="in từng tệp")
    a = ap.parse_args()

    data_dir = resolve_data_dir(a.data_dir)
    if not data_dir.is_dir():
        print(f"LỖI: không có thư mục dữ liệu {data_dir}", file=sys.stderr)
        return 1
    now = time.time()
    cache_cut = now - a.days * 86400
    tmp_cut = now - a.tmp_days * 86400
    say = (lambda *x: None) if a.quiet else print

    say("BOKIN MV Studio — dọn cache" + ("" if a.apply else " (CHẠY THỬ: chưa xóa gì, thêm --apply để xóa)"))
    say(f"Thư mục dữ liệu: {data_dir}")
    say(f"Ngưỡng: cache render cũ hơn {a.days:g} ngày, data/tmp cũ hơn {a.tmp_days:g} ngày")

    busy = exporting_projects(data_dir)
    # (nhóm, mục, đường dẫn, số tệp, byte)
    plan: list[tuple[str, str, Path, int, int]] = []

    projects = data_dir / "projects"
    for pdir in sorted(projects.iterdir()) if projects.is_dir() else []:
        if not pdir.is_dir() or pdir.is_symlink():
            continue
        if busy is not None and pdir.name in busy:
            say(f"Bỏ qua {pdir.name}: đang có tác vụ xuất video chạy.")
            continue
        seg = pdir / "cache" / "segments"
        for f in sorted(seg.iterdir()) if seg.is_dir() else []:
            st = f.lstat()
            if f.is_file() and not f.is_symlink() and not f.name.endswith(".part.mp4") and st.st_mtime < cache_cut:
                plan.append(("cache render", pdir.name, f, 1, st.st_size))
        for dirpath, _, filenames in os.walk(pdir):
            for n in filenames:
                f = Path(dirpath) / n
                if n.endswith(".part.mp4") and not f.is_symlink():
                    st = f.lstat()
                    if st.st_mtime < cache_cut:
                        plan.append(("render dở .part.mp4", pdir.name, f, 1, st.st_size))

    tmp = data_dir / "tmp"
    for item in sorted(tmp.iterdir()) if tmp.is_dir() else []:
        try:
            if newest_mtime(item) < tmp_cut:
                n, size = tree_size(item)
                plan.append(("data/tmp", "tmp", item, n, size))
        except OSError:
            pass

    # in theo nhóm / dự án
    groups: dict[tuple[str, str], list[int]] = {}
    for grp, key, path, n, size in plan:
        g = groups.setdefault((grp, key), [0, 0])
        g[0] += n
        g[1] += size
        if a.verbose:
            say(f"  {'xóa' if a.apply else 'sẽ xóa'}: {path.relative_to(data_dir).as_posix()} ({mb(size)})")
    for (grp, key), (n, size) in groups.items():
        say(f"[{grp}] {key}: {n} tệp, {mb(size)}")

    freed = files = 0
    errors = []
    if a.apply:
        for grp, key, path, n, size in plan:
            try:
                if path.is_dir() and not path.is_symlink():
                    shutil.rmtree(path)
                else:
                    path.unlink()
                freed += size
                files += n
            except FileNotFoundError:
                pass
            except OSError as e:  # Windows: tệp đang mở
                errors.append(f"{path}: {e}")
        for e in errors:
            print(f"Không xóa được {e}", file=sys.stderr)
        print(f"Đã xóa {files} tệp. Giải phóng: {mb(freed)}")
    else:
        total = sum(p[4] for p in plan)
        files = sum(p[3] for p in plan)
        print(f"Sẽ xóa {files} tệp. Có thể giải phóng: {mb(total)}"
              + (" — chạy lại với --apply để xóa." if plan else ""))
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # vd. ... | head
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(1)

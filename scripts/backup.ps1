<#
.SYNOPSIS
    Sao lưu BOKIN MV Studio trên Windows.
.DESCRIPTION
    - CSDL SQLite: chép trực tuyến bằng sqlite3 backup API của Python (Windows không có sqlite3.exe; app vẫn chạy
      được, bản chép nhất quán), kiểm tra integrity_check trên bản chép.
    - data\projects (bỏ *\cache và *.part.mp4) + các tệp khác trong thư mục dữ liệu (bỏ data\tmp).
    - Kết quả: backups\bokin_YYYYmmdd-HHMMSS.zip (kèm BACKUP_INFO.json), giữ N bản mới nhất (mặc định 14).
    Dùng Python của backend\.venv (do scripts\install.bat tạo). Chi tiết: docs\VAN_HANH.md
.PARAMETER DataDir
    Thư mục dữ liệu (mặc định: BOKIN_DATA_DIR, hoặc [server].data_dir trong config.toml, hoặc data\).
.PARAMETER OutDir
    Nơi lưu bản sao lưu (mặc định: backups\ ở thư mục gốc repo). Nên là ổ khác / ổ mạng.
.PARAMETER Keep
    Giữ N bản mới nhất; 0 = không xóa bản nào (mặc định 14 hoặc biến BOKIN_BACKUP_KEEP).
.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup.ps1
.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup.ps1 -OutDir D:\SaoLuu\bokin -Keep 30
#>
param(
    [string]$DataDir,
    [string]$OutDir,
    [int]$Keep = 14
)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

function Get-BokinPython {
    # Ưu tiên: biến PYTHON, rồi backend\.venv (do install.bat tạo), rồi py -3 / python
    if ($env:PYTHON) { return , @($env:PYTHON) }
    $venv = [IO.Path]::Combine($Root, "backend", ".venv", "Scripts", "python.exe")
    if (Test-Path -LiteralPath $venv) { return , @($venv) }
    if (Get-Command py -ErrorAction SilentlyContinue) { return , @("py", "-3") }
    foreach ($n in @("python3", "python")) {
        if (Get-Command $n -ErrorAction SilentlyContinue) { return , @($n) }
    }
    throw "Cần Python 3.9+: chạy scripts\install.bat trước."
}

function Invoke-BokinPython([string]$Code, [string[]]$Arguments) {
    # Ghi mã Python ra tệp tạm UTF-8 (truyền qua stdin dễ hỏng dấu tiếng Việt trên Windows PowerShell 5.1)
    $py = Get-BokinPython
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("bokin_" + [guid]::NewGuid().ToString("N") + ".py")
    [IO.File]::WriteAllText($tmp, $Code, (New-Object System.Text.UTF8Encoding $false))
    $env:PYTHONIOENCODING = "utf-8"
    $all = @()
    if ($py.Count -gt 1) { $all += $py[1..($py.Count - 1)] }
    $all += $tmp
    $all += $Arguments
    $oldEnc = $null
    try { $oldEnc = [Console]::OutputEncoding; [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }
    $ErrorActionPreference = "Continue"   # dòng báo lỗi của Python (stderr) không làm PowerShell dừng giữa chừng
    try {
        & $py[0] @all
        $script:BokinExit = $LASTEXITCODE
    } finally {
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        if ($oldEnc) { try { [Console]::OutputEncoding = $oldEnc } catch { } }
    }
}

$code = @'
# -*- coding: utf-8 -*-
# Lõi sao lưu BOKIN MV Studio (chỉ dùng thư viện chuẩn Python 3.9+).
# Chép CSDL bằng sqlite3 backup API (nhất quán khi app đang chạy), nén data/projects (bỏ */cache, *.part.mp4)
# và các tệp khác trong thư mục dữ liệu (bỏ tmp/), ghi BACKUP_INFO.json, giữ N bản mới nhất.
import argparse
import datetime
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

DB_NAME = "bokin.db"
MANIFEST = "BACKUP_INFO.json"
SKIP_TOP = {DB_NAME, DB_NAME + "-wal", DB_NAME + "-shm", DB_NAME + "-journal", "tmp", MANIFEST}
TMPDIR_RE = re.compile(r"^tmp[a-z0-9_]{8}$")  # thư mục tạm khi ghép video (exports/tmpXXXXXXXX)
NAME_RE = re.compile(r"^bokin_\d{8}-\d{6}\.(tar\.gz|zip)$")
PART_RE = re.compile(r"^bokin_\d{8}-\d{6}\.(tar\.gz|zip)\.part$")
NO_DEFLATE = {".mp4", ".mov", ".webm", ".mkv", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac",
              ".png", ".jpg", ".jpeg", ".webp", ".gif", ".zip", ".gz", ".7z"}


def die(msg, code=1):
    print("LỖI: " + msg, file=sys.stderr)
    sys.exit(code)


def mb(n):
    return f"{n / 1048576:.1f} MB"


def resolve_data_dir(root, explicit):
    """Giống backend/bokin/config.py: BOKIN_DATA_DIR > [server].data_dir trong config.toml > data."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    val = os.environ.get("BOKIN_DATA_DIR")
    if not val:
        val = "data"
        cfg = Path(os.environ.get("BOKIN_CONFIG") or root / "config.toml")
        if cfg.is_file():
            try:
                import tomllib
                val = (tomllib.loads(cfg.read_text(encoding="utf-8")).get("server") or {}).get("data_dir") or "data"
            except Exception as e:  # Python < 3.11 hoặc config lỗi
                print(f"Cảnh báo: không đọc được data_dir trong {cfg} ({e}); dùng 'data'.")
    p = Path(val).expanduser()
    return (p if p.is_absolute() else root / p).resolve()


def fix_sqlite_owner(db):
    """Chạy bằng root: trả -wal/-shm (nếu còn) về chủ của CSDL để app (user thường) vẫn mở được."""
    if os.name != "posix" or os.geteuid() != 0:
        return
    st = db.stat()
    for suf in ("-wal", "-shm"):
        p = Path(str(db) + suf)
        try:
            ps = p.stat()
            if (ps.st_uid, ps.st_gid) != (st.st_uid, st.st_gid):
                os.chown(p, st.st_uid, st.st_gid)
        except FileNotFoundError:
            pass


def snapshot_db(src, dst):
    if not src.is_file():
        die(f"không thấy cơ sở dữ liệu {src}. Kiểm tra --data-dir / BOKIN_DATA_DIR.")
    con = sqlite3.connect(str(src), timeout=60)
    try:
        out = sqlite3.connect(str(dst))
        con.backup(out)  # một lượt đọc nhất quán; WAL nên app vẫn ghi bình thường
    finally:
        con.close()
        fix_sqlite_owner(src)
    try:
        integrity = out.execute("PRAGMA integrity_check").fetchone()[0]
        tables = [r[0] for r in out.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        counts = {t: out.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
        out.execute("PRAGMA journal_mode=DELETE")  # bản sao là một tệp độc lập
    finally:
        out.close()
    if integrity != "ok":
        die(f"bản chép CSDL không qua integrity_check: {integrity}")
    return {"file": DB_NAME, "bytes": dst.stat().st_size, "integrity": integrity, "tables": counts}


def collect(data_dir, skip_dirs):
    files = []
    for top in sorted(data_dir.iterdir()):
        if top.name in SKIP_TOP or top.name.startswith(".bokin-") or top.is_symlink():
            continue
        if top.resolve() in skip_dirs:
            continue
        if top.is_file():
            files.append(top)
            continue
        if not top.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(top):
            d = Path(dirpath)
            parts = d.relative_to(data_dir).parts
            keep = []
            for name in sorted(dirnames):
                sub = d / name
                if len(parts) == 2 and parts[0] == "projects" and name == "cache":
                    continue  # projects/<id>/cache: đoạn render, tạo lại được
                if len(parts) == 3 and parts[0] == "projects" and parts[2] == "exports" and TMPDIR_RE.match(name):
                    continue  # thư mục tạm lúc đang ghép video
                if sub.is_symlink() or sub.resolve() in skip_dirs:
                    continue
                keep.append(name)
            dirnames[:] = keep
            for name in sorted(filenames):
                f = d / name
                if name.endswith(".part.mp4") or f.is_symlink() or not f.is_file():
                    continue
                files.append(f)
    return files


def git_commit(root):
    try:
        r = subprocess.run(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                           timeout=10)
        return r.stdout.strip() or None
    except Exception:
        return None


def write_archive(fmt, path, db_copy, files, data_dir, manifest):
    added, nbytes, skipped = 0, 0, []
    if fmt == "zip":
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            zf.write(db_copy, DB_NAME)
            for f in files:
                arc = f.relative_to(data_dir).as_posix()
                ct = zipfile.ZIP_STORED if f.suffix.lower() in NO_DEFLATE else zipfile.ZIP_DEFLATED
                try:
                    zf.write(f, arc, compress_type=ct)
                except FileNotFoundError:
                    skipped.append(arc)  # tệp bị xóa giữa chừng (an toàn: chưa ghi gì vào zip)
                    continue
                added += 1
                nbytes += zf.getinfo(arc).file_size
            manifest["files"] = {"count": added, "bytes": nbytes}
            manifest["skipped"] = skipped
            zf.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        with tarfile.open(path, "w:gz", compresslevel=6) as tf:
            tf.add(str(db_copy), arcname=DB_NAME, recursive=False)
            for f in files:
                arc = f.relative_to(data_dir).as_posix()
                try:
                    ti = tf.gettarinfo(str(f), arcname=arc)
                    fh = open(f, "rb")
                except FileNotFoundError:
                    skipped.append(arc)
                    continue
                with fh:
                    try:
                        tf.addfile(ti, fh)
                    except OSError as e:  # tệp bị cắt ngắn khi đang đọc -> archive hỏng, phải làm lại
                        raise RuntimeError(f"tệp {arc} thay đổi trong lúc sao lưu ({e}). Hãy chạy lại.")
                added += 1
                nbytes += ti.size
            manifest["files"] = {"count": added, "bytes": nbytes}
            manifest["skipped"] = skipped
            raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
            ti = tarfile.TarInfo(MANIFEST)
            ti.size, ti.mtime, ti.mode = len(raw), int(time.time()), 0o644
            tf.addfile(ti, io.BytesIO(raw))
    return added, nbytes, skipped


def prune(out_dir, keep):
    for p in out_dir.iterdir():  # .part của lần chạy bị ngắt từ trước (> 6 giờ)
        if PART_RE.match(p.name) and time.time() - p.stat().st_mtime > 6 * 3600:
            p.unlink(missing_ok=True)
    if keep <= 0:
        return []
    archives = sorted(p for p in out_dir.iterdir() if NAME_RE.match(p.name) and p.is_file())
    old = archives[:-keep]
    for p in old:
        p.unlink()
    return old


def main():
    ap = argparse.ArgumentParser(prog="backup", description="Sao lưu BOKIN MV Studio (CSDL + media dự án).")
    ap.add_argument("--root", required=True, help=argparse.SUPPRESS)
    ap.add_argument("--data-dir", help="thư mục dữ liệu (mặc định: BOKIN_DATA_DIR hoặc data_dir trong config.toml)")
    ap.add_argument("--out", help="thư mục chứa bản sao lưu (mặc định: <repo>/backups)")
    ap.add_argument("--keep", type=int, default=int(os.environ.get("BOKIN_BACKUP_KEEP", "14")),
                    help="giữ N bản mới nhất, 0 = không xóa bản cũ (mặc định 14)")
    ap.add_argument("--format", choices=("tar.gz", "zip"), default="tar.gz", help=argparse.SUPPRESS)
    a = ap.parse_args()

    root = Path(a.root).resolve()
    data_dir = resolve_data_dir(root, a.data_dir)
    out_dir = Path(a.out).expanduser().resolve() if a.out else root / "backups"
    if not data_dir.is_dir():
        die(f"không có thư mục dữ liệu {data_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    now = datetime.datetime.now().astimezone()
    stamp = now.strftime("%Y%m%d-%H%M%S")
    final = out_dir / f"bokin_{stamp}.{a.format}"
    part = out_dir / (final.name + ".part")
    stage = out_dir / f".bokin-backup-{stamp}"
    if final.exists():
        die(f"{final} đã tồn tại (vừa sao lưu xong?). Chờ 1 giây rồi chạy lại.")

    print("BOKIN MV Studio — sao lưu")
    print(f"  Dữ liệu : {data_dir}")
    print(f"  Lưu vào : {out_dir}")
    stage.mkdir(parents=True)
    try:
        db_info = snapshot_db(data_dir / DB_NAME, stage / DB_NAME)
        n_proj = db_info["tables"].get("projects", "?")
        print(f"  CSDL    : {mb(db_info['bytes'])}, integrity_check = ok, {n_proj} dự án")
        files = collect(data_dir, {out_dir.resolve(), stage.resolve()})
        total = sum(f.stat().st_size for f in files if f.exists())
        print(f"  Tệp     : {len(files)} tệp, {mb(total)} (bỏ qua tmp/, projects/*/cache/, *.part.mp4)")
        free = shutil.disk_usage(out_dir).free
        need = total + db_info["bytes"] + 50 * 1048576
        if free < need:
            die(f"không đủ chỗ trống ở {out_dir}: cần khoảng {mb(need)}, còn {mb(free)}.")
        manifest = {
            "format": 1, "app": "BOKIN MV Studio", "created_at": now.isoformat(timespec="seconds"),
            "host": socket.gethostname(), "data_dir": str(data_dir), "git_commit": git_commit(root),
            "archive": final.name, "db": db_info,
            "excluded": ["tmp/", "projects/*/cache/", "projects/*/exports/tmp*/", "*.part.mp4"],
        }
        print("  Đang nén...", flush=True)
        try:
            added, nbytes, skipped = write_archive(a.format, part, stage / DB_NAME, files, data_dir, manifest)
        except RuntimeError as e:
            part.unlink(missing_ok=True)
            die(str(e))
        os.replace(part, final)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)

    for s in skipped:
        print(f"  Cảnh báo: bỏ qua {s} (đã bị xóa trong lúc sao lưu)")
    print(f"Đã tạo {final} ({mb(final.stat().st_size)}, {added} tệp + CSDL) trong {time.time() - t0:.1f} giây")
    removed = prune(out_dir, a.keep)
    if a.keep > 0:
        print(f"Giữ {a.keep} bản mới nhất" + (f"; đã xóa {len(removed)} bản cũ: " + ", ".join(p.name for p in removed)
                                            if removed else ""))


if __name__ == "__main__":
    main()
'@

$pyArgs = @("--root", $Root, "--format", "zip")
if ($DataDir) { $pyArgs += @("--data-dir", $DataDir) }
if ($OutDir) { $pyArgs += @("--out", $OutDir) }
if ($PSBoundParameters.ContainsKey("Keep")) { $pyArgs += @("--keep", "$Keep") }
Invoke-BokinPython $code $pyArgs
exit $script:BokinExit

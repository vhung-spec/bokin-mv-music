<#
.SYNOPSIS
    Khôi phục BOKIN MV Studio từ bản sao lưu (.zip của backup.ps1 hoặc .tar.gz của backup.sh).
.DESCRIPTION
    - Từ chối nếu thư mục đích đang có CSDL và app có vẻ đang chạy (trả lời ở cổng trong config.toml, có tiến trình
      python ... bokin.main, hoặc dịch vụ BokinMVStudio đang chạy), trừ khi thêm -Force.
    - Giải nén ra thư mục tạm cạnh thư mục đích, kiểm tra CSDL (integrity_check, số dòng) và số tệp/byte so với
      BACKUP_INFO.json, rồi mới đổi chỗ. Dữ liệu cũ KHÔNG bị xóa: đổi tên thành <đích>.before-restore-<thời điểm>.
    Chi tiết: docs\VAN_HANH.md
.PARAMETER Archive
    Tệp sao lưu, ví dụ backups\bokin_20261202-023000.zip
.PARAMETER Target
    Thư mục dữ liệu đích (mặc định: BOKIN_DATA_DIR, hoặc [server].data_dir trong config.toml, hoặc data\).
.PARAMETER Force
    Bỏ qua kiểm tra app đang chạy (chỉ dùng khi chắc chắn app không dùng thư mục đích).
.PARAMETER VerifyOnly
    Chỉ kiểm tra bản sao lưu dùng được (giải nén ra chỗ tạm rồi xóa), không đổi dữ liệu.
.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore.ps1 backups\bokin_20261202-023000.zip
.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore.ps1 D:\SaoLuu\bokin_20261202-023000.zip -Target D:\bokin-data
#>
param(
    [Parameter(Mandatory = $true, Position = 0)][string]$Archive,
    [string]$Target,
    [switch]$Force,
    [switch]$VerifyOnly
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
# Lõi khôi phục BOKIN MV Studio (chỉ dùng thư viện chuẩn Python 3.9+).
# Giải nén bản sao lưu vào thư mục tạm cạnh thư mục đích, kiểm tra CSDL + số tệp theo BACKUP_INFO.json,
# rồi đổi tên: dữ liệu cũ -> <đích>.before-restore-<thời điểm>, bản khôi phục -> <đích>.
import argparse
import datetime
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path, PurePosixPath

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

DB_NAME = "bokin.db"
MANIFEST = "BACKUP_INFO.json"


def die(msg, code=1):
    print("LỖI: " + msg, file=sys.stderr)
    sys.exit(code)


def mb(n):
    return f"{n / 1048576:.1f} MB"


def read_config(root):
    cfg = Path(os.environ.get("BOKIN_CONFIG") or root / "config.toml")
    if cfg.is_file():
        try:
            import tomllib
            return tomllib.loads(cfg.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"Cảnh báo: không đọc được {cfg} ({e}).")
    return {}


def resolve_data_dir(root, explicit, cfg):
    """Giống backend/bokin/config.py: BOKIN_DATA_DIR > [server].data_dir trong config.toml > data."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    val = os.environ.get("BOKIN_DATA_DIR") or (cfg.get("server") or {}).get("data_dir") or "data"
    p = Path(val).expanduser()
    return (p if p.is_absolute() else root / p).resolve()


# ------------------------------------------------------------------ app có đang chạy không?

def http_running(ports, target):
    """Trả về lý do (chuỗi) nếu có app trả lời trên cổng cục bộ và có thể đang dùng thư mục đích."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # bỏ qua proxy hệ thống
    for port in sorted(ports):
        base = f"http://127.0.0.1:{port}"
        try:
            opener.open(base + "/api/health", timeout=2).read()
        except urllib.error.HTTPError:
            pass  # có máy chủ trả lời (vd. 401 khi đã bật đăng nhập) -> coi là đang chạy
        except Exception:
            continue
        try:
            info = json.loads(opener.open(base + "/api/settings", timeout=3).read())
            other = Path(info["data_dir"])
            if other.exists() and other.resolve() != target:
                print(f"  Ghi chú: app ở cổng {port} dùng thư mục dữ liệu khác ({other}), không ảnh hưởng.")
                continue
        except Exception:
            pass
        return f"app đang trả lời ở {base} (có thể đang dùng {target})"
    return None


def proc_running():
    found = []
    proc = Path("/proc")
    if not proc.is_dir():
        return found
    me = os.getpid()
    for d in proc.iterdir():
        if not d.name.isdigit() or int(d.name) == me:
            continue
        try:
            argv = (d / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")
        except OSError:
            continue
        # python -m bokin.main  /  uvicorn bokin.main:app (cả trong container Docker)
        if any(x == "bokin.main" or x.startswith("bokin.main:") for x in argv):
            found.append(f"PID {d.name}: {' '.join(argv).strip()[:120]}")
    return found


# ------------------------------------------------------------------ giải nén an toàn

def safe_name(name):
    p = PurePosixPath(name.replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or (p.parts and ":" in p.parts[0]):
        die(f"bản sao lưu có đường dẫn không an toàn: {name}")
    return p


def extract(archive, dest):
    name = archive.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:  # sai CRC -> BadZipFile khi đọc
            for info in zf.infolist():
                safe_name(info.filename)
                zf.extract(info, dest)
                if not info.is_dir():
                    t = time.mktime(info.date_time + (0, 0, -1))
                    os.utime(dest / info.filename, (t, t))
    elif name.endswith((".tar.gz", ".tgz", ".tar")):
        with tarfile.open(archive, "r:*") as tf:
            if hasattr(tarfile, "data_filter"):
                tf.extractall(dest, filter="data")
            else:  # Python cũ: tự kiểm tra
                for m in tf.getmembers():
                    safe_name(m.name)
                    if not (m.isfile() or m.isdir()):
                        die(f"bản sao lưu chứa mục không phải tệp/thư mục: {m.name}")
                    tf.extract(m, dest)
    else:
        die("chỉ nhận bản sao lưu .tar.gz hoặc .zip do scripts/backup tạo.")


def verify(stage):
    db = stage / DB_NAME
    if not db.is_file():
        die(f"bản sao lưu không có {DB_NAME}.")
    man = None
    mpath = stage / MANIFEST
    if mpath.is_file():
        man = json.loads(mpath.read_text(encoding="utf-8"))
    else:
        print(f"  Cảnh báo: thiếu {MANIFEST} — chỉ kiểm tra được CSDL, không so được số tệp.")
    con = sqlite3.connect(str(db))
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        counts = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
    finally:
        con.close()
    if integrity != "ok":
        die(f"CSDL trong bản sao lưu không qua integrity_check: {integrity}")
    n, size = 0, 0
    for dirpath, _, filenames in os.walk(stage):
        for fn in filenames:
            f = Path(dirpath) / fn
            if f.parent == stage and fn in (DB_NAME, MANIFEST, DB_NAME + "-wal", DB_NAME + "-shm", DB_NAME + "-journal"):
                continue
            n += 1
            size += f.stat().st_size
    problems = []
    if man:
        want = man.get("db", {}).get("tables", {})
        for t, c in want.items():
            if counts.get(t) != c:
                problems.append(f"bảng {t}: có {counts.get(t)} dòng, BACKUP_INFO ghi {c}")
        wf = man.get("files", {})
        if wf.get("count") != n or wf.get("bytes") != size:
            problems.append(f"tệp media: có {n} tệp / {size} byte, BACKUP_INFO ghi {wf.get('count')} / {wf.get('bytes')}")
    if problems:
        die("bản sao lưu không khớp BACKUP_INFO.json:\n  - " + "\n  - ".join(problems))
    print(f"  Kiểm tra: integrity_check = ok, {counts.get('projects', '?')} dự án, {n} tệp media ({mb(size)})"
          + (", khớp BACKUP_INFO.json" if man else ""))
    if man:
        print(f"  Bản sao lưu tạo lúc {man.get('created_at')} trên máy {man.get('host')}"
              + (f", mã nguồn {man['git_commit']}" if man.get("git_commit") else ""))
    return man


def chown_tree(path, uid, gid):
    for dirpath, dirnames, filenames in os.walk(path):
        os.chown(dirpath, uid, gid)
        for n in filenames:
            os.chown(os.path.join(dirpath, n), uid, gid, follow_symlinks=False)


def main():
    ap = argparse.ArgumentParser(prog="restore", description="Khôi phục BOKIN MV Studio từ bản sao lưu.")
    ap.add_argument("archive", help="tệp backups/bokin_YYYYmmdd-HHMMSS.tar.gz (hoặc .zip)")
    ap.add_argument("--root", required=True, help=argparse.SUPPRESS)
    ap.add_argument("--target", help="thư mục dữ liệu đích (mặc định: BOKIN_DATA_DIR hoặc data_dir trong config.toml)")
    ap.add_argument("--force", action="store_true", help="vẫn khôi phục dù có vẻ app đang chạy")
    ap.add_argument("--verify-only", action="store_true", help="chỉ giải nén ra chỗ tạm và kiểm tra, không đổi dữ liệu")
    ap.add_argument("--external-running", default="", help=argparse.SUPPRESS)  # restore.ps1 truyền tiến trình tìm thấy
    a = ap.parse_args()

    root = Path(a.root).resolve()
    cfg = read_config(root)
    archive = Path(a.archive).expanduser().resolve()
    if not archive.is_file():
        die(f"không thấy tệp {archive}")
    target = resolve_data_dir(root, a.target, cfg)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")

    print("BOKIN MV Studio — khôi phục")
    print(f"  Bản sao lưu: {archive} ({mb(archive.stat().st_size)})")
    if a.verify_only:
        stage = archive.parent / f".bokin-verify-{stamp}"
        print("  Chế độ: chỉ kiểm tra (không thay đổi dữ liệu)")
    else:
        print(f"  Thư mục đích: {target}")
        if target.exists() and not target.is_dir():
            die(f"{target} không phải thư mục.")
        if target.is_dir() and os.path.ismount(target):
            die(f"{target} là điểm mount, không đổi tên được. Khôi phục vào thư mục khác (--target) rồi chép sang.")
        live = (target / DB_NAME).exists()
        if live and not a.force:
            reasons = []
            ports = {int((cfg.get("server") or {}).get("port") or 8000)}
            if os.environ.get("BOKIN_PORT", "").isdigit():
                ports.add(int(os.environ["BOKIN_PORT"]))
            r = http_running(ports, target)
            if r:
                reasons.append(r)
            reasons += proc_running()
            if a.external_running.strip():
                reasons += [x.strip() for x in a.external_running.split(";") if x.strip()]
            if reasons:
                die("có vẻ BOKIN MV Studio đang chạy:\n  - " + "\n  - ".join(reasons)
                    + "\nHãy tắt app trước (systemctl stop bokin-mv-studio / docker compose stop app / đóng cửa sổ"
                      " start.bat), hoặc thêm --force nếu chắc chắn app không dùng thư mục đích.")
        stage = target.parent / f".{target.name}.restore-{stamp}"
    stage.parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(stage.parent).free
    if free < archive.stat().st_size * 1.2:
        die(f"có thể không đủ chỗ trống ở {stage.parent} (còn {mb(free)}).")

    stage.mkdir()
    ok = False
    try:
        print("  Đang giải nén...", flush=True)
        try:
            extract(archive, stage)
        except (tarfile.TarError, zipfile.BadZipFile, EOFError, zlib.error) as e:
            die(f"bản sao lưu bị hỏng hoặc không đọc được: {e}")
        verify(stage)
        (stage / MANIFEST).unlink(missing_ok=True)
        ok = True
    finally:
        if not ok or a.verify_only:
            shutil.rmtree(stage, ignore_errors=True)
    if a.verify_only:
        print("Bản sao lưu dùng được.")
        return

    old = None
    try:
        if target.exists():
            if any(target.iterdir()):
                old = target.parent / f"{target.name}.before-restore-{stamp}"
                target.rename(old)
            else:
                target.rmdir()
        stage.rename(target)
    except OSError as e:
        die(f"không đổi tên được thư mục ({e}). App có đang mở tệp trong {target}?\n"
            f"Dữ liệu đã giải nén và kiểm tra nằm ở {stage}" + (f"; dữ liệu cũ ở {old}" if old else ""))
    if os.name == "posix" and os.geteuid() == 0:  # chạy bằng root: trả quyền cho user chạy app
        st = (old or target.parent).stat()
        if st.st_uid != 0:
            chown_tree(target, st.st_uid, st.st_gid)
            print(f"  Đã đặt chủ sở hữu {st.st_uid}:{st.st_gid} (giống {'thư mục cũ' if old else target.parent}).")
    print(f"Đã khôi phục vào {target}")
    if old is not None:
        print(f"Dữ liệu trước khi khôi phục được giữ ở {old} — xóa khi đã kiểm tra app chạy ổn.")
    print("Khởi động lại app rồi mở trang chủ để kiểm tra danh sách dự án.")


if __name__ == "__main__":
    main()
'@

$pyArgs = @($Archive, "--root", $Root)
if ($Target) { $pyArgs += @("--target", $Target) }
if ($Force) { $pyArgs += "--force" }
if ($VerifyOnly) { $pyArgs += "--verify-only" }
if (-not $Force -and -not $VerifyOnly) {
    # Python không đọc được dòng lệnh tiến trình trên Windows: tìm ở đây rồi chuyển cho phần kiểm tra
    $running = @()
    try {
        $running += @(Get-CimInstance Win32_Process -ErrorAction Stop |
            Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -and $_.CommandLine -match '(^|\s)bokin\.main(:\S*)?(\s|$)' } |
            ForEach-Object { "PID $($_.ProcessId): $($_.CommandLine)" })
    } catch { }
    try {
        $svc = Get-Service -Name "BokinMVStudio" -ErrorAction Stop
        if ($svc.Status -eq "Running") { $running += "dịch vụ Windows BokinMVStudio đang chạy" }
    } catch { }
    if ($running.Count -gt 0) { $pyArgs += @("--external-running", (($running -join "; ") -replace '"', '')) }
}
Invoke-BokinPython $code $pyArgs
exit $script:BokinExit

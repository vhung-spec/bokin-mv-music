# Vận hành BOKIN MV Studio

Tài liệu cho người quản trị máy chủ: triển khai (Docker hoặc không), HTTPS, sao lưu/khôi phục, nâng cấp, nhật ký,
dung lượng đĩa, chạy như dịch vụ trên Linux/Windows, mạng LAN và bảo mật.
Cài đặt nhanh để dùng thử: xem [`README.md`](../README.md).

> **Bảo mật — đọc trước:** app **có đăng nhập và phân quyền** (Quản trị / Người dựng / Người duyệt). Lần đầu mở app
> sẽ được yêu cầu tạo tài khoản quản trị — làm ngay sau khi cài, trước khi báo địa chỉ cho người khác. Xem mục 10.

## Mục lục

1. [Tổng quan: chạy gì, dữ liệu nằm đâu](#1-tổng-quan-chạy-gì-dữ-liệu-nằm-đâu)
2. [Triển khai bằng Docker (khuyên dùng trên máy chủ Linux)](#2-triển-khai-bằng-docker-khuyên-dùng-trên-máy-chủ-linux)
3. [Triển khai không dùng Docker + chạy như dịch vụ](#3-triển-khai-không-dùng-docker--chạy-như-dịch-vụ)
4. [HTTPS](#4-https)
5. [Sao lưu và khôi phục](#5-sao-lưu-và-khôi-phục)
6. [Nâng cấp phiên bản](#6-nâng-cấp-phiên-bản)
7. [Nhật ký (log)](#7-nhật-ký-log)
8. [Quản lý dung lượng đĩa](#8-quản-lý-dung-lượng-đĩa)
9. [Mạng LAN và tường lửa](#9-mạng-lan-và-tường-lửa)
10. [Bảo mật, tài khoản, YouTube](#10-bảo-mật)
11. [Xử lý sự cố](#11-xử-lý-sự-cố)
12. [Tra cứu nhanh](#12-tra-cứu-nhanh)

---

## 1. Tổng quan: chạy gì, dữ liệu nằm đâu

- **Hai tiến trình** dùng chung thư mục dữ liệu: **web** (`python -m bokin.main`, FastAPI/uvicorn — API + giao diện đã build
  sẵn trong `frontend/dist`, không cần Node.js, cổng mặc định **8000**) và **worker** (`python -m bokin.worker` — chạy
  hàng đợi tác vụ: tạo ảnh/video, xuất MV). `scripts/start.*`, `docker compose`, dịch vụ systemd đều chạy đủ hai.
  Khởi động lại web không làm mất tác vụ đang chạy. Cấu hình cũ có `[workers] embedded = true` thì hàng đợi chạy ngay
  trong web (một tiến trình, như bản trước). Không tăng `--workers` của uvicorn.
- Cần **FFmpeg + ffprobe** trong PATH (Docker image đã có sẵn).
- Kiểm tra sống: `GET /api/health` → `{"ok": true}`.

| Thứ | Ở đâu | Ghi chú |
|---|---|---|
| Cấu hình | `config.toml` ở gốc repo (hoặc đường dẫn trong `BOKIN_CONFIG`) | Không chứa khóa API. Mẫu: `config.example.toml` |
| Khóa API | Biến môi trường `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `ELEVENLABS_API_KEY`, `BOKIN_FLOW_AGENT_TOKEN` (trình chạy Google Flow, xem `tools/flow_agent/README.md`) | `.env` (Docker), `/etc/bokin-mv-studio.env` (systemd), biến của dịch vụ (Windows) |
| Thư mục dữ liệu | `data/` (đổi bằng `[server] data_dir` hoặc biến `BOKIN_DATA_DIR`) | Docker: `./data` trên máy chủ = `/data` trong container |
| CSDL | `data/bokin.db` (SQLite, chế độ WAL) + `bokin.db-wal`, `bokin.db-shm` | **Không chép riêng `bokin.db`** — dữ liệu mới có thể còn nằm trong `-wal` (kể cả sau khi tắt app). Dùng `scripts/backup.*` |
| Media dự án | `data/projects/<id>/{audio,refs,images,clips,exports}` | Giữ mọi phiên bản ảnh/clip, mọi MP4 đã xuất |
| Cache render | `data/projects/<id>/cache/` | Tạo lại được; dọn bằng `tools/cleanup_cache.py` |
| Tệp tạm | `data/tmp/` | Tệp tải lên dở, gói `.bokin.zip` vừa tải về; dọn được |

---

## 2. Triển khai bằng Docker (khuyên dùng trên máy chủ Linux)

Cần Docker Engine 24+ và plugin `docker compose` v2. Tệp liên quan: `Dockerfile`, `docker-compose.yml`, `.dockerignore`,
`deploy/Caddyfile`.

### 2.1 Lần đầu

```bash
git clone https://github.com/vhung-spec/bokin-mv-music.git /opt/bokin-mv-music
cd /opt/bokin-mv-music

cp config.example.toml config.toml        # BẮT BUỘC có (gắn vào /app/config.toml, chỉ đọc)
mkdir -p data                             # dữ liệu; tạo bằng chính user sẽ quản trị
cat > .env <<EOF
BOKIN_UID=$(id -u)
BOKIN_GID=$(id -g)
# BOKIN_PORT=8000
# OPENAI_API_KEY=...       (ChatGPT viết kịch bản, GPT Image)
# GEMINI_API_KEY=...       (ảnh Gemini + video Veo — model của Google Flow)
# ANTHROPIC_API_KEY=...    (Claude, nếu dùng)
# ELEVENLABS_API_KEY=...
EOF
chmod 600 .env                            # .env chứa khóa API: chỉ chủ sở hữu đọc được

docker compose up -d --build
docker compose ps                         # STATUS phải là "Up ... (healthy)" sau ~30 giây
curl -s http://127.0.0.1:8000/api/health  # {"ok":true}
```

Máy Windows trong LAN mở `http://<IP-máy-chủ>:8000`.

Giải thích:
- Container chạy bằng **user thường** có UID/GID = `BOKIN_UID`/`BOKIN_GID` (mặc định 1000). Thư mục `./data` phải thuộc
  về UID đó, nếu không app báo `unable to open database file` và khởi động lại liên tục (xem [mục 11](#11-xử-lý-sự-cố)).
- `./data` và `./config.toml` phải **có sẵn**: compose cố ý báo lỗi `bind source path does not exist` thay vì tự tạo
  (tự tạo thì thành thư mục của root, app không ghi được).
- Khóa API: chỉ ghi trong `.env` (hoặc biến môi trường của shell chạy `docker compose`). `docker-compose.yml` chỉ chứa
  **tên** biến. `.env` đã có trong `.gitignore` và `.dockerignore` — không bao giờ vào git hay vào image.
- Trong container app luôn nghe `0.0.0.0:8000`; `[server] host/port` trong `config.toml` **không áp dụng**. Đổi cổng
  phía máy chủ bằng `BOKIN_PORT` trong `.env`.
- Image dùng `config.example.toml` làm cấu hình mặc định; compose gắn `./config.toml` của bạn đè lên.

### 2.2 Dịch vụ AI chạy trên chính máy chủ

Trong container, `127.0.0.1` là chính container. Nếu LLM cục bộ (:8081), máy chủ ảnh (:8082) hay ComfyUI (:8188) chạy
trên máy chủ, sửa `config.toml`:

```toml
[script.openai_compat]
base_url = "http://host.docker.internal:8081/v1"
[image.local_sd]
url = "http://host.docker.internal:8082"
[image.comfyui]
url = "http://host.docker.internal:8188"
[video.comfyui]
url = "http://host.docker.internal:8188"
```

(`docker-compose.yml` đã khai báo `host.docker.internal`.) Các dịch vụ đó phải nghe trên địa chỉ container tới được, ví dụ
`llama_cpp.server --host 0.0.0.0 ...`, `tools/local_image_server.py --host 0.0.0.0`, ComfyUI `--listen 0.0.0.0` — và
**chặn các cổng này với LAN** bằng tường lửa (chúng không có xác thực).

### 2.3 Lệnh hằng ngày

```bash
docker compose ps                          # trạng thái, healthy/unhealthy
docker compose logs -f --tail=200 app      # nhật ký
docker compose restart app                 # khởi động lại (sau khi sửa config.toml)
docker compose stop app / start app        # tắt / bật
docker compose exec app python /app/tools/cleanup_cache.py          # xem cache có thể dọn
docker compose exec app python /app/tools/cleanup_cache.py --apply  # dọn
```

Container tự bật lại khi máy chủ khởi động (`restart: unless-stopped`) nếu dịch vụ Docker được bật
(`sudo systemctl enable docker`).

### 2.4 Chuyển từ cài đặt thường sang Docker

1. Sao lưu: `bash scripts/backup.sh`.
2. Tắt bản đang chạy (`sudo systemctl disable --now bokin-mv-studio` hoặc đóng `start.sh`).
3. Nếu `data_dir` không phải `data/`, chép dữ liệu về `./data` (hoặc sửa nguồn của volume `./data` trong compose).
4. Trao quyền: `sudo chown -R "$(id -u):$(id -g)" data` (khớp `BOKIN_UID`/`BOKIN_GID` trong `.env`).
5. `docker compose up -d --build`.

---

## 3. Triển khai không dùng Docker + chạy như dịch vụ

### 3.1 Linux (systemd)

```bash
sudo apt install -y ffmpeg python3-venv git
sudo useradd --system --create-home --home-dir /var/lib/bokin --shell /usr/sbin/nologin bokin
sudo git clone https://github.com/vhung-spec/bokin-mv-music.git /opt/bokin-mv-music
sudo chown -R bokin:bokin /opt/bokin-mv-music
sudo -u bokin bash /opt/bokin-mv-music/scripts/install.sh        # tạo backend/.venv, config.toml

# Khóa API (nếu dùng) — file chỉ root đọc, systemd nạp trước khi hạ quyền xuống user bokin
sudo install -m 600 -o root -g root /dev/null /etc/bokin-mv-studio.env
sudo nano /etc/bokin-mv-studio.env       # OPENAI_API_KEY=... GEMINI_API_KEY=... (mỗi dòng KEY=giá-trị, không "export")

sudo cp /opt/bokin-mv-music/deploy/bokin-mv-studio.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now bokin-mv-studio
systemctl status bokin-mv-studio
journalctl -u bokin-mv-studio -f
```

- Repo ở chỗ khác hoặc user khác: `sudo systemctl edit --full bokin-mv-studio` sửa `User`, `WorkingDirectory`,
  `ExecStart` (hoặc sửa file trước khi chép).
- Cổng và host đọc từ `config.toml` (`[server]`). Sửa xong: `sudo systemctl restart bokin-mv-studio`.
- Dịch vụ tự khởi động lại khi lỗi (`Restart=on-failure`), khi tắt chờ tối đa 60 giây để tác vụ dừng gọn.
- Mọi lệnh bảo trì (git, backup, cleanup) chạy bằng user `bokin`: `sudo -u bokin ...` — tránh tạo tệp thuộc root trong
  thư mục dữ liệu.

### 3.2 Windows — chạy thủ công

`scripts\install.bat` (lần đầu) rồi `scripts\start.bat` (mỗi lần dùng; đóng cửa sổ là tắt app). Phù hợp khi một máy
vừa chạy app vừa dùng app. Muốn app chạy nền và tự bật khi khởi động máy: dùng một trong hai cách dưới.

**Lưu ý chung cho dịch vụ trên Windows**
- Dịch vụ không thấy PATH riêng của user. `winget install Gyan.FFmpeg` cài FFmpeg vào PATH của user hiện tại, nên dịch
  vụ (chạy bằng LocalSystem) sẽ **không tìm thấy ffmpeg**. Cách chắc chắn: giải nén FFmpeg vào `C:\ffmpeg`, thêm
  `C:\ffmpeg\bin` vào **System PATH** (System Properties → Environment Variables → System variables → Path; đừng dùng
  `setx /M` vì cắt PATH dài quá 1024 ký tự), rồi **khởi động lại máy** (Service Control Manager chỉ đọc PATH lúc khởi động).
- Đặt `PYTHONUTF8=1` cho tiến trình app để nhật ký tiếng Việt ghi ra tệp không lỗi mã hóa.
- Các ví dụ dưới giả định repo ở `C:\bokin-mv-music`.

### 3.3 Windows — dịch vụ bằng NSSM (khuyên dùng)

Tải NSSM (`winget install NSSM.NSSM` hoặc nssm.cc), mở **PowerShell (Run as administrator)**:

```powershell
$repo = "C:\bokin-mv-music"
$logs = "C:\ProgramData\BokinMVStudio\logs"
New-Item -ItemType Directory -Force $logs | Out-Null

nssm install BokinMVStudio "$repo\backend\.venv\Scripts\python.exe" "-m bokin.main"
nssm set BokinMVStudio AppDirectory "$repo\backend"
nssm set BokinMVStudio DisplayName "BOKIN MV Studio"
nssm set BokinMVStudio Start SERVICE_AUTO_START
# Biến môi trường: lệnh này GHI ĐÈ toàn bộ danh sách -> luôn ghi đủ mọi biến trong một lệnh
nssm set BokinMVStudio AppEnvironmentExtra PYTHONUTF8=1 OPENAI_API_KEY=sk-... GEMINI_API_KEY=... ANTHROPIC_API_KEY=...
# Nhật ký ra tệp, xoay vòng 10 MB
nssm set BokinMVStudio AppStdout "$logs\app.log"
nssm set BokinMVStudio AppStderr "$logs\app.log"
nssm set BokinMVStudio AppRotateFiles 1
nssm set BokinMVStudio AppRotateOnline 1
nssm set BokinMVStudio AppRotateBytes 10485760
# Tắt êm (Ctrl+C) và chờ tác vụ dừng gọn tới 15 giây trước khi buộc tắt
nssm set BokinMVStudio AppStopMethodConsole 15000

nssm start BokinMVStudio
nssm status BokinMVStudio
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

Quản lý: `services.msc`, hoặc `nssm restart|stop|start BokinMVStudio`; sửa bằng giao diện: `nssm edit BokinMVStudio`;
gỡ: `nssm remove BokinMVStudio confirm`. `scripts\restore.ps1` nhận ra dịch vụ tên `BokinMVStudio` đang chạy.

### 3.4 Windows — Task Scheduler (khi không cài được NSSM)

PowerShell (Run as administrator):

```powershell
$repo = "C:\bokin-mv-music"
$logs = "C:\ProgramData\BokinMVStudio\logs"
New-Item -ItemType Directory -Force $logs | Out-Null
# cmd /c để ghi nhật ký ra tệp; PYTHONUTF8 để tiếng Việt không lỗi
$cmd = "/c set PYTHONUTF8=1&& `"$repo\backend\.venv\Scripts\python.exe`" -m bokin.main >> `"$logs\app.log`" 2>&1"
$action    = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $cmd -WorkingDirectory "$repo\backend"
$trigger   = New-ScheduledTaskTrigger -AtStartup
$settings  = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable `
               -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
               -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount
Register-ScheduledTask -TaskName "BOKIN MV Studio" -Action $action -Trigger $trigger -Settings $settings -Principal $principal
Start-ScheduledTask -TaskName "BOKIN MV Studio"
```

- `-ExecutionTimeLimit 0` là bắt buộc: mặc định Task Scheduler **tự dừng tác vụ sau 72 giờ**.
- Task Scheduler không tự bật lại app một cách đáng tin cậy khi app thoát giữa chừng (chỉ thử lại khi không khởi chạy
  được) — đó là lý do NSSM được khuyên dùng hơn.
- Khóa API: tác vụ chạy bằng SYSTEM nên đặt biến môi trường cấp máy (System variables) rồi khởi động lại máy. Mọi tài
  khoản đăng nhập được máy chủ đều đọc được biến cấp máy — chỉ cấp quyền đăng nhập máy chủ cho người quản trị.
- Tệp `app.log` không tự xoay vòng; xóa định kỳ khi tác vụ đang dừng.
- Tắt: `Stop-ScheduledTask -TaskName "BOKIN MV Studio"`.

---

## 4. HTTPS

App tự nó chỉ nói HTTP. HTTPS do **Caddy** đứng trước (reverse proxy), cấu hình ở `deploy/Caddyfile`, chạy bằng profile
`https` của compose. **HTTPS mã hóa đường truyền, KHÔNG thay cho đăng nhập.**

### 4.1 Trong LAN — chứng chỉ nội bộ (`tls internal`)

Thêm vào `.env`:

```bash
BOKIN_SITE=192.168.1.10        # IP tĩnh của máy chủ; hoặc tên nội bộ: mv.bokin.lan; nhiều tên: "mv.bokin.lan, 192.168.1.10"
BOKIN_TLS=internal
BOKIN_BIND=127.0.0.1           # (khuyên) cổng 8000 chỉ mở cho chính máy chủ -> người dùng bắt buộc đi qua HTTPS
```

```bash
docker compose --profile https up -d
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./bokin-caddy-root.crt
```

Cài `bokin-caddy-root.crt` lên **từng máy Windows** dùng app (một lần):
- Nhấp đúp tệp → *Install Certificate* → *Local Machine* → *Place all certificates in the following store* →
  **Trusted Root Certification Authorities** → Finish; hoặc
- PowerShell (Run as administrator): `certutil -addstore -f Root C:\path\bokin-caddy-root.crt`
- Nhiều máy trong domain: đẩy bằng Group Policy (Computer Configuration → Policies → Windows Settings → Security Settings
  → Public Key Policies → Trusted Root Certification Authorities).

Rồi mở `https://192.168.1.10` (Chrome/Edge dùng kho chứng chỉ của Windows). Gốc CA của Caddy có hạn ~10 năm và nằm trong
volume `caddy_data` — **đừng xóa volume này** (`docker compose down -v` sẽ xóa!), nếu không phải cài lại chứng chỉ gốc
mới cho mọi máy. Tên dùng để truy cập phải nằm trong `BOKIN_SITE` (truy cập bằng tên khác sẽ lỗi chứng chỉ). Nếu dùng tên
như `mv.bokin.lan`, thêm bản ghi DNS nội bộ (router/DNS server) trỏ về IP máy chủ.

### 4.2 Tên miền công khai — Let's Encrypt

Chỉ dùng **sau khi đã bật đăng nhập**. `.env`:

```bash
BOKIN_SITE=mv.bokin.vn         # DNS A trỏ về IP công khai của máy chủ
BOKIN_TLS=it@bokin.vn          # email nhận thông báo về chứng chỉ
```

Cần mở cổng 80 và 443 từ Internet tới máy chủ. Caddy tự xin và gia hạn chứng chỉ, tự chuyển HTTP → HTTPS.

### 4.3 Không dùng Docker

Cài Caddy trên máy chủ (`sudo apt install caddy`; Windows: tải `caddy.exe` từ caddyserver.com), dùng lại
`deploy/Caddyfile` nhưng đổi `reverse_proxy app:8000` thành `reverse_proxy 127.0.0.1:8000`, đặt `BOKIN_SITE`/`BOKIN_TLS`
trong môi trường của dịch vụ Caddy, và đổi `[server] host = "127.0.0.1"` trong `config.toml` để app chỉ nhận kết nối qua Caddy.
Gốc CA nội bộ khi đó nằm ở thư mục dữ liệu của Caddy (Linux: `/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt`).

---

## 5. Sao lưu và khôi phục

### 5.1 Bản sao lưu gồm gì

| Có | Không có (tạo lại được hoặc lưu riêng) |
|---|---|
| CSDL `bokin.db` — chép **trực tuyến** bằng sqlite3 backup API, nhất quán dù app đang chạy, đã qua `integrity_check` | `data/tmp/` |
| Toàn bộ `data/projects/<id>/` (nhạc, ảnh tham chiếu, mọi phiên bản ảnh/clip, MP4 đã xuất, bộ dựng Premiere) | `data/projects/*/cache/` (đoạn render), `*.part.mp4` |
| Các tệp/thư mục khác ở gốc thư mục dữ liệu (vd. `library/`) | `config.toml`, `.env` / khóa API — **tự lưu riêng** (khóa trong trình quản lý mật khẩu) |
| `BACKUP_INFO.json`: thời điểm, máy, commit mã nguồn, số dòng từng bảng, số tệp và byte | |

Mỗi bản là **bản đầy đủ** (không tăng dần): 14 bản ≈ 14 lần dung lượng dữ liệu. Đặt thư mục sao lưu trên ổ khác và chỉnh
`--keep` cho vừa (xem [mục 8](#8-quản-lý-dung-lượng-đĩa)).

### 5.2 Chạy sao lưu

Linux (cài thường hoặc Docker — chạy trên máy chủ, app vẫn chạy được):

```bash
bash scripts/backup.sh                              # -> backups/bokin_YYYYmmdd-HHMMSS.tar.gz, giữ 14 bản
bash scripts/backup.sh --out /mnt/nas/bokin --keep 30
sudo -u bokin bash /opt/bokin-mv-music/scripts/backup.sh   # cài bằng systemd: chạy bằng user của app
```

Windows (Windows không có `sqlite3.exe`; script dùng Python của `backend\.venv`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup.ps1          # -> backups\bokin_YYYYmmdd-HHMMSS.zip
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup.ps1 -OutDir D:\SaoLuu\bokin -Keep 30
```

Tùy chọn chung: thư mục dữ liệu (`--data-dir` / `-DataDir`, mặc định theo `BOKIN_DATA_DIR` → `config.toml` → `data/`),
nơi lưu (`--out` / `-OutDir`, mặc định `backups/` ở gốc repo), số bản giữ lại (`--keep` / `-Keep`, mặc định 14 hoặc biến
`BOKIN_BACKUP_KEEP`; `0` = không xóa bản cũ). Script dừng với thông báo rõ nếu không đủ chỗ trống. Nên chạy lúc ít người
dùng; nếu có tệp bị xóa đúng lúc đang nén, script bỏ qua tệp đó và ghi cảnh báo.

> Khi chạy bằng root, script tự trả `bokin.db-wal`/`-shm` (nếu vừa tạo) về chủ sở hữu của CSDL để app không bị khóa ngoài.
> Dù vậy, nên chạy bằng đúng user của app.

### 5.3 Lên lịch

Linux — cron của user chạy app (`sudo -u bokin crontab -e`; Docker: user sở hữu `./data`). Tạo trước thư mục đích:
`sudo install -d -o bokin -g bokin -m 700 /srv/backup/bokin`.

```cron
# 02:30 hằng ngày: sao lưu; 03:15 Chủ nhật: dọn cache render cũ hơn 7 ngày
30 2 * * *  bash /opt/bokin-mv-music/scripts/backup.sh --out /srv/backup/bokin >> /var/lib/bokin/backup.log 2>&1
15 3 * * 0  /opt/bokin-mv-music/backend/.venv/bin/python /opt/bokin-mv-music/tools/cleanup_cache.py --apply -q >> /var/lib/bokin/cleanup.log 2>&1
```

(Docker: dòng dọn cache dùng `cd /opt/bokin-mv-music && docker compose exec -T app python /app/tools/cleanup_cache.py --apply -q`.)

Windows — Task Scheduler, PowerShell (Run as administrator):

```powershell
$repo = "C:\bokin-mv-music"
New-Item -ItemType Directory -Force D:\SaoLuu\bokin | Out-Null     # thư mục phải có trước (tệp log nằm trong đó)
$arg = "-NoProfile -ExecutionPolicy Bypass -Command `"& '$repo\scripts\backup.ps1' -OutDir 'D:\SaoLuu\bokin' *>> 'D:\SaoLuu\bokin\backup.log'`""
Register-ScheduledTask -TaskName "BOKIN sao luu" -User "SYSTEM" -RunLevel Highest `
  -Action  (New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arg) `
  -Trigger (New-ScheduledTaskTrigger -Daily -At 2:30am) `
  -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 6))
```

**Chép ra ngoài máy chủ**: ít nhất một bản ở nơi khác (NAS, ổ di động, cloud của công ty), ví dụ
`rsync -a --delete /srv/backup/bokin/ nas:/backup/bokin/` sau khi sao lưu. Bản sao lưu chứa toàn bộ nội dung dự án:
thư mục chứa nó chỉ để người quản trị đọc (`chmod 700`), mã hóa nếu đưa ra ngoài công ty.

### 5.4 Kiểm tra bản sao lưu (nên làm hằng tháng)

```bash
bash scripts/restore.sh backups/bokin_20261202-023000.tar.gz --verify-only
```
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore.ps1 backups\bokin_20261202-023000.zip -VerifyOnly
```

Giải nén ra thư mục tạm, chạy `integrity_check`, so số dòng từng bảng và số tệp/byte với `BACKUP_INFO.json`, rồi xóa thư
mục tạm. Không đụng tới dữ liệu đang dùng.

### 5.5 Khôi phục

Script **từ chối chạy** nếu thư mục đích đang có CSDL và app có vẻ đang chạy (trả lời ở cổng trong `config.toml`, có tiến
trình `bokin.main` — kể cả trong container —, hoặc dịch vụ `BokinMVStudio` đang chạy). `--force` / `-Force` bỏ qua kiểm
tra này; chỉ dùng khi chắc chắn. Dữ liệu cũ **không bị xóa**: được đổi tên thành `<thư-mục>.before-restore-<thời-điểm>`.
Nhận cả `.tar.gz` lẫn `.zip` (khôi phục chéo Linux ↔ Windows được).

Cài bằng systemd:
```bash
sudo systemctl stop bokin-mv-studio
sudo -u bokin bash /opt/bokin-mv-music/scripts/restore.sh /srv/backup/bokin/bokin_20261202-023000.tar.gz
sudo systemctl start bokin-mv-studio
```

Docker:
```bash
docker compose stop app
bash scripts/restore.sh backups/bokin_20261202-023000.tar.gz        # đích mặc định: ./data
docker compose start app
```
(Chạy bằng `sudo` thì tệp khôi phục được tự trả về chủ sở hữu của thư mục `data` cũ.)

Windows:
```powershell
nssm stop BokinMVStudio            # hoặc đóng cửa sổ start.bat / Stop-ScheduledTask
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\restore.ps1 D:\SaoLuu\bokin\bokin_20261202-023000.zip
nssm start BokinMVStudio
```

Khôi phục vào chỗ khác (thử nghiệm, máy mới): thêm `--target /đường/dẫn/data` (`-Target D:\bokin-data`), rồi trỏ
`data_dir`/`BOKIN_DATA_DIR` tới đó. Sau khi mở app kiểm tra danh sách dự án, vài ảnh/clip và một MP4 đã xuất, xóa thư mục
`*.before-restore-*`. `config.toml` và khóa API không nằm trong bản sao lưu — đặt lại trên máy mới.

---

## 6. Nâng cấp phiên bản

Giao diện đã build sẵn trong repo (`frontend/dist`), không cần Node.js trên máy chủ. Trước khi nâng cấp: mở **Hàng đợi tác
vụ** trong app, đợi các tác vụ đang chạy xong (tác vụ tính phí bị ngắt đúng lúc gửi sẽ chuyển sang "Chờ đối soát" và phải kiểm
tra lại) và báo người dùng.

Cài bằng systemd:
```bash
cd /opt/bokin-mv-music
sudo -u bokin bash scripts/backup.sh                     # 1. sao lưu
sudo -u bokin git log -1 --oneline                       #    ghi lại commit hiện tại để quay lui
sudo systemctl stop bokin-mv-studio                      # 2. tắt
sudo -u bokin git pull                                   # 3. lấy mã mới
sudo -u bokin backend/.venv/bin/pip install -r backend/requirements.txt -q
sudo -u bokin git diff HEAD@{1} -- config.example.toml   # 4. xem có mục cấu hình mới -> chép sang config.toml nếu cần
sudo systemctl start bokin-mv-studio                     # 5. bật
curl -s http://127.0.0.1:8000/api/health && journalctl -u bokin-mv-studio -n 30 --no-pager
```

Docker:
```bash
cd /opt/bokin-mv-music
bash scripts/backup.sh
git log -1 --oneline
git pull
git diff HEAD@{1} -- config.example.toml docker-compose.yml
docker compose build --pull          # --pull: lấy bản vá bảo mật mới của image gốc
docker compose up -d                 # thay container (tắt bản cũ, bật bản mới)
docker compose ps && docker compose logs --tail=30 app
docker image prune -f                # xóa image cũ không dùng
```

Windows: sao lưu → `nssm stop BokinMVStudio` → `git pull` → `backend\.venv\Scripts\python.exe -m pip install -r
backend\requirements.txt` → so `config.example.toml` → `nssm start BokinMVStudio`.

Worker chạy tiến trình riêng (mặc định từ bản 1.2) thì **khởi động lại cả worker**:
- systemd: `sudo systemctl restart bokin-mv-worker`
- Docker: `docker compose up -d` (thay cả `app` và `worker`)
- Windows:
  - `scripts\start.bat` chạy cả web lẫn worker: đóng cửa sổ rồi chạy lại.
  - Nếu đã cài worker thành dịch vụ NSSM riêng (`scripts\start_worker.bat`): khởi động lại dịch vụ đó.

Như vậy web và worker chạy cùng một mã.

Sau nâng cấp: mở trang **Cài đặt dịch vụ** xem trạng thái ba dịch vụ, mở một dự án cũ, xuất thử bản nháp.

**Lên 1.4 từ 1.3:**
- Không cần bước chuyển đổi: CSDL tự thêm bảng `assignments`, `tool_presets`, `cost_entries` khi mở.
- `config.example.toml` có thêm `[pricing.credit_unit_price]` (tùy chọn).
- Nên chạy nghiệm thu trên bản sao trước (mục 10.5).

**Lên 1.5 từ 1.4:**
- Không đổi CSDL, không cần bước chuyển đổi. Dữ liệu 1.4 (lượt giao, clip, chi phí lô, cờ hát nhép) giữ nguyên.
- Mặc định app **chỉ lên ý tưởng + tạo ảnh** (`[app] clip_workflow = false`): khu Giao clip / Xuất MV thay bằng khu
  **Bàn giao**. Muốn giữ cách làm 1.4, thêm vào `config.toml` rồi khởi động lại web + worker:
  ```toml
  [app]
  clip_workflow = true
  ```
- Chi tiết: mục 10.6.

**Quay lui**: tắt app → `git checkout <commit-cũ>` (cũng ghi trong `BACKUP_INFO.json` của bản sao lưu) → cài lại
requirements → nếu bản mới đã đổi CSDL hoặc có lỗi dữ liệu, khôi phục bản sao lưu vừa tạo ở bước 1 → bật app. Docker:
`git checkout <commit-cũ> && docker compose up -d --build`.

---

## 7. Nhật ký (log)

App ghi nhật ký ra stdout/stderr (mức INFO: khởi động, yêu cầu HTTP, lỗi tác vụ). Lịch sử và lỗi từng tác vụ AI/xuất video
xem trong app: **Hàng đợi tác vụ**.

| Cách chạy | Xem nhật ký | Giữ bao lâu |
|---|---|---|
| systemd | `journalctl -u bokin-mv-studio -f`; `--since "2 hours ago"`; `-p warning` (chỉ cảnh báo/lỗi) | Theo journald (`SystemMaxUse=` trong `/etc/systemd/journald.conf`) |
| Docker | `docker compose logs -f --tail=200 app`; `docker compose logs caddy` | Xoay vòng 10 MB × 5 tệp (app), 10 MB × 3 (caddy) — đặt trong `docker-compose.yml` |
| NSSM | `C:\ProgramData\BokinMVStudio\logs\app.log` | Xoay vòng 10 MB (AppRotate*) |
| Task Scheduler | `C:\ProgramData\BokinMVStudio\logs\app.log` | Không tự xoay — xóa định kỳ |
| start.bat / start.sh | Cửa sổ dòng lệnh | Mất khi đóng cửa sổ |

Sao lưu/dọn cache theo lịch: ghi vào tệp log như ví dụ ở [mục 5.3](#53-lên-lịch) — kiểm tra định kỳ có dòng `LỖI:` không.

---

## 8. Quản lý dung lượng đĩa

Những gì lớn dần:

| Thứ | Tăng khi | Xử lý |
|---|---|---|
| `projects/*/images`, `clips` | Mỗi lần tạo ảnh/clip (mọi phiên bản cũ đều được giữ) | Dữ liệu thật — chuyển sang ổ lớn hơn khi cần |
| `projects/*/exports` | Mỗi lần xuất MP4 / bộ dựng Premiere | Dữ liệu thật |
| `projects/*/cache/segments` | Mỗi lần xuất (đoạn render để lần sau dùng lại) | `tools/cleanup_cache.py` |
| `data/tmp` | Tải lên dở dang, gói `.bokin.zip` tải về | `tools/cleanup_cache.py` |
| `backups/` | Mỗi lần sao lưu (bản đầy đủ) | `--keep`, để trên ổ khác |
| Nhật ký, image Docker cũ | Theo thời gian / mỗi lần nâng cấp | Xem mục 7; `docker image prune -f` |

Xem dung lượng:

```bash
df -h /opt/bokin-mv-music/data
du -sh data/projects/* | sort -h | tail                         # dự án lớn nhất
du -sh data/projects/*/cache data/tmp backups 2>/dev/null | sort -h | tail
```
```powershell
Get-ChildItem data\projects -Directory | ForEach-Object {
  "{0,10:N0} MB  {1}" -f ((Get-ChildItem $_.FullName -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), $_.Name }
```

Dọn cache render và tệp tạm — **mặc định chỉ liệt kê**, thêm `--apply` để xóa; in ra số MB giải phóng:

```bash
python3 tools/cleanup_cache.py                     # xem trước
python3 tools/cleanup_cache.py --apply             # xóa cache cũ hơn 7 ngày, data/tmp cũ hơn 1 ngày
python3 tools/cleanup_cache.py --days 2 --apply    # gấp: dọn mạnh hơn
python3 tools/cleanup_cache.py -v                  # liệt kê từng tệp
```

Chỉ xóa `projects/*/cache/segments/*`, `*.part.mp4` và nội dung `data/tmp` đủ cũ; tự bỏ qua dự án đang có tác vụ xuất
video. Không đụng ảnh, clip, nhạc, MP4 đã xuất, CSDL. Hệ quả duy nhất: lần xuất sau của dự án bị dọn sẽ dựng lại mọi
đoạn (lâu hơn). Windows: `backend\.venv\Scripts\python.exe tools\cleanup_cache.py --apply`.

Nên giữ trống ít nhất ~20% ổ dữ liệu: xuất MV 1080p cần chỗ cho đoạn render, tệp ghép tạm và MP4 cuối cùng lúc.

**Chuyển dữ liệu sang ổ lớn hơn:** sao lưu → tắt app → `rsync -a data/ /mnt/data2/bokin/` (Windows: `robocopy data
E:\bokin-data /E /COPY:DAT`) → đặt `[server] data_dir = "/mnt/data2/bokin"` trong `config.toml` (hoặc `BOKIN_DATA_DIR`;
Docker: đổi nguồn volume `./data` trong `docker-compose.yml`) → bật app, kiểm tra → xóa thư mục cũ. Đường dẫn trong CSDL
là tương đối so với thư mục dữ liệu nên không cần sửa gì khác.

Dự án cũ: **Đóng gói** (nút góc trên của dự án) để lưu `.bokin.zip` vào kho lưu trữ. Lưu ý: hiện app chỉ đánh dấu dự án
là đã lưu trữ, chưa xóa media của nó khỏi đĩa.

---

## 9. Mạng LAN và tường lửa

- Đặt **IP tĩnh** cho máy chủ (hoặc giữ IP cố định bằng DHCP reservation trên router) để địa chỉ app không đổi.
- Chỉ mở cổng app cho **mạng nội bộ**, không port-forward trên router, tắt UPnP. Nhân viên làm từ xa: dùng VPN của công ty
  (WireGuard, Tailscale...), không mở cổng ra Internet.

Linux (ufw) — cài thường:
```bash
sudo ufw allow from 192.168.1.0/24 to any port 8000 proto tcp   # thay bằng dải LAN của công ty
sudo ufw allow from 192.168.1.0/24 to any port 443 proto tcp    # nếu dùng HTTPS (thêm 80 nếu muốn tự chuyển http->https)
sudo ufw enable && sudo ufw status
```

> **Docker bỏ qua ufw:** cổng publish bởi Docker được mở trực tiếp trong iptables, quy tắc ufw **không chặn được**. Với
> Docker, giới hạn bằng `BOKIN_BIND` (vd. IP LAN của máy chủ `192.168.1.10`, hoặc `127.0.0.1` khi chỉ cho vào qua Caddy),
> bằng tường lửa của router/mạng, hoặc quy tắc trong chain `DOCKER-USER` của iptables.

Windows (PowerShell, Run as administrator) — chỉ mạng Private, chỉ cùng subnet:
```powershell
New-NetFirewallRule -DisplayName "BOKIN MV Studio (8000)" -Direction Inbound -Protocol TCP -LocalPort 8000 `
  -Action Allow -Profile Private -RemoteAddress LocalSubnet
Get-NetConnectionProfile          # NetworkCategory phải là Private; nếu Public:
# Set-NetConnectionProfile -InterfaceAlias "Ethernet" -NetworkCategory Private
```

Máy dùng app: Chrome hoặc Edge bản mới, mở `http://<IP-máy-chủ>:8000` (hoặc `https://...` khi dùng Caddy). Kiểm tra từ
máy khác: `Test-NetConnection 192.168.1.10 -Port 8000`.

---

## 10. Bảo mật

1. **Đăng nhập bật sẵn** (`[auth] enabled = true`, mặc định). Lần đầu mở app, màn hình yêu cầu **tạo tài khoản quản
   trị**; sau đó quản trị vào **Tài khoản** (góc phải trên trang chủ) để tạo tài khoản cho từng người:
   - **Quản trị**: mọi việc + quản lý tài khoản + đặt ngân sách dự án.
   - **Người dựng**: làm MV (tạo ảnh/video tính phí, chọn, xuất, đăng YouTube).
   - **Người duyệt**: chỉ xem, nghe, tải bản xuất và **góp ý theo mốc thời gian**; máy chủ từ chối mọi thao tác sửa.
   Phiên đăng nhập là cookie ký HMAC (khóa ký ở `data/secret.key`, tự tạo, quyền 600), hết hạn sau 30 ngày. Sai mật khẩu
   8 lần trong 5 phút thì tên đăng nhập đó bị tạm khóa 5 phút. Khóa tài khoản có hiệu lực ngay cả với phiên đang mở.
   Quên mật khẩu quản trị duy nhất: dừng app, chạy
   `sqlite3 data/bokin.db "DELETE FROM users WHERE role='admin'"` rồi mở app để tạo lại (các tài khoản khác giữ nguyên).
2. **Vẫn nên giữ app trong LAN.** Nếu buộc phải mở ra ngoài (tên miền ở mục 4.2) thì bắt buộc HTTPS (cookie đăng
   nhập đi qua mạng) và mật khẩu mạnh. Chỉ tắt đăng nhập (`[auth] enabled = false`) trên máy một người dùng.
3. **Nhật ký thao tác**: mọi thao tác sửa thành công (ai, lúc nào, làm gì) được ghi vào bảng `audit`; xem trong dự án
   (nút **Góp ý** → thẻ **Nhật ký**). Thao tác bị chặn không ghi.
4. **Khóa API chỉ ở máy chủ**, trong biến môi trường (`.env` chmod 600, `/etc/bokin-mv-studio.env` chmod 600, biến của
   dịch vụ Windows). Không ghi vào `config.toml`, không commit, không gửi qua chat. Giao diện không bao giờ nhận khóa.
   Lộ khóa: thu hồi và tạo khóa mới ở trang quản lý của nhà cung cấp, sửa biến môi trường, khởi động lại app.
5. **Ngân sách**: quản trị đặt ngân sách cho từng dự án ở bước 7; yêu cầu tạo ảnh/chuyển động tính phí vượt phần còn
   lại bị chặn trước khi gửi đi. Báo cáo chi phí theo tháng (CSV) ở trang **Số liệu thí điểm**.
6. **Chạy bằng user thường**: Docker image chạy user `bokin` (không root), mã nguồn trong container chỉ đọc; dịch vụ
   systemd chạy `User=bokin` với các hạn chế `NoNewPrivileges`, `ProtectSystem`, `PrivateTmp`.
7. **Bản sao lưu chứa toàn bộ dữ liệu dự án** (gồm tài khoản đã băm mật khẩu và `secret.key`; không chứa khóa API): giữ
   thư mục sao lưu chỉ người quản trị đọc được, mã hóa khi mang ra ngoài.
8. Các dịch vụ AI cục bộ (LLM, máy chủ ảnh, ComfyUI) không có xác thực: chỉ cho máy chủ app gọi tới, chặn với LAN.
9. Cập nhật hệ điều hành, Docker và app định kỳ (mục 6; `docker compose build --pull` lấy bản vá của image gốc).

### 10.1 Đăng YouTube (OAuth kênh)

Làm một lần, do người quản lý kênh YouTube:

1. Vào Google Cloud Console → tạo dự án → bật **YouTube Data API v3**.
2. Tạo **OAuth client ID** loại *Desktop app*; màn hình đồng ý OAuth để chế độ *Testing* và thêm tài khoản Google của
   kênh vào *Test users*.
3. Lấy refresh token với các quyền `https://www.googleapis.com/auth/youtube.upload` và
   `https://www.googleapis.com/auth/youtube.force-ssl` (phụ đề), ví dụ bằng OAuth 2.0 Playground (chọn "Use your own
   OAuth credentials") hoặc thư viện `google-auth-oauthlib`.
4. Đặt 3 biến môi trường cho app rồi khởi động lại: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`,
   `YOUTUBE_REFRESH_TOKEN` (Docker: ghi vào `.env`; systemd: `/etc/bokin-mv-studio.env`; NSSM: `AppEnvironmentExtra`).

Đăng ở bước 7 → bản **MV hoàn chỉnh** → **Đăng YouTube…**: sửa tiêu đề/mô tả (điền sẵn tên bài + lời), thẻ, chế độ
hiển thị (mặc định **Riêng tư** để duyệt lại trên YouTube), tạo thumbnail 1280×720 từ ảnh một cảnh, kèm phụ đề tiếng
Việt (.srt từ lời). Tác vụ đăng có khóa chống gửi trùng; đã có mã video thì thử lại cũng không tải lên lần nữa.
Lưu ý: app Google ở chế độ *Testing* thì refresh token hết hạn sau 7 ngày — muốn dùng lâu dài cần chuyển *In
production* (Google có thể yêu cầu xác minh); video tải qua API từ dự án Google chưa được kiểm định có thể bị YouTube
khóa ở chế độ riêng tư.

### 10.2 Worker tiến trình riêng, nhiều worker, máy GPU ở nơi khác

- Mặc định (`[workers] embedded = false`): web và worker là hai tiến trình (`scripts/start_web.*`, `scripts/start_worker.*`;
  systemd: `deploy/bokin-mv-studio.service` + `deploy/bokin-mv-worker.service`; Docker: dịch vụ `app` + `worker`).
- **Nhiều worker cùng một thư mục dữ liệu được phép**: mỗi việc được nhận bằng một lệnh cập nhật nguyên tử kèm **thẻ thuê**
  (`lease_token`, hết hạn sau `[jobs] lease_seconds`, mặc định 60 s, tự gia hạn khi đang chạy). Mọi lần ghi của worker
  kèm thẻ; mất thẻ thì dừng, không ghi trùng ảnh/clip.
- Worker chết giữa chừng: hết hạn thẻ thì worker khác nhận lại theo quy tắc cố định —
  - đã có **mã yêu cầu ở dịch vụ** → theo dõi tiếp / tải lại kết quả, **không gửi lại**;
  - đang gửi yêu cầu tính phí mà chưa lưu được mã → **"Chờ đối soát"**: không bao giờ tự tạo lượt mới. Người dựng mở
    Hàng đợi tác vụ → **Kiểm tra trạng thái** / **Gắn kết quả tìm được…** (dán mã generation/operation) / **Xác nhận tạo
    lượt mới** (chấp nhận có thể trả phí hai lần);
  - chưa gửi → đưa lại hàng đợi.
- Dừng worker: `Ctrl+C` / `SIGTERM` → dừng nhận việc, trả việc đang chạy theo quy tắc trên trong 20 s.
- Nâng cấp: **tắt hết web + worker bản cũ trước** rồi mới chạy bản mới (bản cũ không dùng thẻ thuê).
- Máy GPU (ComfyUI) ở nơi khác **nhận việc qua API**: worker trên máy chủ gửi yêu cầu tới API của máy GPU
  (`[image.comfyui] url`, `[video.comfyui] url`), lưu mã yêu cầu (`prompt_id`) ngay khi gửi, rồi theo dõi và tải kết quả
  về. Máy GPU không cần thấy thư mục dữ liệu. **SQLite luôn nằm trên đĩa cục bộ của máy chủ** — không đặt `data/` trên ổ
  mạng và không chạy worker ở máy khác trỏ vào cùng tệp CSDL.

### 10.3 Chạy thí điểm hát nhép (đoạn 20–30 s trước, rồi trọn bài)

`tools/pilot_singer.py` đi đúng luồng của người dựng qua API của app đang chạy (nhập bản thu → kiểm tra stem → phân tích
giọng → khóa ca sĩ → chia cảnh → ảnh → nháp → hát nhép cảnh hát + chuyển động cảnh dạo → phân tích từng câu → MP4 1080p24
+ bộ Premiere → lệch đầu/giữa/cuối → ffprobe) rồi ghi báo cáo `docs/nghiem_thu/thi_diem_hat_nhep_<bài>.json`.

```bash
export BOKIN_PILOT_PASSWORD=...      # mật khẩu tài khoản người dựng, chỉ đọc từ biến môi trường
export NGAN_SACH_USD=...             # số USD BOKIN duyệt cho đoạn thử (tài khoản quản trị mới đặt được)
# 1) đoạn 20–30 s cắt từ bản thu thật (có câu nhanh, chữ ngân, khoảng nghỉ), hát nhép AI thật
backend/.venv/bin/python tools/pilot_singer.py --base http://127.0.0.1:8000 --user ten_dang_nhap \
    --mix doan_30s.wav --lrc doan_30s.lrc --stem giong_30s.wav --title "Tên bài (đoạn thử)" \
    --singer-photos ca_si_1.jpg ca_si_2.jpg --image gemini --lip elevenlabs \
    --budget-usd "$NGAN_SACH_USD"     # --lip comfyui nếu dùng máy GPU
# 2) đạt thì chạy trọn bài, cùng dịch vụ / model đã ghim
```

- Dịch vụ trả phí chỉ chạy khi có khóa trong biến môi trường; đặt **ngân sách dự án** (tiền API và credit Flow riêng,
  bước 7) trước khi chạy — yêu cầu vượt ngân sách bị từ chối. Báo cáo ghi số lượt, số giây và chi phí ước tính.
- `--lip lipsync_test` là **khẩu hình kiểm tra đồng bộ, không phải AI**: chỉ để thử chuỗi thời gian khi chưa có dịch vụ
  hát nhép. Chỉ dùng được khi quản trị bật `[lipsync] test_provider = true`; không bật trên máy sản xuất.
- Thời gian người dựng trong báo cáo tính từ nhật ký thao tác; khi chạy bằng công cụ này đó là thời gian máy chạy, không
  phải thời gian người.
- App tắt tạo video (mặc định, mục 10.4): công cụ tải **gói làm chuyển động** vào `data/thi_diem/<bài>_lam_chuyen_dong.zip`
  thay cho bước hát nhép; có `--clips-dir thu_muc_clip --clip-tool kling` thì nhập các clip nhân viên đã làm (tên tệp = mã
  lượt) rồi mới phân tích khẩu hình, xuất MP4 + bộ Premiere. Không có thư mục clip: bản xuất dùng ảnh tĩnh.

### 10.4 Chuyển động do nhân viên tự làm (mặc định từ bản 1.3)

App lo kịch bản, cảnh, nhân vật và ảnh; **không tự tạo video**. Nhân viên làm chuyển động (ảnh → video, hát nhép) bằng
công cụ của mình và tự điều chỉnh.

- **Bật / tắt:** `config.toml` → `[video] app_generation = false` (mặc định) / `true`, rồi khởi động lại **web và worker**.
  Khi tắt: API tạo chuyển động, nối tiếp clip, hát nhép trên clip trả lỗi 400 với lời nhắn rõ; danh sách dịch vụ video chỉ
  còn bảng làm tay; tác vụ video đã vào hàng đợi trước khi tắt vẫn được worker chạy xong (không bỏ dở lượt đã trả phí).
  `GET /api/settings` có `video_generation` cho giao diện.
- **Giao việc:** bước 6 → **Tải gói làm chuyển động** (hoặc `GET /api/projects/{id}/flow-pack?mode=video&scenes=sc_…,sc_…`):
  `frames/` ảnh đã duyệt (tên = mã lượt), `audio/…_nhac.wav` stereo 48 kHz và `…_giong.wav` mono (cảnh hát nhép, chỉ khi
  stem giọng đã khớp bản phối), mỗi đoạn bắt đầu đúng giây đầu cảnh; `chuyen_dong.csv` (UTF-8 có BOM, mở thẳng bằng Excel);
  `prompts.txt`; `manifest.json` (mốc, khung, audio từng cảnh); `HUONG_DAN.txt`. Đoạn audio một cảnh:
  `GET /api/projects/{id}/scenes/{sid}/audio-slice?source=mix|vocal` (lưu đệm trong `cache/giao_chuyen_dong/` của dự án,
  dọn được như cache khác — mục 8).
- **Đưa clip về — cách A, nhập vào app:** **Nhập clip đã làm…** → chọn **công cụ đã dùng** (Google Flow, Kling, Runway,
  Hailuo, Hedra, công cụ AI khác, dựng tay) → kéo tệp. Tên tệp đúng mã lượt → gắn đúng cảnh + ảnh; tên đổi → app so khung
  hình để người dựng chọn. Clip ghi `provider` = công cụ, nguồn AI (trừ dựng tay), và với cảnh hát nhép ghi lượt hát nhép
  thủ công (đoạn audio tuyệt đối, khung bắt đầu/kết thúc) → xuất 1×, dịch khung, kiểm tra khẩu hình, số liệu thí điểm
  "giây hát nhép AI" như clip do app tạo. Bỏ tick *hát nhép* khi nhập nếu clip không hát (ca sĩ quay lưng…).
- **Cách B, dựng thẳng trong Premiere:** bước 7 → **Xuất bộ dựng Premiere**. Cảnh chưa có clip là ảnh tĩnh đúng độ dài;
  bộ dựng kèm `anh_goc/` (ảnh đã duyệt mọi cảnh, tên = mã lượt) và `chuyen_dong.csv` (timecode vào/ra, số khung, hát nhép,
  chỉ dẫn, cảnh đã có clip hay chưa). Người dựng thay ảnh tĩnh bằng clip tự làm (*Replace With Clip / Replace Footage*),
  đặt ở đúng đầu cảnh, cảnh hát nhép giữ tốc độ 100%.

### 10.5 Bản 1.4: giao clip theo lượt, tài khoản, chi phí lô, nghiệm thu trên bản sao

Hướng dẫn thao tác cho từng vai trò (cách làm 1.4): `docs/HUONG_DAN_NHAN_VIEN_1_4.md`. Báo cáo nghiệm thu: `docs/BAO_CAO_BAN_GIAO_1_4.md`.

**Dữ liệu mới:**
- Bảng `assignments` (lượt giao) và `tool_presets` (preset công cụ).
- Bảng `cost_entries` (chi phí theo lô).

App tự thêm các bảng này khi mở CSDL cũ; không cần lệnh chuyển đổi. Dự án 1.3 mở được ngay:
- Cảnh đã có clip hiện **"Đã có clip (trước 1.4)"**.
- Gói `.bokin.zip` mang theo lượt giao và chi phí lô.

**Tài khoản từ dòng lệnh trên máy chủ** (khi quên mật khẩu quản trị, khóa tài khoản nghỉ việc…). Chạy trong `backend/`,
cùng biến `BOKIN_CONFIG` / `BOKIN_DATA_DIR` với app:
```bash
.venv/bin/python -m bokin.admin_cli danh-sach
.venv/bin/python -m bokin.admin_cli dat-lai-mat-khau thi_diem      # hỏi mật khẩu mới, không hiện ra màn hình
.venv/bin/python -m bokin.admin_cli tao lan --vai-tro editor --ten "Lan"
.venv/bin/python -m bokin.admin_cli khoa lan                       # mo-khoa lan để mở lại
```
- Windows: `backend\.venv\Scripts\python -m bokin.admin_cli ...`
- Docker: `docker compose exec app python -m bokin.admin_cli ...`
- Mật khẩu không bao giờ đặt trên dòng lệnh. Khi chạy bằng script, dùng `--mat-khau-tu-bien TEN_BIEN`.

**Đơn giá credit công cụ ngoài:**
```toml
[pricing.credit_unit_price]
flow = 0      # giá MỘT credit, cùng đơn vị [pricing] currency
kling = 0
```
- `0` = chưa biết. Khi đó báo cáo giữ nguyên số credit và ghi "chưa quy đổi", không tự đoán ra tiền.
- Có thể nhập đơn giá riêng cho từng lô trong hộp thoại **Ghi chi phí lô**.

**Chống ghi trùng chi phí:** khóa lô là mã hóa đơn / mã lô do người dùng nhập (không phân biệt hoa thường). Nếu không có
mã, khóa là băm nội dung các tệp clip của lô. Vì vậy nhập lại cùng tệp rồi ghi lô lần nữa sẽ không bị cộng hai lần.

**Nghiệm thu trên BẢN SAO dữ liệu** (không chạy trên dữ liệu thật):
```bash
# 1. khôi phục bản sao lưu vào thư mục khác (không đụng dữ liệu đang dùng)
bash scripts/restore.sh backups/bokin_<ngày>.tar.gz --target /srv/bokin-nghiem-thu/data
# 2. dấu vân tay dự án TRƯỚC khi mở bằng bản mới
backend/.venv/bin/python tools/project_fingerprint.py snapshot --db /srv/bokin-nghiem-thu/data/bokin.db \
    --data /srv/bokin-nghiem-thu/data --project pj_xxx > fp_truoc.json
# 3. chạy app trên bản sao: config riêng (cổng khác, [auth] enabled = true, [workers] embedded = false),
#    BOKIN_CONFIG=... BOKIN_DATA_DIR=... chạy "python -m bokin.main" và "python -m bokin.worker"
# 4. đặt mật khẩu quản trị của bản sao bằng admin_cli, rồi:
BOKIN_NT_ADMIN_PW=... BOKIN_NT_PW=... backend/.venv/bin/python tools/nghiem_thu_14.py --base http://127.0.0.1:8041 \
    --project pj_xxx --admin <quản trị> --db .../bokin.db --data .../data --fp-truoc fp_truoc.json --only 1,2,3,4
# 5. TH5 (ngắt worker khi tác vụ trả phí đang chạy) dùng dịch vụ GIẢ LẬP: tools/mock_services.py --port 8199,
#    [image.elevenlabs] base_url trỏ vào đó; tắt worker nền rồi:
... tools/nghiem_thu_14.py ... --only 5 --mock http://127.0.0.1:8199 --worker-cmd "backend/.venv/bin/python -m bokin.worker"
# 6. giao diện (Playwright + Chromium):
... tools/nghiem_thu_14.py ... --chuan-bi-giao-dien chuan_bi.json
node tools/nghiem_thu_14_giao_dien.js http://127.0.0.1:8041 chuan_bi.json <thư mục ảnh> <quản trị>
```
Kịch bản tạo 3 tài khoản thử: `lan` (làm clip), `duyet1`, `duyet2` (người duyệt). Kết quả ghi JSON từng trường hợp; phần
giả lập được đánh dấu `gia_lap`.

### 10.6 Bản 1.5: app chỉ lên ý tưởng + tạo ảnh (`[app] clip_workflow`)

Từ 1.5, mặc định app dừng ở **ảnh đã duyệt**. Hướng dẫn nhân viên: `docs/HUONG_DAN_NHAN_VIEN.md`. Báo cáo:
`docs/BAO_CAO_BAN_GIAO_1_5.md`.

```toml
[app]
clip_workflow = false   # mặc định 1.5: chỉ ý tưởng + ảnh. true = cách làm 1.4 (hát nhép, giao / nhận / duyệt clip, xuất MV)
```
Đổi giá trị xong thì khởi động lại **cả web và worker**. Trang **Cài đặt dịch vụ** có thẻ **Phạm vi app** cho biết đang ở
chế độ nào.

**Khi `false` (mặc định):**
- Mỗi dự án có 4 khu: Bài hát → Kịch bản → Duyệt ảnh → **Bàn giao**. Đường dẫn cũ `…/giao-viec`, `…/xuat`, `…/chuyen-dong`
  mở khu Bàn giao.
- Khu Bàn giao có:
  - **gói bàn giao** `<mã>_<tên>_ban_giao.zip`: ảnh đã duyệt, nhạc cắt đúng mốc từng cảnh, `chuyen_dong.csv`, `prompts.txt`,
    `HUONG_DAN.txt`. Không còn giọng tách, cột hát nhép, mã lượt / người phụ trách / hạn;
  - **bộ Premiere** dựng bằng **ảnh đã duyệt** (kể cả dự án 1.4 đã có clip: clip cũ không đưa vào bộ dựng);
  - **bản xem thử** 720p bằng ảnh tĩnh (có thể kèm karaoke);
  - đo lường: giờ làm, giờ máy, lượt ảnh, tiền API.
- Máy chủ **từ chối (400)**, không tạo tác vụ nào, với:
  - giao / nhận / duyệt / trả sửa clip, phiếu việc, gói lượt giao, ghi chi phí lô;
  - tải / kiểm tra / căn stem giọng; nhập clip (kể cả nhập từ Flow chế độ video), tải clip, duyệt clip;
  - mọi thao tác hát nhép (kiểm tra, dịch khung, tách ở chỗ nghỉ, cắt theo clip, nối tiếp clip);
  - xuất **MV hoàn chỉnh** (`kind = final`).
- Chia đoạn không còn đánh dấu cảnh hát nhép. Gợi ý cảnh "Một ca sĩ" không còn buộc thấy rõ miệng / khẩu hình.
- Loại MV mới tên **"Một ca sĩ"**. Dự án cũ "Một ca sĩ hát nhép" vẫn là chế độ một ca sĩ; khi gửi cho model viết kịch bản,
  app gọi là "Một ca sĩ".

**Dự án cũ (1.4):** mở bình thường. Clip, lượt giao, đánh giá khẩu hình, chi phí lô vẫn nằm trong CSDL và trong gói
`.bokin.zip`, chỉ không hiện trên giao diện. Bật lại `clip_workflow = true` là thấy đủ như cũ.

**Kiểm tra giao diện sau khi nâng cấp** (Playwright + Chromium, chạy trên bản sao dữ liệu, tắt đăng nhập):
```bash
node tools/nghiem_thu_15_giao_dien.js http://127.0.0.1:8051 pj_xxx <thư mục ảnh> ket_qua.json
```
Bấm **Xuất bộ dựng Premiere** một lần (ghi thêm một bản xuất vào dự án), nên chỉ chạy trên bản sao.

---

## 11. Xử lý sự cố

| Hiện tượng | Nguyên nhân | Cách xử lý |
|---|---|---|
| Container `Restarting`, log có `sqlite3.OperationalError: unable to open database file` | `./data` không thuộc UID chạy trong container | `sudo chown -R 1000:1000 data` (hoặc đặt `BOKIN_UID`/`BOKIN_GID` = chủ của `data` trong `.env` rồi `docker compose up -d --build`) |
| `bind source path does not exist: .../data` (hoặc `.../config.toml`) | Chưa tạo | `mkdir -p data`, `cp config.example.toml config.toml` |
| `docker compose ps` báo `unhealthy` | App không trả lời `/api/health` | `docker compose logs --tail=100 app` |
| Trình duyệt cảnh báo chứng chỉ (HTTPS nội bộ) | Máy chưa cài gốc CA của Caddy, hoặc truy cập bằng tên/IP không có trong `BOKIN_SITE` | Mục 4.1 |
| `address already in use` / app không lên cổng 8000 | Cổng bị chiếm (bản app khác, dịch vụ khác) | `sudo ss -ltnp 'sport = :8000'` (Windows: `Get-NetTCPConnection -LocalPort 8000`); đổi `port` trong `config.toml` hoặc `BOKIN_PORT` |
| Dịch vụ Windows chạy nhưng xuất video/đọc nhạc lỗi "ffmpeg" | Dịch vụ không thấy FFmpeg trong PATH | Mục 3.2: thêm FFmpeg vào System PATH, khởi động lại máy |
| `scripts\install.bat` báo lỗi cú pháp (`Unexpected token`) trên Windows PowerShell 5.1 | `install.ps1` lưu UTF-8 không BOM nên PowerShell 5.1 đọc sai chữ tiếng Việt | Chạy bằng PowerShell 7: `pwsh -ExecutionPolicy Bypass -File scripts\install.ps1`, hoặc mở `install.ps1` bằng Notepad → Save As → Encoding "UTF-8 with BOM" |
| Nhật ký Windows có `UnicodeEncodeError` / `--- Logging error ---` | Ghi log tiếng Việt ra tệp bằng bảng mã ANSI | Đặt `PYTHONUTF8=1` cho dịch vụ (mục 3.3 / 3.4) |
| `database is locked` | Hai bản **web** (hoặc công cụ khác) dùng chung thư mục dữ liệu | Chỉ chạy một bản web cho mỗi thư mục dữ liệu (worker thì chạy nhiều được) |
| `restore` báo "có vẻ BOKIN MV Studio đang chạy" | App còn chạy trên thư mục đích | Tắt app (mục 5.5) rồi chạy lại; `--force` chỉ khi chắc chắn |
| `backup` báo "không đủ chỗ trống" | Ổ chứa bản sao lưu đầy | Giảm `--keep`, dọn cache, chuyển `--out` sang ổ khác |
| Bước 6 báo "App không tự tạo video…" / không có nút **Tạo chuyển động** | Mặc định từ bản 1.3: chuyển động do nhân viên tự làm | Làm theo gói (mục 10.4); muốn app tạo lại: `[video] app_generation = true`, khởi động lại web + worker |
| Tác vụ AI ở trạng thái "Chờ đối soát" sau khi tắt/khởi động lại | Worker bị tắt đúng lúc gửi tác vụ tính phí (chưa kịp lưu mã yêu cầu) | Hàng đợi tác vụ: **Kiểm tra trạng thái** → tìm thấy thì app theo dõi tiếp; hoặc **Gắn kết quả tìm được…**; chỉ **Xác nhận tạo lượt mới** khi chắc dịch vụ không nhận |

---

## 12. Tra cứu nhanh

| Việc | Linux (systemd) | Docker | Windows (NSSM) |
|---|---|---|---|
| Trạng thái | `systemctl status bokin-mv-studio` | `docker compose ps` | `nssm status BokinMVStudio` |
| Khởi động lại | `sudo systemctl restart bokin-mv-studio` | `docker compose restart app` | `nssm restart BokinMVStudio` |
| Nhật ký | `journalctl -u bokin-mv-studio -f` | `docker compose logs -f app` | `C:\ProgramData\BokinMVStudio\logs\app.log` |
| Sao lưu | `sudo -u bokin bash scripts/backup.sh` | `bash scripts/backup.sh` | `scripts\backup.ps1` |
| Kiểm tra bản sao lưu | `bash scripts/restore.sh <tệp> --verify-only` | như Linux | `scripts\restore.ps1 <tệp> -VerifyOnly` |
| Khôi phục | tắt → `bash scripts/restore.sh <tệp>` → bật | `docker compose stop app` → `bash scripts/restore.sh <tệp>` → `start app` | tắt → `scripts\restore.ps1 <tệp>` → bật |
| Dọn cache | `.venv/bin/python tools/cleanup_cache.py --apply` | `docker compose exec app python /app/tools/cleanup_cache.py --apply` | `backend\.venv\Scripts\python.exe tools\cleanup_cache.py --apply` |
| Kiểm tra sống | `curl http://127.0.0.1:8000/api/health` | như Linux | `Invoke-RestMethod http://127.0.0.1:8000/api/health` |

Tệp vận hành: `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `deploy/Caddyfile`, `deploy/bokin-mv-studio.service`,
`scripts/backup.{sh,ps1}`, `scripts/restore.{sh,ps1}`, `tools/cleanup_cache.py`, `.github/workflows/ci.yml`.

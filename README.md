# BOKIN MV Studio

Ứng dụng nội bộ của BOKIN Media để **lên ý tưởng và tạo ảnh** cho MV nhạc Việt (16:9 cho YouTube, có thêm dọc 9:16 / vuông 1:1).

> **Bản 1.5 — app chỉ lên ý tưởng + tạo ảnh (mặc định).**
> - Mỗi dự án có 4 khu vực: **Bài hát → Kịch bản → Duyệt ảnh → Bàn giao**.
> - Khu **Bàn giao** có:
>   - **gói bàn giao**: ảnh đã duyệt, prompt tiếng Anh + chỉ dẫn chuyển động tiếng Việt, nhạc cắt đúng mốc từng cảnh;
>   - **bộ Premiere** dựng bằng ảnh đã duyệt;
>   - **bản xem thử** ảnh tĩnh 720p.
> - Chuyển động và dựng MV làm **ngoài app**.
> - App **không** hát nhép, **không** giao / nhận / duyệt clip, **không** xuất MV hoàn chỉnh.
> - Dự án cũ vẫn mở được, dữ liệu clip giữ nguyên.
> - Quản trị bật lại cách làm 1.4 bằng `[app] clip_workflow = true` (`docs/VAN_HANH.md` mục 10.6).
> - Tài liệu:
>   - hướng dẫn nhân viên: [`docs/HUONG_DAN_NHAN_VIEN.md`](docs/HUONG_DAN_NHAN_VIEN.md);
>   - báo cáo: [`docs/BAO_CAO_BAN_GIAO_1_5.md`](docs/BAO_CAO_BAN_GIAO_1_5.md).
>
> Các mục bên dưới mô tả lịch sử các bản 1.2–1.4. Phần hát nhép / giao clip chỉ áp dụng khi bật `clip_workflow = true`.

Trước 1.5, mặc định là **MV một ca sĩ hát nhép** (ca sĩ chính hát đúng lời, đúng tốc độ bản thu gốc). Từ 1.5 loại này tên
là **Một ca sĩ** (cảnh biểu diễn, không hát nhép); vẫn chọn được MV kể chuyện / phong cảnh như trước.

**Luồng chính:** Ý tưởng + bài hát → Chọn cách kể → Chọn cảnh → Tạo và duyệt ảnh → **Xem bản dựng bằng ảnh tĩnh trên nền
nhạc** → Làm chuyển động từ đúng ảnh đã duyệt → Chọn clip → Xuất MV (MP4 1920×1080, 24 fps, H.264/AAC) + bộ dựng Premiere.

**Từ bản 1.3, app tập trung vào kịch bản, cảnh, nhân vật và ảnh.** Phần chuyển động (ảnh → video, kể cả hát nhép) **nhân viên
tự làm** bằng công cụ của mình (Google Flow, Kling, Runway, Hedra…) và tự điều chỉnh: bước 6 phát **gói làm chuyển động**
(ảnh khung đầu đã duyệt, đoạn nhạc / giọng đúng mốc từng cảnh, chỉ dẫn chủ thể / môi trường / máy quay, số giây, số khung,
cảnh nào hát nhép). Clip làm xong đưa về theo một trong hai cách: **nhập vào app theo mã lượt**, hoặc **dựng thẳng trong
Premiere** từ bộ dựng (cảnh chưa có clip là ảnh tĩnh, kèm ảnh gốc + chỉ dẫn). Bật lại tạo video trong app:
`[video] app_generation = true` (mục 2).

Điểm mấu chốt: người dựng xem toàn bài bằng ảnh tĩnh **trước** khi làm chuyển động, nên đổi cảnh ở bước còn rẻ.

**Bản 1.4** chia mỗi dự án thành 5 khu vực: **Bài hát → Kịch bản → Duyệt ảnh → Giao clip → Xuất MV**. Trang chủ mở đúng việc
đang chờ từng người.

- **Duyệt toàn bài:** nghe cả bài, bấm **⚑ Cần sửa** đúng mốc (sai trang phục, lặp góc, điểm cắt…). Người dựng sửa từ danh
  sách và quay về đúng mốc.
- **Giao clip theo lượt:**
  - Lượt giữ nguyên ảnh / mốc / khung / đoạn nhạc lúc giao; phiếu việc và prompt tiếng Anh tách riêng lời Việt.
  - Đi qua các trạng thái *Sẵn sàng giao → Đã giao → Đã nộp → Đã duyệt*.
  - Trả sửa ghi lý do + mốc và mở lượt mới.
  - Hai người duyệt cùng lúc thì báo xung đột, không ghi đè.
  - Clip hát ngắn hơn cảnh bị báo phần thiếu; nghe lặp ở 1×.
- **Kịch bản & ảnh:**
  - Bộ ảnh chuẩn ca sĩ (chính diện + 3/4), trang phục theo đoạn, bối cảnh nền; mặt ca sĩ chỉ gắn vào cảnh có ca sĩ.
  - Thử 3 cảnh trước khi tạo cả loạt.
  - Diễn biến cảm xúc được chốt trước khi gợi ý phương án cảnh.
- **Đo lường sản xuất:** giờ làm thật / giờ máy / chờ duyệt; số ảnh mỗi cảnh, tỷ lệ trả sửa; chi phí ba nhóm tách riêng (API,
  công cụ ngoài theo lô, chưa ghi) và chi phí / phút MV ghi rõ gồm gì.

Tài liệu bản 1.4:
- hướng dẫn cho người dựng, người làm clip, người duyệt (khi bật `clip_workflow = true`): [`docs/HUONG_DAN_NHAN_VIEN_1_4.md`](docs/HUONG_DAN_NHAN_VIEN_1_4.md);
- báo cáo nghiệm thu: [`docs/BAO_CAO_BAN_GIAO_1_4.md`](docs/BAO_CAO_BAN_GIAO_1_4.md).

- Báo cáo bàn giao và kết quả nghiệm thu: [`docs/BAO_CAO_BAN_GIAO.md`](docs/BAO_CAO_BAN_GIAO.md)
- Đánh giá Mondo / Music2Visual / Qwen-Image / Wan2.2 và lý do chọn: [`docs/DANH_GIA_LUA_CHON.md`](docs/DANH_GIA_LUA_CHON.md)
- Ảnh chụp 7 bước: [`docs/nghiem_thu/man_hinh/`](docs/nghiem_thu/man_hinh/)
- Vận hành (Docker, dịch vụ Windows/Linux, HTTPS, sao lưu/khôi phục, tài khoản, YouTube): [`docs/VAN_HANH.md`](docs/VAN_HANH.md)
- Dựng máy GPU chạy ComfyUI (Qwen-Image, Wan2.2, hát nhép S2V): [`deploy/gpu/README.md`](deploy/gpu/README.md)

![Màn hình dựng — bước Chuyển động, cảnh 05 giữ ảnh, đổi chuyển động "gió nhẹ"](docs/nghiem_thu/man_hinh/06_chuyen_dong_canh05.jpg)

---

## 1. Cài đặt và khởi động

Yêu cầu: **Python 3.11+**, **FFmpeg + ffprobe**. Giao diện đã build sẵn trong `frontend/dist` (không cần Node.js).

### Máy chủ Linux (khuyên dùng — nhân viên mở bằng trình duyệt trên Windows)
```bash
git clone https://github.com/vhung-spec/bokin-mv-music.git && cd bokin-mv-music
sudo apt install -y ffmpeg          # nếu chưa có
bash scripts/install.sh             # tạo backend/.venv, cài thư viện, tạo config.toml từ config.example.toml
bash scripts/start.sh               # chạy ở 0.0.0.0:8000 (đổi trong config.toml)
```
Trên máy Windows trong mạng LAN: mở **Chrome/Edge** → `http://<IP-máy-chủ>:8000`
(máy chủ cần mở cổng 8000, ví dụ `sudo ufw allow 8000/tcp`).

Hoặc bằng Docker: `cp config.example.toml config.toml && mkdir -p data && docker compose up -d --build` (chi tiết trong
`docs/VAN_HANH.md`, gồm HTTPS bằng Caddy, sao lưu hằng ngày).

**Lần đầu mở app** sẽ hiện màn hình **Tạo tài khoản quản trị**. Sau đó quản trị vào **Tài khoản** để tạo tài khoản
*Người dựng* / *Người duyệt* cho từng người.

### Chạy ngay trên một máy Windows
```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg          # mở lại PowerShell sau khi cài
scripts\install.bat                 # lần đầu
scripts\start.bat                   # mỗi lần dùng: tự mở http://localhost:8000
```

### Mở dự án mẫu
Trang chủ → **Mở gói dự án (.bokin.zip)…** → chọn `samples/du_an_mau_me_oi_con_ve.bokin.zip` (54 MB: nhạc, 19 phiên bản ảnh,
16 clip, lịch sử tác vụ và MP4 cuối; xem ở bước 7 **Xuất MV**).
Mỗi dự án có nút **Đóng gói** (góc trên) để mang sang máy khác với đủ ảnh, clip, phiên bản cũ và lịch sử.

---

## 2. Cấu hình ba dịch vụ

Sửa `config.toml` (mẫu đầy đủ, có chú thích: [`config.example.toml`](config.example.toml)). **Khóa API chỉ đặt trong
biến môi trường ở máy chủ**, giao diện không bao giờ nhận khóa. Trang **Cài đặt dịch vụ** trong app hiện trạng thái từng dịch vụ.

**Mặc định (config mẫu): ảnh và video làm bằng Google Flow TỰ ĐỘNG (Chrome chạy nền), dùng credit gói Google AI
Pro/Ultra; kịch bản bằng ChatGPT.**

| Dịch vụ | Mặc định | Lựa chọn khác | Khóa cần đặt |
|---|---|---|---|
| Viết ý tưởng / kịch bản | `openai` — **ChatGPT** (OpenAI API, JSON đúng cấu trúc) | `anthropic` — **Claude** (`claude-opus-5-5`); `openai_compat` LLM cục bộ; `template` | `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` |
| Tạo ảnh | `flow_auto` — **Google Flow tự động, credit gói** (Chrome chạy nền; `flow` = làm thủ công qua Bảng Google Flow) | `gemini` Nano Banana Pro qua API (trả phí); `openai` GPT Image; `elevenlabs`; `comfyui`; `local_sd`; `sketch` | không cần (Flow) / `GEMINI_API_KEY` |
| Video từ ảnh | **Tắt mặc định** (`[video] app_generation = false`): nhân viên tự làm theo gói, nhập clip về. Khi bật: `flow_auto` — **Google Flow tự động, credit gói** (Frames to Video, ảnh đã duyệt làm khung đầu; `flow` = thủ công) | `google` Veo qua Gemini API (trả phí, tự động); `elevenlabs`; `comfyui`; `local_motion` | không cần (Flow) / `GEMINI_API_KEY` |

**Google Flow tự động — Chrome chạy nền.** Flow là ứng dụng web, **không có API**; credit gói chỉ dùng được khi tạo
trong Flow. Trình chạy nền ([`tools/flow_agent`](tools/flow_agent/README.md)) mở Flow bằng một Chrome **không hiện giao
diện** đã đăng nhập tài khoản Google có gói, nhận việc từ app, tạo, rồi gửi ảnh/clip về đúng cảnh. Cài một lần trên máy
có Chrome: `scripts\flow_agent_cai_dat.bat` → `flow_agent_dang_nhap.bat` → `flow_agent_chay.bat`; máy chủ đặt
`BOKIN_FLOW_AGENT_TOKEN`. Trạng thái xem ở **Cài đặt dịch vụ**. Lưu ý: tự động hóa trang Flow không được Google hỗ trợ
chính thức (điều khoản không cho phép truy cập tự động) — nên dùng tài khoản Google riêng; trình chạy không vượt kiểm tra
chống bot, Google yêu cầu xác minh thì dừng và báo về app.

**Làm thủ công (dịch vụ `flow`)** — khi không chạy trình chạy nền, app vẫn lo phần còn lại:
1. Bước 4 (ảnh) / bước 6 (video) → **Google Flow…** (hoặc chọn dịch vụ "Google Flow" rồi bấm Tạo): mở **Bảng Google Flow**
   liệt kê từng cảnh với mã `C01, C02…`, prompt (nút **Chép prompt**), ảnh tham chiếu nhân vật để làm *Ingredients* (ảnh)
   hoặc **ảnh đã duyệt làm khung đầu** (video), lời hát của cảnh, cảnh nào dài hơn 8 giây cần *Extend*.
2. Bấm **Mở Google Flow ↗**, tạo trong Flow, tải về, **đặt tên tệp bắt đầu bằng mã cảnh** (`C05.png`, `C05.mp4`, `C05_b.mp4`).
3. **Kéo thả** các tệp vào bảng → app tự gắn đúng cảnh (sửa được trước khi nhập). Ảnh thành phiên bản mới (tùy chọn tự
   duyệt nếu cảnh chưa có ảnh duyệt); clip gắn với **đúng ảnh đã duyệt**. Tệp được ghi nguồn "Google Flow" (AI) trong số
   liệu và lịch sử phiên bản.
4. Làm trên máy khác: **Tải gói .zip** — ảnh: ảnh tham chiếu, `prompts.txt`, `prompts.csv`, hướng dẫn; chuyển động: xem
   "Làm chuyển động" ở mục 3 (`chuyen_dong.csv`, ảnh khung đầu, đoạn audio từng cảnh).

Muốn tự động hoàn toàn (không thao tác trong Flow) thì dùng dịch vụ API `gemini` (ảnh) và `google` (Veo — cùng model với
Flow): tính phí theo ảnh/giây vào dự án Google Cloud, **không** trừ credit gói.

- `model = "auto"` (dịch vụ API): app đọc danh mục model của tài khoản (miễn phí) và chọn model mới nhất phù hợp; trang
  **Cài đặt dịch vụ** → **Xem model khả dụng** cho biết đang dùng model nào.
- Lỗi do tham số model không hỗ trợ (400, không tính phí) được tự bỏ rồi gửi lại; ảnh/video trả phí đang gửi mà app tắt
  thì chuyển "Chờ đối soát", **không tự gửi lại** (không trả tiền 2 lần).

Ví dụ khởi động có khóa:
```bash
export OPENAI_API_KEY=...         # Windows: set OPENAI_API_KEY=...
export ANTHROPIC_API_KEY=...      # nếu dùng Claude
export GEMINI_API_KEY=...         # chỉ khi dùng ảnh/video qua API thay cho Flow
bash scripts/start.sh
```
Đơn giá ước tính (bảng `[pricing]`) hiện trong hộp thoại xác nhận trước khi gửi: số cảnh, số giây cần tạo, chi phí.

### AI chạy trên CPU (máy chủ không GPU)
```bash
python3 -m venv ~/bokin-ai && ~/bokin-ai/bin/pip install -r tools/requirements-local-ai.txt
# LLM viết kịch bản (Qwen3-4B-Instruct, Apache-2.0, ~2,5 GB)
~/bokin-ai/bin/hf download unsloth/Qwen3-4B-Instruct-2507-GGUF Qwen3-4B-Instruct-2507-Q4_K_M.gguf --local-dir models/qwen3-4b
~/bokin-ai/bin/python -m llama_cpp.server --model models/qwen3-4b/Qwen3-4B-Instruct-2507-Q4_K_M.gguf \
    --model_alias qwen3-4b --n_ctx 16384 --port 8081
# Máy chủ ảnh (Dreamshaper-8-LCM + IP-Adapter Plus) — xem đầu file tools/local_image_server.py để tải model
~/bokin-ai/bin/python tools/local_image_server.py --models models --port 8082
```
Rồi trong `config.toml`: `[script] provider = "openai_compat"`, `[image] provider = "local_sd"`.

### ComfyUI (khi có GPU)
Workflow ở định dạng API, có placeholder `{{PROMPT}} {{NEGATIVE}} {{SEED}} {{WIDTH}} {{HEIGHT}} {{IMAGE}} {{IMAGE_1..3}} {{FRAMES}} {{FPS}}`.
Nếu bản ComfyUI của bạn dùng tên model/nút khác: mở workflow chạy được trong ComfyUI → *Export (API)* → thay giá trị bằng
placeholder → trỏ `workflow = ...` tới file đó. App gửi `prompt_id` tất định theo mã tác vụ, nên khi mất kết nối vẫn tìm lại được yêu cầu cũ.

---

## 3. Dùng app (7 bước)

1. **Bài hát** — tên, ý tưởng, thể loại, vùng miền, thời kỳ, phong cách. Tải WAV/MP3 (đọc thời lượng thật, waveform, phách).
   Dán lời hoặc nhập TXT/LRC (giữ nguyên dấu; dòng `[Điệp khúc]` là nhãn đoạn). Lời chưa có mốc → mốc gợi ý **nháp** (chữ
   nghiêng, nét đứt): bấm **Chạm nhịp** rồi nhấn `Enter` đúng lúc mỗi câu bắt đầu, hoặc kéo câu trên timeline.
   Chưa có nhạc vẫn làm tiếp được (phác thảo cảnh trước, **Gắn thời gian theo nhạc** sau).
2. **Cách kể** — **Gợi ý 3 cách kể** (nhân vật chính, điểm nhìn, mở đầu, diễn biến, kết thúc, hình ảnh chủ đạo), chọn / sửa /
   tự viết. **Lập hồ sơ hình ảnh**: nhân vật (tuổi, gương mặt, trang phục), địa điểm, đạo cụ, thời kỳ, bảng màu, quy tắc nhất quán;
   tải **ảnh tham chiếu** cho từng nhân vật/bối cảnh.
3. **Chọn cảnh** — **Chia cảnh theo nhạc** (theo lời, đổi đoạn, nhạc dạo; bắt vào phách) → **Gợi ý cảnh** (2–3 phương án/cảnh:
   câu hát, nhân vật, địa điểm, hành động nhìn thấy được, cỡ cảnh, nối cảnh trước/sau). Nghe riêng đoạn, chọn, sửa tiếng Việt,
   gợi ý lại kèm yêu cầu, tự viết, kéo thả đổi thứ tự, tách, gộp; kéo điểm cắt trên timeline.
4. **Tạo & duyệt ảnh** — mặc định 1 ảnh/cảnh, tạo thêm phương án, so sánh cạnh nhau, tải ảnh có sẵn; **Duyệt ảnh** = chọn và
   khóa. Dải cảnh bên dưới để phát hiện đổi mặt/áo/lệch màu. Mọi phiên bản cũ được giữ.
5. **Xem thử** — phát toàn bài với nhạc gốc và ảnh đã chốt; bấm thẻ cảnh để nhảy tới đoạn nhạc; xuất MP4 nháp 720p.
6. **Làm chuyển động** (mặc định nhân viên tự làm) — ghi chỉ dẫn cho chủ thể, môi trường, máy quay; bật **Cảnh hát nhép**
   cho cảnh hát. **Tải gói làm chuyển động** (mọi cảnh đã duyệt ảnh hoặc các cảnh đang chọn): `frames/<mã lượt>.png` (ảnh đã
   duyệt làm khung đầu), `audio/<mã lượt>_nhac.wav` (stereo 48 kHz) và `_giong.wav` (giọng tách, cảnh hát nhép khi stem đã
   khớp) — mỗi đoạn bắt đầu đúng giây đầu cảnh —, `chuyen_dong.csv` (mở bằng Excel: mốc, số giây, số khung, hát nhép, chỉ dẫn
   tiếng Việt, prompt tiếng Anh, lời), `prompts.txt`, `HUONG_DAN.txt`. Từng cảnh cũng tải riêng được ảnh / nhạc / giọng.
   Làm xong: **Nhập clip đã làm…** → chọn **công cụ đã dùng** → kéo các tệp (tên = mã lượt `MV023_C14_imgV03_take02.mp4`) →
   app gắn đúng cảnh + đúng ảnh; clip cảnh hát nhép được ghi **lượt hát nhép** (công cụ, ảnh, đoạn audio tuyệt đối, khung) nên
   khi xuất phát đúng 1× từ đầu cảnh, dịch ±1 khung và kiểm tra khẩu hình được như clip AI. Nhiều phiên bản → **Chọn bản này**.
   Clip dài hơn cảnh: chọn đoạn trích; ngắn hơn: giữ khung cuối / làm chậm / chỉnh điểm cắt / làm lại bản dài hơn. Có thể
   **giữ ảnh tĩnh có chủ đích**. Cảnh chưa có clip được xuất bằng ảnh tĩnh.
   (Khi bật `app_generation`: thêm **Tạo chuyển động…** bằng dịch vụ AI — hộp thoại xác nhận số cảnh, số giây, chi phí.)
7. **Xuất MV** — MP4 1920×1080, 24 fps, H.264/AAC, nhạc gốc liên tục, bỏ tiếng do model sinh, vùng cắt 16:9 theo người dựng;
   kiểm tra ffprobe tự động; **bộ dựng Premiere** (nhạc gốc, clip / ảnh tĩnh đánh số, `timeline.csv` điểm vào/ra nguồn và
   timeline, `timeline_premiere.xml`, `anh_goc/` ảnh đã duyệt mọi cảnh theo mã lượt, `chuyen_dong.csv` chỉ dẫn + timecode +
   cảnh hát nhép). Dựng thẳng trong Premiere: thay ảnh tĩnh bằng clip tự làm (*Replace With Clip*), đặt ở đúng đầu cảnh.

**Tình huống "Giữ nguyên ảnh cảnh 05, chỉ đổi chuyển động thành gió nhẹ":** Bước 6 → bấm thẻ cảnh 05 → tab *Chuyển động* →
ô *Môi trường* gõ "gió nhẹ" (ảnh không đổi) → **⤓ gói cảnh này** cho người làm → người làm tạo clip từ đúng ảnh khung đầu,
đặt tên theo mã lượt → **Nhập clip đã làm…** → **Chọn bản này** → **▶ Xem lại đoạn này** → Bước 7 **Xuất MV 1080p** (chỉ dựng
lại đoạn cảnh 05, các cảnh khác dùng lại).

Tự động lưu mọi thay đổi. Hàng đợi tác vụ lưu trạng thái + mã phía dịch vụ: tải lại trang vẫn theo dõi tiếp; bấm hai lần không
tạo hai lượt; tác vụ tính phí bị gián đoạn lúc gửi chuyển sang **"Chờ đối soát"** (không tự tạo lượt mới): **Kiểm tra trạng thái**,
**Gắn kết quả tìm được…** hoặc **Xác nhận tạo lượt mới**.

### Chế độ "Một ca sĩ hát nhép" (mặc định từ bản 1.2)

Luồng: nhập bản thu → (tùy chọn) stem giọng chính → khóa ảnh ca sĩ → đánh dấu câu hát / nhạc dạo → rà toàn bài bằng ảnh →
tạo cảnh biểu diễn + hát nhép → nghe/xem/sửa từng câu ở 1× → xuất MP4 + bộ Premiere.

- **Bản phối là đồng hồ chuẩn.** Stem giọng chỉ được dùng cho hát nhép khi **Kiểm tra stem** thấy khớp mốc đầu và độ dài
  với bản phối (lệch ≤ ½ khung, chênh độ dài ≤ 0,1 s); lệch thì **Khớp lại stem** (dịch/cắt/đệm, giữ tệp gốc). Không có
  stem hoặc chưa khớp → dùng bản phối, người dựng nghe và duyệt.
- **TXT/LRC chỉ để hiển thị và gợi ý.** **Phân tích giọng thật** tìm vùng có giọng, khoảng nghỉ, chữ ngân, câu nhanh;
  **Mốc câu theo giọng** dời câu theo giọng thật (ca sĩ vào chậm, hát khác lời vẫn đúng; mốc LRC gốc được giữ để xem lại).
  Cảnh có giọng → *hát* (thấy rõ miệng ca sĩ, bật hát nhép); cảnh không giọng → *nhạc dạo* (biểu diễn không hát / minh họa).
- **Ca sĩ khóa cấp dự án** (Bước 1 → *Ca sĩ chính*): ảnh tham chiếu `ca_si` luôn gửi kèm mọi cảnh; đổi góc máy, cỡ cảnh,
  bối cảnh được, không đổi người. Bước 4: chọn nhân vật trong cảnh, **trang phục theo đoạn**, **ảnh gốc địa điểm**; xem cảnh
  trước/đang chọn/sau cạnh nhau; điểm giống mặt chỉ là gợi ý.
- **Dựng theo câu hát:** waveform + câu + điểm cắt trên một timeline; kéo điểm cắt, **lặp quanh điểm cắt**, **khóa điểm cắt**
  (chia cảnh lại vẫn giữ mốc khóa); **Tách ở điểm nghỉ** khi cảnh dài hơn khả năng model hát nhép (không cắt giữa chữ).
- **Hát nhép theo đúng đoạn audio của cảnh** (mốc tuyệt đối, 1×, không làm chậm): ảnh đã duyệt hoặc clip nền (Veo/Flow) +
  đúng đoạn audio → clip hát nhép. Mỗi lượt ghi công cụ, model, ảnh/clip đầu vào, khung đầu/cuối, đoạn audio nguồn.
  Bảng **Duyệt hát nhép**: lặp từng câu ở 1×, **dịch ±1 khung** khi lệch đều, **phân tích khẩu hình tự động** (gợi ý số khung),
  checklist 4 tiêu chí, **tạo lại riêng câu đó**; **lệch đầu/giữa/cuối bài** đo trên bản xuất. Chỉ chuyển động đầu/máy quay = chưa đạt.
- **Model ghim theo dự án:** chế độ `auto` hiện model sẽ dùng và lưu trước lượt tạo tính phí đầu tiên; model đó ngừng phục vụ
  thì app dừng và hỏi người dựng (không tự đổi).
- **Hai cách tạo video:** API (cảnh đã duyệt; hiện số lượt, giây yêu cầu, chi phí ước tính trước khi gửi; lưu giây/chi phí thực
  tế, ghi rõ *xác minh* hay *ước tính*) và **Google Flow thủ công** với mã lượt `MV023_C014_imgV03_take02` (nhập về tự khớp; tên
  đổi/mơ hồ → hiện ảnh so sánh để chọn). Ngân sách **tiền API** và **credit Flow** tách riêng; sản lượng/ngân sách tháng cấu hình
  trong `[budget]`. Trình chạy Chrome nền (Playwright) **tắt mặc định**.
- **Bản ghi và cập nhật:** clip luôn gắn đúng phiên bản ảnh đầu vào; ảnh mới được duyệt khi clip cũ đang tạo → clip về lịch sử
  ảnh cũ, cảnh hiện **cần cập nhật**; xuất lại chỉ dựng đoạn bị ảnh hưởng. Hai người cùng duyệt một cảnh: người duyệt sau được
  báo phiên bản đã đổi (409), không ghi đè.

### Tính năng bổ sung (giai đoạn 1–3)

| Ở đâu | Tính năng |
|---|---|
| Bước 1 | **Karaoke từng chữ**: chế độ chạm nhịp từng chữ; **Căn lời tự động** bằng ElevenLabs Forced Alignment; tải **giọng hát tách** (stem) để căn/hát nhép chính xác hơn; chỉnh nhịp **×2 / ÷2** và **phách mạnh tại đầu phát**. |
| Bước 2 | **Thư viện** nhân vật/bối cảnh/đạo cụ dùng lại giữa các dự án (kèm ảnh tham chiếu) + **phong cách mẫu** (bolero hoài cổ, quê hương miền Tây…). |
| Bước 3–6 | **Kiểm tra chất lượng**: đếm khuôn mặt, độ giống ảnh tham chiếu nhân vật, khung đen, đứng hình → cảnh báo trên thẻ cảnh. **Hát nhép** (ảnh + đúng đoạn nhạc của cảnh). **Nối tiếp từ khung cuối** khi clip ngắn hơn cảnh. Chuyển cảnh **mờ từ đen / về đen**. Vùng cắt riêng cho từng tỷ lệ khung. |
| Bước 7 | Xuất **16:9 / 9:16 dọc / 1:1**; **in chữ karaoke** (chữ đã hát đổi màu); luôn kèm `.srt`. **Ngân sách dự án** (quản trị đặt; yêu cầu tính phí vượt ngân sách bị chặn). **Đăng YouTube** (tiêu đề/mô tả điền sẵn, thumbnail 1280×720 từ ảnh cảnh, phụ đề tiếng Việt, mặc định riêng tư). |
| Mọi bước | Nút **Góp ý**: góp ý gắn **mốc thời gian** (hiện dấu ✎ trên timeline), đánh dấu đã xử lý; thẻ **Nhật ký** ghi ai làm gì, lúc nào. |
| Trang chủ → **Ảnh bìa YouTube** | Ghép chữ lên ảnh nền theo phong cách kênh (font OFL tự lưu, 3 tông ánh kim, logo): mẫu MV / MV + Sáng tác / Album, tự tìm mặt ca sĩ để đặt chữ bên kia, gợi ý tông màu, kiểm tra tự động (đè mặt, vùng giờ video, sai dấu theo danh mục), xuất JPG 1920×1080 ≤ 2 MB có phiên bản, xuất 3 tông màu để thử A/B, đặt ảnh bìa cho video đã đăng. Cũng mở được từ khu **Bàn giao** (lấy ảnh cảnh đã duyệt). Xem [`docs/KE_HOACH_ANH_BIA.md`](docs/KE_HOACH_ANH_BIA.md). |
| Trang chủ | **Tài khoản** (quản trị): Quản trị / Người dựng / Người duyệt. **Số liệu thí điểm**: giờ từ ý tưởng đến MV, tỷ lệ duyệt ảnh đầu, lượt tạo lại, giây video/phút MV, chi phí/phút MV; **báo cáo chi phí theo tháng** (CSV). |
| Cài đặt dịch vụ | **Kiểm tra workflow ComfyUI** với máy chủ GPU thật (nút có tồn tại, đủ file model, thông số hợp lệ). |

---

## 4. Kiểm thử

```bash
cd backend && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q   # ~6 phút
python tools/acceptance_run.py --script openai_compat --image local_sd --video local_motion --options 2   # app đang chạy
python tools/sync_test.py         # bài 4 phút: ffprobe, đúng khung ở đầu/giữa/cuối, tương quan chéo nhạc
python tools/mock_services.py     # máy chủ giả lập ComfyUI + ElevenLabs + YouTube để thử tích hợp không tốn phí
python tools/check_comfyui.py --url http://<máy-GPU>:8188   # đối chiếu workflow với ComfyUI thật
python tools/cleanup_cache.py [--apply]   # dọn cache dựng cũ (mặc định chỉ liệt kê)
python tools/make_sample_song.py --variant short|long   # tạo lại nhạc mẫu (tổng hợp bằng code)
python tools/project_fingerprint.py snapshot|diff ...    # dấu vân tay dự án: so trước / sau nâng cấp, đóng gói
python tools/nghiem_thu_14.py ...                        # nghiệm thu 1.4 trên BẢN SAO dữ liệu (docs/VAN_HANH.md mục 10.5)
node tools/nghiem_thu_14_giao_dien.js ...                # nghiệm thu giao diện 1.4 (Playwright)
node tools/nghiem_thu_15_giao_dien.js ...                # kiểm tra giao diện 1.5: 4 khu, Bàn giao, không còn hát nhép
node tools/nghiem_thu_anh_bia.js <url> <ảnh nền.jpg> <thư mục ảnh> [kết quả.json] [mã dự án]   # nghiệm thu Ảnh bìa YouTube
cd backend && .venv/bin/python -m bokin.admin_cli danh-sach|tao|dat-lai-mat-khau|khoa|mo-khoa   # tài khoản từ máy chủ
```

## 5. Cấu trúc mã

```
backend/bokin/   main.py (API) · service.py (nghiệp vụ) · jobs.py (hàng đợi bền) · render.py (FFmpeg, kiểm tra, Premiere)
                 audio.py (ffprobe, waveform, nhịp) · lyrics.py · segmentation.py · prompts.py · bundle.py · db.py (SQLite)
                 karaoke.py (ASS/SRT, căn lời) · qa.py · library.py · metrics.py (KPI, chi phí) · auth.py (tài khoản,
                 phân quyền, nhật ký) · youtube.py · worker.py (hàng đợi ở tiến trình riêng, tùy chọn)
                 thumbnails.py + thumbnail_routes.py (Ảnh bìa YouTube: lưu thiết kế / phiên bản, tìm mặt OpenCV, danh mục)
                 1.4: review.py (duyệt toàn bài) · assignments.py (lượt giao, trả sửa, phiếu việc, dịch chỉ dẫn)
                 look.py (bộ ảnh chuẩn, thử 3 cảnh, diễn biến cảm xúc) · ops.py (đo lường, chi phí lô) · admin_cli.py
                 providers/ script_template · script_llm (OpenAI-compatible, Claude) · image_basic (phác thảo, CPU)
                            remote (ComfyUI, ElevenLabs Flows, hát nhép) · video_local · comfy_check
frontend/src/    pages/ steps/ editor/ components/ (Player, Timeline, SceneStrip, MotionDialog, JobsPanel, CropEditor)
                 thumbnail/ (Ảnh bìa YouTube: engine/ vẽ chữ bằng Fabric.js, tải riêng khi mở #/anh-bia)
workflows/comfyui/  Qwen-Image, Qwen-Image-Edit-2509 (ảnh tham chiếu), Wan2.2 TI2V-5B (ảnh→video), Wan2.2 S2V (hát nhép)
deploy/          Caddyfile (HTTPS), dịch vụ systemd, gpu/ (cài ComfyUI + model)
scripts/         cài đặt/khởi động Linux + Windows, backup/restore (.sh + .ps1)
tools/           nhạc mẫu, máy chủ ảnh CPU, giả lập dịch vụ, nghiệm thu, kiểm tra đồng bộ
samples/         nhạc mẫu (tổng hợp bằng code + lời tự viết), LRC/TXT, gói dự án mẫu
data/            (không commit) SQLite + media của các dự án
```

Chưa làm (để sau khi có nhu cầu nhiều máy chủ): PostgreSQL thay SQLite, lưu media trên MinIO/S3. Nhiều worker trên cùng
thư mục dữ liệu đã chạy được (nhận việc nguyên tử có thẻ thuê, xem `docs/VAN_HANH.md` mục 10.2).

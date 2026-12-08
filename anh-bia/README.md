# Ảnh bìa YouTube — app riêng

App web để nhân viên làm ảnh bìa (thumbnail) YouTube theo phong cách kênh **"Nhạc Trịnh Tân Thời"**: tải ảnh nền, gõ tên bài,
app tự xếp chữ viết tay / IN HOA ánh kim, logo, kiểm tra lỗi, xuất JPG 1920×1080 ≤ 2 MB. **✨ Claude đề xuất**: Claude xem
ảnh nền + tên bài, đưa 3 phương án bố cục chữ và vẽ thử ngay trên ảnh; bấm là dùng. **Tách nền ca sĩ** (chạy ngay trên
máy chủ): chữ nằm sau ca sĩ, làm tối riêng nền giữ ca sĩ sáng, viền sáng quanh ca sĩ, ghép ca sĩ lên nền khác, cảnh báo chữ
đè người chính xác từng điểm ảnh.

App này **tách riêng khỏi BOKIN MV Studio** (cùng repo cho tiện, nhưng không dùng chung mã, dữ liệu, tài khoản hay cổng).
Có thể chuyển thư mục `anh-bia/` sang repo khác; khi đó chép theo hai workflow `.github/workflows/anh-bia-windows.yml` và
phần `anh-bia-*` của `ci.yml` (đang ghi đường dẫn `anh-bia/`).

- Hướng dẫn nhân viên: [`docs/HUONG_DAN.md`](docs/HUONG_DAN.md)
- Kế hoạch, phân tích kênh mẫu, lựa chọn font / thư viện: [`docs/KE_HOACH.md`](docs/KE_HOACH.md)

Trình sửa (1.1): ảnh lớn bên trái, 3 mục **Nội dung / Chữ & bố cục / Ảnh & ca sĩ** bên phải; **Hoàn tác / Làm lại**
(Ctrl+Z / Ctrl+Y); xuất đúng thiết kế lúc bấm, không trùng phiên bản khi bấm đúp / mạng chập chờn; cảnh báo nói rõ chỗ + nút
sửa; **Mẫu của kênh**; tìm không dấu; hai người cùng sửa thì lưu được phần mình thành bản riêng; xem trước kênh / video trước
khi đặt ảnh bìa YouTube. Chi tiết và số đo: [`docs/BAO_CAO_HE_THONG.md`](docs/BAO_CAO_HE_THONG.md) mục 13.

![Trình sửa ở 1366×768](docs/anh/trinh_sua_1366.jpg)

## Chạy

### Ứng dụng Windows (AnhBia.exe) — một máy, không cần cài Python

Mỗi lần đẩy mã lên, GitHub Actions tự đóng gói ([`.github/workflows/anh-bia-windows.yml`](../.github/workflows/anh-bia-windows.yml))
và **chạy thử ngay trên máy Windows** trước khi cho tải:

1. Vào tab **Actions** của repo → lần chạy mới nhất có dấu ✓ của **"Ảnh bìa — bản Windows (.exe)"** → mục **Artifacts** ở cuối
   trang (cần đăng nhập GitHub; giữ 30 ngày).
2. Tải **`AnhBia-Setup-1.0.N`** (bộ cài) hoặc **`AnhBia-1.0.N-portable`** (giải nén là chạy). GitHub gói mỗi mục trong một
   tệp .zip: giải nén ra trước.
3. Bộ cài **không cần quyền quản trị**, cài vào `%LOCALAPPDATA%\Programs\AnhBia`, tạo lối tắt ở menu Start (và ngoài Desktop
   nếu chọn). Windows có thể hiện *"Windows protected your PC"* vì tệp chưa ký số: bấm **More info → Run anyway**.
4. Mở **Ảnh bìa YouTube**: hiện ngay cửa sổ nhỏ *"đang khởi động…"* (lần đầu có thể mất tới nửa phút), rồi app mở trong
   cửa sổ riêng (Microsoft Edge chế độ app, có sẵn trên Windows 10/11); cửa sổ nhỏ thu xuống thanh tác vụ (Mở app / Mở thư
   mục dữ liệu / Thoát). Đóng cửa sổ app thì app vẫn chạy ngầm: bấm lại lối tắt (hoặc **Mở app**) là mở lại ngay; không
   còn cửa sổ app nào 15 phút thì tự tắt; bấm **Thoát** để tắt ngay. Chỉ chạy một bản một lúc.

- Không cần đăng nhập (chỉ máy này mở được app). **Lần tách nền đầu tiên tự tải model ~171 MB** (cần Internet, một lần).
- **Khóa Claude**: mở thẻ **✨ Claude đề xuất** → dán khóa `sk-ant-...` → **Lưu khóa** (lưu trong thư mục dữ liệu của máy,
  không gửi đi đâu ngoài Anthropic). Đổi / xóa khóa ngay ở thẻ đó.
- Dữ liệu, cấu hình `config.toml`, model, nhật ký `anhbia.log`: `%LOCALAPPDATA%\AnhBia` (gỡ app không xóa thư mục này;
  sao lưu = chép thư mục). Cập nhật bản mới: **Thoát** app rồi chạy bộ cài mới đè lên (bộ cài nhắc nếu app đang mở), dữ
  liệu giữ nguyên. Máy không ra Internet: chép tệp model `isnet-general-use.onnx` (tải ở máy khác, xem *Tách nền* dưới)
  vào `%LOCALAPPDATA%\AnhBia\data\models\`.
- `config.toml` sửa sai cú pháp: app báo dòng lỗi khi mở; xóa tệp để app tạo lại cấu hình mặc định.
- Cho cả phòng dùng chung từ máy này qua mạng LAN: sửa `config.toml` ở thư mục dữ liệu: `host = "0.0.0.0"` **và**
  `[auth] enabled = true` (app không chịu chạy nếu mở ra mạng mà tắt đăng nhập), thoát app mở lại, máy khác mở
  `http://<ip-máy-này>:8010` (lần đầu tạo tài khoản quản trị). Windows sẽ hỏi mở tường lửa: cần **quyền quản trị** để cho
  phép, và mạng phải đặt là *Private* (mạng *Public* bị chặn). Dùng lâu dài cho nhiều người thì nên chạy bằng Docker trên
  máy chủ (dưới).
- Tự đóng gói trên máy Windows: Python 3.12, trong `anh-bia/` chạy `pip install -r backend/requirements.txt pyinstaller`,
  `python desktop/make_icon.py`, `pyinstaller --noconfirm desktop/anhbia.spec` → `dist/AnhBia/AnhBia.exe`; bộ cài:
  Inno Setup 6, `iscc desktop/installer.iss`. Kiểm thử: `python desktop/smoke_test.py dist/AnhBia/AnhBia.exe <ảnh.jpg>`.

### Docker (khuyên dùng cho máy chủ)

```bash
cd anh-bia
cp config.example.toml config.toml
mkdir -p data
echo "APP_UID=$(id -u)" >> .env; echo "APP_GID=$(id -g)" >> .env
echo "ANTHROPIC_API_KEY=sk-ant-..." >> .env; chmod 600 .env     # để dùng ✨ Claude đề xuất
docker compose up -d --build
```

Mở `http://<máy-chủ>:8010`. Lần đầu: tạo tài khoản quản trị, rồi vào **Tài khoản** tạo tài khoản cho nhân viên.
Đổi cổng bằng `ANHBIA_PORT` trong `.env`.

### Không dùng Docker

Cần Python 3.12+. Giao diện đã build sẵn trong `frontend/dist`, không cần Node.

```bash
cd anh-bia
cp config.example.toml config.toml
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...        # để dùng ✨ Claude đề xuất
cd backend && ../.venv/bin/python -m uvicorn anhbia.main:app --host 0.0.0.0 --port 8010
```

Dữ liệu (SQLite, ảnh nền, mặt nạ tách nền, bản xuất, logo, danh mục, model tách nền) nằm ở `anh-bia/data/` (đổi bằng `[server] data_dir` hoặc biến
`ANHBIA_DATA_DIR`). Sao lưu = chép thư mục này. Ảnh bìa bị xóa nằm **Thùng rác** `[trash] days` ngày (mặc định 30; lấy lại
được), sau đó máy chủ tự xóa hẳn cả tệp (kiểm mỗi 6 giờ).

Đăng nhập: phiên lưu ở máy chủ (bảng `sessions`), cookie ký HMAC, hạn 30 ngày. Đăng xuất thu hồi phiên ngay; đặt lại mật
khẩu, khóa tài khoản hoặc **Đăng xuất mọi máy** (trang Tài khoản) thu hồi mọi phiên của tài khoản. Nâng cấp từ bản trước
khi có bảng này: mọi người đăng nhập lại một lần.

## Claude đề xuất

- Khóa (tạo ở console.anthropic.com → API Keys): biến môi trường **`ANTHROPIC_API_KEY`** trên máy chủ, hoặc quản trị dán
  khóa ngay trong thẻ **✨ Claude đề xuất** (lưu ở `data/claude_api_key.txt`, chỉ tài khoản chạy app đọc được; biến môi trường được ưu tiên). Chỉ
  máy chủ đọc khóa; trình duyệt của nhân viên không bao giờ thấy khóa. Chưa đặt khóa thì thẻ Claude báo *Chưa cấu hình*, mọi chức năng
  khác vẫn chạy.
- Cấu hình ở mục `[claude]` của `config.toml`: model (mặc định `claude-opus-5-5`), `effort` (`low` nhanh / rẻ hơn, `high`
  kỹ hơn), thời gian chờ, đơn giá để ghi chi phí.
- Mỗi lần đề xuất gửi Claude: ảnh nền thu nhỏ (rộng 1280 px), khung mặt tìm được, tên bài / ca sĩ / nhạc sĩ, thiết kế đang
  có, danh mục tên bài, ghi chú của nhân viên. Nhận về 3 phương án (mẫu, bên chữ, tông màu, cách chia dòng tên bài, font
  trong bộ đã duyệt, độ sáng, làm tối nền…), nhận xét ảnh nền và prompt tạo lại ảnh nền. Claude **không vẽ chữ**: chữ vẫn do
  bộ vẽ của app vẽ nên đúng nhận diện kênh và dấu tiếng Việt.
- Chi phí khoảng 0,03–0,06 USD mỗi lần, ghi ở từng ảnh bìa; nhật ký ghi ai dùng, lúc nào.

## Tách nền ca sĩ

![Tách nền ca sĩ](docs/anh/tach_nen.jpg)

- Chạy **ngay trên máy chủ** bằng [onnxruntime](https://onnxruntime.ai) (CPU, không cần GPU); ảnh nền không gửi ra ngoài.
  App tự tách khi tạo ảnh bìa / đổi ảnh nền, ở luồng nền; nhân viên vẫn làm việc bình thường trong lúc chờ.
- Model mặc định **ISNet** (`isnet-general-use`, 171 MB): ~1 giây suy luận, 2–3 giây cả đọc / ghi ảnh trên máy 4 nhân;
  RAM thêm ~0,9 GB khi đang dùng, tự nhả sau 10 phút không dùng.
- Lần đầu dùng, app **tự tải model** từ GitHub releases của dự án [rembg](https://github.com/danielgatis/rembg) (kiểm
  md5) vào `data/models/`. Máy chủ không ra Internet: tải trước ở máy khác rồi chép tệp `.onnx` vào `data/models/`:

  ```bash
  cd anh-bia/backend && python -m anhbia.segment --download            # model theo config.toml
  python -m anhbia.segment ../anh-ca-si.jpg ket-qua.png                # thử tách một ảnh
  ```
- Cấu hình ở mục `[segment]`: `model = "birefnet-lite"` cho tóc / micro đẹp hơn rõ (~13 giây / ảnh, RAM đỉnh ~6,5 GB:
  chỉ dùng trên máy mạnh); `auto = false` để chỉ tách khi nhân viên bấm; `enabled = false` để tắt hẳn.
- Claude đề xuất nhận thêm **vùng ca sĩ** (khung + lưới 16×9) nên đặt chữ tránh tóc / vai / micro chính xác hơn và có
  thể đề xuất chữ sau ca sĩ, viền sáng, làm tối nền.
- Ghép ca sĩ lên **nền có sẵn** (8 nền vẽ bằng mã trong `frontend/src/thumbnail/engine/scenes.ts`: gradient, đèn rọi,
  bokeh, hoa rơi, mưa — không dùng ảnh có bản quyền; vẽ lần nào cũng y hệt) hoặc **ảnh gốc làm mờ** (xóa ca sĩ, lấp bằng
  màu xung quanh, làm mờ), hoặc ảnh tải lên; sau đó dời / phóng / lật ca sĩ (lưu trong `design.person`: `scene`, `x`, `y`,
  `scale`, `flip`).
- Giấy phép: rembg MIT, trọng số ISNet Apache-2.0, BiRefNet MIT.

## Đặt ảnh bìa cho video YouTube (tùy chọn)

Đặt `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` (OAuth của kênh, quyền `youtube.upload` hoặc
`youtube.force-ssl`) trong biến môi trường. Trình sửa: **Phiên bản & đăng → YouTube…** ở phiên bản muốn đặt → **Kiểm tra**
(hiện kênh, video, ảnh hiện tại → ảnh sẽ đặt) → xác nhận. Token chỉ có quyền `youtube.upload` thì không đọc được tên kênh:
đặt `[youtube] channel_name = "…"` (và `channel_id`) trong `config.toml` để hộp xác nhận ghi đúng kênh.

## Phát triển

```bash
# máy chủ + kiểm thử (Claude, YouTube chạy trên máy giả lập; không cần khóa; tách nền dùng mặt nạ giả)
cd anh-bia/backend && python -m pytest -q
# thêm kiểm thử với model tách nền thật (thư mục có isnet-general-use.onnx, ảnh ca sĩ ở nửa trái tùy chọn)
ANHBIA_TEST_MODELS=../data/models ANHBIA_TEST_PHOTO=<ảnh.jpg> python -m pytest -q tests/test_segment.py

# giao diện: chạy thử với máy chủ ở cổng 8010, build lại dist trước khi commit (CI kiểm tra dist khớp mã nguồn)
cd anh-bia/frontend && npm ci && npm run dev
npm run test:unit   # kiểm thử đơn vị: hoàn tác, tự lưu / xuất, cảnh báo, tìm kiếm (Node, không cần trình duyệt)
npm run build

# nghiệm thu giao diện (Playwright, Chromium) với app đang chạy
#   app có đăng nhập: ANHBIA_USER / ANHBIA_PASS; MOCK_URL=<máy giả lập> để thử AI về muộn (backend/tests/mock_services.py)
node anh-bia/tools/nghiem_thu.js http://127.0.0.1:8010 <ảnh nền ca sĩ một bên .jpg> <thư mục ảnh chụp> [kết quả.json]
```

## Cấu trúc

```
anh-bia/
  backend/anhbia/        FastAPI + SQLite: ảnh bìa, tìm mặt (OpenCV), xuất, danh mục, logo, tài khoản, nhật ký
    ai.py                ✨ Claude đề xuất (Claude API qua SDK chính thức `anthropic`)
    segment.py           tách nền ca sĩ (onnxruntime, model ISNet / BiRefNet), luồng nền
    defaults/            danh mục tên bài / ca sĩ / nhạc sĩ mặc định
  backend/tests/         pytest + máy giả lập Claude API / YouTube
  frontend/src/          React + Vite; thumbnail/engine/ = bộ vẽ chữ (Fabric.js 7, font OFL tự lưu)
  frontend/dist/         giao diện đã build (máy chủ phục vụ luôn)
  tools/nghiem_thu.js    nghiệm thu giao diện
  docs/                  hướng dẫn, kế hoạch, ảnh minh họa
```

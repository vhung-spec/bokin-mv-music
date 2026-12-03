# Trình chạy Google Flow nền

Tạo ảnh và video bằng **credit gói Google AI Pro/Ultra** mà không phải mở giao diện Flow: một Chrome chạy nền
(ngoài màn hình hoặc không cửa sổ) làm thay người dựng; ảnh/clip tự về đúng cảnh trong BOKIN MV Studio.

```
BOKIN MV Studio (máy chủ)  ──giao việc──▶  flow_agent.py (máy có Chrome)  ──▶  Google Flow (Chrome chạy nền)
        ▲                                                                              │
        └──────────────── tệp ảnh / video gửi về, gắn đúng cảnh + đúng ảnh đã duyệt ◀──┘
```

## Lưu ý trước khi dùng

- **Tắt mặc định, ngoài luồng sản xuất chuẩn.** Chỉ dùng khi quản trị chủ động bật `[flow_agent] enabled = true` trong
  `config.toml` (khi tắt, dịch vụ `flow_auto` không hiện trong app và API trình chạy từ chối). Luồng chuẩn: Google Flow
  thủ công + mã lượt `MV###_C###_imgV##_take##` (Bảng Google Flow trong app).

- **Flow không có API.** Trình chạy điều khiển trang web Flow như một người dùng. Google không hỗ trợ cách này và
  điều khoản không cho phép truy cập tự động: tài khoản có thể bị hạn chế. **Dùng một tài khoản Google riêng** có gói AI.
- Trình chạy **không** vượt kiểm tra chống bot. Google yêu cầu xác minh thì nó dừng nhận việc và báo trong app
  (Cài đặt dịch vụ); chạy lại bước đăng nhập để xử lý.
- Flow đổi giao diện thì trình chạy có thể không tìm thấy nút: sửa `selectors.json` (không cần sửa mã), xem mục
  "Khi Flow đổi giao diện".

## Cài trên máy Windows có Chrome

1. Máy chủ app: đặt biến môi trường `BOKIN_FLOW_AGENT_TOKEN` (một chuỗi bí mật bất kỳ, dài) rồi khởi động lại app.
2. Máy chạy trình chạy (có thể chính là máy chủ): cài Python 3.10+ và Google Chrome, chép thư mục app (hoặc ít nhất
   `tools\flow_agent` và `scripts\flow_agent_*.bat`).
3. `scripts\flow_agent_cai_dat.bat` — tạo môi trường Python, mở tệp `%USERPROFILE%\BokinFlowAgent\cau_hinh.bat` để điền
   `BOKIN_SERVER` (vd `http://192.168.1.10:8000`) và `BOKIN_FLOW_AGENT_TOKEN` (giống máy chủ).
4. `scripts\flow_agent_dang_nhap.bat` — Chrome hiện ra với **hồ sơ riêng** (không đụng Chrome bạn đang dùng): đăng nhập
   Google, mở Flow, đồng ý điều khoản nếu được hỏi, **đóng cửa sổ**. Trình chạy tự kiểm tra và in kết quả.
5. `scripts\flow_agent_chay.bat` — để cửa sổ dòng lệnh đó chạy. Chrome nằm ngoài màn hình, không làm phiền. Trang
   **Cài đặt dịch vụ** của app hiện "● đang chạy, đã đăng nhập, … credits".
6. Trong app chọn dịch vụ **"Google Flow — tự động, Chrome chạy nền"** cho ảnh (bước 4) và chuyển động (bước 6), bấm Tạo
   như mọi dịch vụ khác: tiến độ hiện ngay trong app, kết quả tự về.

Tự chạy khi bật máy: Task Scheduler → Create Task → Trigger "At log on" → Action: `scripts\flow_agent_chay.bat`.

## Lệnh

```
python flow_agent.py login   [--profile DIR]                 # đăng nhập Google (hiện cửa sổ)
python flow_agent.py check   [--mode offscreen|headless]     # đã đăng nhập? thấy các nút cần dùng? (không tốn credit)
python flow_agent.py run     --server URL [--mode offscreen|headless|visible] [--once]
python flow_agent.py inspect [--url LINK-DỰ-ÁN-FLOW] [--out THƯ-MỤC]
```

- `--mode offscreen` (mặc định): cửa sổ Chrome thật nằm ngoài màn hình — giống trình duyệt thường nhất.
- `--mode headless`: không có cửa sổ (máy chủ không màn hình). Nếu Flow chạy kém ở chế độ này, dùng `offscreen`.
- `--mode visible`: hiện cửa sổ để theo dõi khi chỉnh sửa.

## Cách làm một việc

1. Nhận việc từ app (ảnh: prompt + ảnh tham chiếu nhân vật; video: ảnh đã duyệt làm khung đầu + prompt chuyển động).
2. Mở (hoặc tạo) dự án Flow tên `BOKIN · <tên MV>`; chọn chế độ *Create Image* hoặc *Frames to Video*.
3. Tải ảnh lên (Ingredients / khung đầu), đặt 16:9, 1 kết quả, dán prompt.
4. Báo app **"đang bấm Tạo"** rồi bấm Tạo. Từ đây nếu mất kết nối, app báo "có thể đã trừ credit" và **không tự tạo lại**.
5. Chờ kết quả mới xuất hiện, lấy tệp, gửi về app. Flow báo lỗi chính sách / hết credit thì báo lỗi rõ ràng về app.

Hủy trong app trước bước 4 thì trình chạy bỏ qua việc (không tốn credit).

## Khi Flow đổi giao diện

1. `python flow_agent.py inspect --mode visible --url <link một dự án Flow>` → tạo `flow_inspect_*.json` (danh sách nút,
   nhãn, ô nhập) và ảnh chụp `.png`. **Tệp có thể chứa tên/email tài khoản** — xem trước khi gửi cho người khác.
2. Sửa ứng viên tương ứng trong `selectors.json` (cú pháp selector của Playwright: `role=button[name=/Tạo/i]`,
   `text=/Frames to Video/i`, CSS…). Mỗi khóa là một danh sách; trình chạy thử lần lượt.
3. `python flow_agent.py check` để xác nhận.

## Đã kiểm thử

Toàn bộ vòng app → trình chạy → trang Flow **giả lập** (`tools/mock_services.py`, `/fx/tools/flow`) → app, bằng Chromium
không cửa sổ: tạo ảnh có ảnh tham chiếu, tạo video từ đúng ảnh đã duyệt, Flow từ chối vì chính sách, hủy trước khi làm,
chưa đăng nhập, mất kết nối giữa chừng (`backend/tests/test_flow_agent.py`). **Chưa chạy trên Google Flow thật**: các
selector trong `selectors.json` viết theo giao diện Flow đã biết và cần hiệu chỉnh lần đầu bằng `check` / `inspect`.

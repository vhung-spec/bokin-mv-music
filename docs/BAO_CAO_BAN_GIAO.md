# Báo cáo bàn giao — BOKIN MV Studio (bản 1.2)

Ngày 03/12/2026 (bản 1.2 — mục 12; bản 1.1 ngày 02/12/2026) · Nhánh `claude/bokin-mv-studio-v50vtl` · Repo `vhung-spec/bokin-mv-music`

## 1. Tóm tắt

> **Bản 1.2 (mục 12):** mặc định MV **một ca sĩ hát nhép** theo bản thu; worker tiến trình riêng có thẻ thuê và
> "Chờ đối soát"; nghiệm thu trọn bài Bolero 145 s ra MP4 1080p24 + bộ Premiere. Hát nhép AI thật còn chờ quyền
> truy cập (mục 12.5).

- App web nội bộ, giao diện tiếng Việt, dùng bằng Chrome/Edge trên Windows. Đủ **7 bước**: Bài hát → Cách kể → Chọn cảnh →
  Tạo & duyệt ảnh → Xem thử bằng ảnh tĩnh → Chuyển động → Xuất MV + bộ dựng Premiere.
- Stack: React/TypeScript (Vite) · Python/FastAPI · SQLite · thư mục media · FFmpeg/ffprobe.
- **Không dùng lại Mondo**: đã chạy thử với bài mẫu 57 giây. Bộ phân tích của nó nhận nhầm tempo (143 thay vì 72 BPM), gộp cả
  bài thành một đoạn, cắt ở 12,5 / 25,9 / 39,2 s thay vì ranh giới thật. Nó cũng không tạo clip từ ảnh đã duyệt. Chi tiết
  trong [`DANH_GIA_LUA_CHON.md`](DANH_GIA_LUA_CHON.md).
- Ba dịch vụ tách riêng. Mỗi dịch vụ có ít nhất một lựa chọn **chạy thật trên máy chủ không có GPU**. Phần cho GPU (ComfyUI
  Qwen-Image / Wan2.2) và cho API chính thức (Claude, ElevenLabs Flows) đã viết xong, nhưng mới thử qua máy chủ giả lập.
- Đã làm cả 3 mốc A, B, C. **Video AI thật chưa chạy được**: máy chủ không có GPU, còn khóa ElevenLabs thiếu quyền tạo
  ảnh/video và đã hết credit. Vì vậy clip trong dự án mẫu là **chuyển động máy quay mô phỏng, không phải AI**.

## 2. Khởi động

```bash
bash scripts/install.sh && bash scripts/start.sh     # Linux; từ Windows mở http://<IP-máy-chủ>:8000
scripts\install.bat   rồi   scripts\start.bat         # chạy thẳng trên Windows; tự mở http://localhost:8000
```
- Từ bản 1.2: `start.sh` / `start.bat` chạy **web + worker** (hai tiến trình); chạy riêng bằng `start_web.*` / `start_worker.*` (mục 12.2).
- Cấu hình: chép `config.example.toml` thành `config.toml`.
- Khóa API đặt trong biến môi trường: `ANTHROPIC_API_KEY`, `ELEVENLABS_API_KEY`, `OPENAI_API_KEY`.
- Mở dự án mẫu: trang chủ → **Mở gói dự án (.bokin.zip)…** → chọn `samples/du_an_mau_me_oi_con_ve.bokin.zip`.
- Chạy AI trên CPU (LLM + máy chủ ảnh): làm theo mục 2 của README.

## 3. Bước nào chạy bằng AI thật, bước nào dùng media nhập tay

| Bước | Dự án mẫu "Mẹ Ơi Con Về" (57,9 s, 8 cảnh) | Ghi chú |
|---|---|---|
| Nhạc | **Tổng hợp bằng code** (`tools/make_sample_song.py`), lời tự viết. Giọng hát hướng dẫn = ElevenLabs TTS tiếng Việt (khoảng 250 ký tự) | Quyền sử dụng sạch. Đây là giọng đọc, không phải giọng hát thật. |
| 3 cách kể, hồ sơ hình ảnh, 2 phương án/cảnh, viết lại prompt cảnh 03 | **AI thật**: Qwen3-4B-Instruct (Apache-2.0) chạy CPU qua llama.cpp, gọi theo chuẩn OpenAI | Khoảng 4,4 token/giây. Tiếng Việt dùng được, đôi chỗ ghi mã nhân vật thay cho tên. |
| Ảnh 8 cảnh + 11 ảnh tạo lại | **AI thật**: Dreamshaper-8-LCM + IP-Adapter Plus trên CPU, **có gửi kèm tệp ảnh tham chiếu nhân vật** | Khoảng 29–32 giây/ảnh. |
| Ảnh tham chiếu nhân vật | Tạo bằng chính model ảnh cục bộ (thay cho ảnh casting) | Khi dùng thật: tải ảnh diễn viên. |
| Chuyển động (16 clip) | **Không AI**: máy quay mô phỏng (đẩy/kéo/lia, đung đưa khi có "gió") chạy trên đúng tệp ảnh đã duyệt | Nhân vật không cử động. |
| Bài 4 phút kiểm tra đồng bộ | **Media nhập tay**: ảnh màu đánh số; clip 30 fps / 4:3 / có tiếng / ngắn hơn / dài hơn cảnh | Không cần AI. |
| ComfyUI Qwen-Image/Wan2.2, ElevenLabs Flows, Claude | Thử bằng **máy chủ giả lập** (`tools/mock_services.py`) | Đúng giao thức; chưa chạy model thật. |

## 4. Kết quả nghiệm thu

Số liệu gốc nằm trong `docs/nghiem_thu/*.json`, ảnh chụp màn hình trong `docs/nghiem_thu/man_hinh/`.

| # | Phép thử | Kết quả |
|---|---|---|
| 1 | Dự án mẫu 45–60 s, 6–8 cảnh, có phiên khúc + điệp khúc | **Đạt.** 57,9 s, 8 cảnh: Intro / Phiên khúc ×2 / Điệp khúc ×2 / Điệp khúc 2 ×2 / Outro, cắt ở đầu câu và bắt vào phách. |
| 2 | Từ giao diện: chọn hướng kể, sửa một cảnh bằng tiếng Việt, duyệt ảnh, phát toàn đoạn với nhạc | **Đạt.** Đã chạy tự động bằng Playwright trên trình duyệt (ảnh `01`–`05`). Cảnh 03 sửa bằng tiếng Việt, AI viết lại prompt tiếng Anh. |
| 3 | Hai phiên bản chuyển động từ cùng một ảnh, chọn bản thứ hai | **Đạt.** Cảnh 05 có clip v1, v2 cùng từ ảnh v1. Bảng ghi của MP4 cuối dùng `clip_version: 2`. |
| 4 | **"Giữ nguyên ảnh cảnh 05, chỉ đổi chuyển động thành gió nhẹ"** | **Đạt.** Ảnh cảnh 05 vẫn là v1 (đang khóa). Clip v3 "gió nhẹ / máy cố định" tạo từ ảnh v1. Xuất lại chỉ dựng **1/8 đoạn, mất 6,8 s**; 7 cảnh còn lại giữ nguyên ảnh và clip. Ảnh `06`. |
| 5 | Thay riêng cảnh 04 ở giữa MV | **Đạt.** Ảnh mới v2, clip mới. Clip cũ vẫn giữ nhưng được đánh dấu "thuộc ảnh trước". Các cảnh khác giữ nguyên. Xuất lại dựng 1/8 đoạn trong 8,6 s; nhạc chạy liên tục, lệch 0,19 khung. |
| 6 | Đóng và mở lại dự án | **Đạt.** Tắt rồi bật lại máy chủ: chữ ký trạng thái giống hệt (`00a7277e423f1139`). Đóng gói `.bokin.zip` rồi mở trên một bản cài mới (dữ liệu trống): cũng giống hệt, MP4 phát được. |
| 7 | Tải lại trang trong lúc tạo clip; bấm hai lần | **Đạt.** Tải lại giữa chừng: tác vụ vẫn hiện tiến độ và xong bình thường. Bấm 2 lần cùng khóa: 2 phiên bản ra đúng 2 tác vụ. Dịch vụ giả lập tính phí nhận đúng 2 lượt, không trùng. |
| 8 | Chưa rõ dịch vụ đã nhận yêu cầu chưa | **Đạt (giả lập).** App sập giữa lúc gửi thì tác vụ chuyển sang "Chưa rõ". Bấm **Kiểm tra trạng thái**: ComfyUI tìm lại được yêu cầu theo mã tất định và theo dõi tiếp, không gửi lại. ElevenLabs không tìm thấy thì báo "có thể gửi lại an toàn". Job cũ xong sau khi đã đổi ảnh: clip vẫn gắn vào **ảnh cũ**. |
| 9 | Bài 4 phút với media có sẵn: ffprobe, đồng bộ đầu/giữa/cuối | **Đạt.** 267,9 s, 36 cảnh. ffprobe: 1920×1080, 24 fps, H.264 High yuv420p, AAC 48 kHz, lệch hình–nhạc **8 ms (0,19 khung)**. Điểm cắt 01→02, 18→19, 35→36 đúng tới từng khung (khung F-1 mang màu cảnh trước, khung F mang màu cảnh sau). Tiếng lệch **0 ms** ở 5 s / 134 s / 256 s (tương quan 0,9999). Clip 30 fps, 4:3 (cắt vùng), có tiếng (đã loại), ngắn hơn cảnh (giữ khung cuối / làm chậm) đều xử lý đúng. Xuất mất 93 s. |
| 10 | Kiểm thử tự động | **13/13 bài đạt** (`pytest`): luồng chính, bắt đầu từ ý tưởng rồi gắn nhạc, đóng gói/nhập, ComfyUI có ảnh tham chiếu + Wan, ElevenLabs Veo (`start_frame`, `generate_audio=false`, chi phí), trạng thái "chưa rõ", kết quả đến muộn, cùng các hàm lời / chia cảnh / khung / vùng cắt. |

**Đánh giá độ nhất quán nhân vật** (Mốc B, một nhân vật ở 3 cỡ cảnh): xem `docs/nghiem_thu/anh/nhat_quan_nhan_vat*.jpg`.
- Không dùng tham chiếu: bố cục đúng toàn / trung / cận, nhưng mỗi ảnh ra một gương mặt khác.
- IP-Adapter ở mức 0,35–0,6: giữ được mặt, tóc, áo, nhưng cảnh nào cũng thành chân dung và hay sinh thêm người thứ hai.
- Đã chỉnh mức tham chiếu theo cỡ cảnh (toàn 0,12 · trung 0,2 · cận 0,4) và thêm "duplicate person" vào prompt loại trừ.
  Bố cục và hành động đã đúng (`dai_anh_du_an_mau.jpg` là lượt đầu); đổi lại, gương mặt giữa các cảnh kém đồng nhất hơn.
- Kết luận: model chạy CPU chỉ đủ để thử luồng. Cần ComfyUI Qwen-Image-Edit-2509 hoặc Gemini/Seedream qua API (nhận nhiều ảnh
  tham chiếu) mới đạt cả nhất quán lẫn bố cục.

**Thời gian và số lượt tạo lại** (dự án mẫu, CPU 4 lõi):

| Hạng mục | Số liệu |
|---|---|
| Kịch bản AI (thành công) | Cách kể 295 s · hồ sơ 252 s · phương án cảnh 1.825 s (8 cảnh × 2 phương án) · viết lại prompt 55 s |
| Kịch bản AI (lượt hỏng) | 2 lượt gợi ý cảnh bị hủy (1.800 s). Lượt 1: model viết quá dài. Lượt 2: giới hạn token quá thấp nên lô nào cũng bị cắt. Đã sửa: prompt ngắn hơn, giới hạn token theo lô, tự chạy lại khi bị cắt, lưu từng lô để tiếp tục sau gián đoạn. |
| Ảnh | Tạo **19 ảnh, duyệt 8**. Tạo lại 11: 1 ảnh cho phép thử thay cảnh 04, 10 ảnh vì lỗi bố cục do tham chiếu quá mạnh. |
| Clip | Tạo **16 clip** (126,7 s video), **chọn 8**. Hai bản cảnh 05 và bản "gió nhẹ" là theo kịch bản thử; 5 clip làm lại vì đổi ảnh. |
| Xuất | Lần đầu 35,5 s (8/8 đoạn) · đổi một cảnh 6,8–8,6 s (1/8) · bản cuối 25,4 s (5/8) · nháp 720p 10 s · Premiere 2 s |
| Lỗi đồng bộ / kỹ thuật | 0. Mọi bản xuất đều đạt kiểm tra ffprobe. |

## 5. Chi phí

- Dự án mẫu **không tốn phí API**: mọi bước AI chạy cục bộ. Chỉ dùng khoảng 250 ký tự ElevenLabs TTS cho giọng hướng dẫn của
  bài mẫu. Tài khoản ElevenLabs hiện chỉ còn 4 credit.
- App ghi chi phí ước tính cho từng lần tạo, gồm cả lượt hỏng, từ bảng `[pricing]`. Hộp thoại xác nhận hiển thị số cảnh, số giây
  và tổng tiền trước khi gửi.
- Để so sánh API với GPU theo **chi phí trên mỗi phút MV đã duyệt**, dùng số đo thật từ dự án mẫu (đã gồm lượt làm lại):
  - mỗi phút MV đã duyệt cần **≈ 131 giây video** và **≈ 20 ảnh**;
  - chi phí API ≈ 131 × (đơn giá/giây video) + 20 × (đơn giá/ảnh) + phí LLM;
  - chi phí GPU ≈ (131 giây video × thời gian GPU cho mỗi giây video + 20 ảnh × thời gian/ảnh) × đơn giá giờ GPU.
- Chưa so sánh được bằng tiền thật vì chưa có GPU và chưa gọi được API (đã nói ở mục 1). Khi có, điền đơn giá vào `[pricing]`;
  trang Tác vụ và bảng `jobs` trong SQLite sẽ cho số thực.

## 6. Còn thiếu cấu hình / hạn chế

1. **Video AI thật**, cần một trong hai:
   - máy GPU ≥ 24 GB VRAM chạy ComfyUI + Wan2.2 TI2V-5B (dùng sẵn `workflows/comfyui/wan22_ti2v_5b_i2v.json`);
   - khóa ElevenLabs có quyền **image_video_generation** và nạp credit, rồi đặt `[video] provider = "elevenlabs"`.

   Cả hai đều chỉ cần đổi `config.toml`, không sửa mã.
2. **Ảnh nhất quán hơn**: ComfyUI Qwen-Image-Edit-2509 (3 ảnh tham chiếu) hoặc ElevenLabs Flows `gemini-3.1-flash-image`.
3. **Kịch bản tiếng Việt tốt và nhanh hơn**: đặt `ANTHROPIC_API_KEY` và `[script] provider = "anthropic"`, model mặc định
   `claude-opus-5-5`. Trên CPU, LLM cục bộ mất khoảng 40 phút cho một bài 8 cảnh.
4. Workflow ComfyUI viết theo tên nút và tên file model chuẩn. Nếu máy GPU đặt tên khác thì sửa trong JSON, hoặc xuất lại từ
   ComfyUI rồi thay bằng placeholder (README có hướng dẫn).
5. **RAM**: LLM cục bộ (khoảng 9 GB) và máy chủ ảnh (khoảng 8 GB) không chạy cùng lúc được trên máy 16 GB, phải bật lần lượt.
6. Lời dạng TXT chỉ có mốc nháp; chỉnh bằng công cụ chạm nhịp. Vbee còn thiếu `App-Id` (không cần cho MV).
7. Hát nhép, karaoke từng chữ, video dọc, đăng nhập/phân quyền: **đã làm ở giai đoạn 1–3** (mục 8).

## 7. Tệp bàn giao

| Tệp | Nội dung |
|---|---|
| `samples/du_an_mau_me_oi_con_ve.bokin.zip` (54 MB) | Dự án mẫu đầy đủ: 19 phiên bản ảnh, 16 clip, lịch sử tác vụ, MP4 cuối. Mở lại được. |
| Trong gói / sau khi mở: `data/projects/pj_d0e63e1d0a/exports/me-oi-con-ve_mv_20261202-075923.mp4` | **MV cuối 1080p** (57,9 s, 20 MB), đã gửi kèm trong phiên làm việc |
| `samples/me_oi_con_ve_57s.*`, `samples/que_nha_4phut.*` | Nhạc mẫu + LRC/TXT (có nhãn đoạn) |
| `docs/nghiem_thu/ket_qua_ai_cuc_bo.json`, `dong_bo_4phut.json` | Số liệu nghiệm thu |
| `docs/nghiem_thu/anh/`, `docs/nghiem_thu/man_hinh/` | Bảng ảnh độ nhất quán, ảnh chụp 7 bước |
| `config.example.toml`, `scripts/`, `README.md` | Cấu hình mẫu, lệnh cài/khởi động Linux + Windows, hướng dẫn |

## 8. Giai đoạn 1–3 (phát triển tiếp, bản 1.1)

### 8.1 Đã làm

| Giai đoạn | Tính năng | Chạy thật hay giả lập |
|---|---|---|
| 1 | **Số liệu thí điểm** (trang *Số liệu thí điểm* + thẻ ở bước 7): giờ ý tưởng→MV, tỷ lệ duyệt ảnh đầu, lượt tạo lại, giây video và số ảnh cho mỗi phút MV, chi phí/phút MV, theo từng dịch vụ; CSV | **Thật**, tính trên dữ liệu dự án mẫu (1,67 giờ; 38 % duyệt ngay ảnh đầu; 11/8 lượt tạo lại; 131 s video/phút MV) |
| 1 | **Bộ cài máy GPU** (`deploy/gpu/`): ComfyUI + model Qwen-Image, Qwen-Image-Edit-2509, Wan2.2 TI2V-5B, Wan2.2 S2V | Script viết xong, **chưa chạy trên GPU** |
| 1 | **Kiểm tra workflow ComfyUI** (nút ở *Cài đặt dịch vụ*, `tools/check_comfyui.py`) | Đối chiếu với `object_info` lấy từ **mã nguồn ComfyUI thật** (không tải model); đã tìm và sửa lỗi workflow hát nhép (S2V cần 16 fps, ≤ 77 khung, 832×480) |
| 1 | **Claude** cho kịch bản (`claude-opus-5-5`, JSON theo schema) | Kiểm tra đúng định dạng yêu cầu bằng transport giả; **chưa gọi API thật** (chưa có khóa) |
| 2 | **Karaoke từng chữ**: chạm nhịp từng chữ, căn lời tự động (ElevenLabs Forced Alignment), in chữ đổi màu khi hát (ASS/libass), luôn kèm `.srt` | In chữ: **thật** (đã kiểm tra bằng ảnh, dấu tiếng Việt đúng). Căn lời ElevenLabs: **giả lập** |
| 2 | Xuất **9:16 dọc** (720×1280 / 1080×1920) và **1:1**, vùng cắt riêng từng tỷ lệ | **Thật** (ffprobe) |
| 2 | **Hát nhép**: gửi ảnh + đúng đoạn nhạc của cảnh (ưu tiên giọng hát tách) tới ElevenLabs Creatify Aurora hoặc ComfyUI Wan2.2 S2V | **Giả lập** (đúng giao thức; chưa có GPU/credit) |
| 2 | **Nối tiếp clip** từ khung cuối, chuỗi nhiều clip trong một cảnh; **mờ từ đen / về đen** | **Thật** (FFmpeg) |
| 2 | **Kiểm tra chất lượng**: số khuôn mặt, độ giống ảnh tham chiếu (CLIP), khung đen, đứng hình | **Thật** trên dự án mẫu: cảnh 08 bị cảnh báo 2 khuôn mặt cho 1 nhân vật; ngưỡng 0,7 hiệu chỉnh trên dữ liệu thật (cùng người 0,76–0,90; người khác 0,54–0,60) |
| 2 | **Thư viện** nhân vật/bối cảnh/đạo cụ + 4 phong cách mẫu; chỉnh nhịp ×2/÷2, phách mạnh | **Thật** |
| 3 | **Đăng nhập + phân quyền** (Quản trị / Người dựng / Người duyệt), cookie ký HMAC, chống dò mật khẩu | **Thật** (kiểm thử + chạy trên trình duyệt) |
| 3 | **Góp ý theo mốc thời gian** (dấu ✎ trên timeline, đánh dấu đã xử lý) + **nhật ký thao tác** | **Thật** |
| 3 | **Ngân sách dự án** (chặn yêu cầu tính phí vượt ngân sách trước khi gửi) + **báo cáo chi phí theo tháng** (CSV) | **Thật** (chi phí = đơn giá `[pricing]` × số lượt) |
| 3 | **Đăng YouTube**: tải lên kiểu resumable, thumbnail 1280×720 có tên bài, phụ đề tiếng Việt, mặc định riêng tư, chống tải trùng | **Giả lập** YouTube Data API v3 (chưa có OAuth kênh) |
| 3 | **Vận hành**: Docker + compose, HTTPS (Caddy), dịch vụ systemd/NSSM, sao lưu/khôi phục (.sh/.ps1), dọn cache, CI GitHub Actions, hàng đợi ở tiến trình riêng (`python -m bokin.worker`) | Docker build + chạy, HTTPS nội bộ, sao lưu khi app đang ghi, khôi phục, PowerShell 7: **đã chạy**. Chưa chạy: Windows/PowerShell 5.1 thật, systemd thật, Let's Encrypt, GitHub Actions trên GitHub |

### 8.2 Kiểm thử

- `pytest`: luồng chính và 3 nhóm giai đoạn (`test_phase1.py`, `test_phase2.py`, `test_phase3.py`) + kiểm tra workflow
  ComfyUI (`test_comfy_check.py`). Giai đoạn 3 kiểm: chưa đăng nhập bị chặn, tạo quản trị lần đầu, người dựng không đặt được
  ngân sách, người duyệt chỉ góp ý được, nhật ký ghi đúng người, khóa tài khoản làm mất phiên, cookie giả bị từ chối;
  yêu cầu vượt ngân sách bị chặn và không tạo tác vụ; báo cáo chi phí tháng khớp; đăng YouTube gửi đúng tệp MP4 (kích
  thước khớp), đúng ngôn ngữ, thumbnail JPEG, phụ đề `.srt`, bấm lại cùng khóa không tải lần hai, bản nháp bị từ chối.
- Chạy trên trình duyệt (Playwright, 1920 / 1600 / 1366 px): tạo quản trị lần đầu, tạo người duyệt, ngân sách, hộp thoại
  YouTube + thumbnail, báo cáo tháng, người duyệt góp ý tại 0:11 (hiện dấu trên timeline của người khác), nhật ký.

### 8.3 Để chạy thật phần còn giả lập

1. **YouTube**: cấp OAuth của kênh theo `docs/VAN_HANH.md` mục 10.1 (3 biến môi trường `YOUTUBE_*`).
2. **Hát nhép / video AI**: máy GPU theo `deploy/gpu/README.md` rồi bấm *Kiểm tra workflow ComfyUI*; hoặc ElevenLabs có
   quyền tạo video + credit.
3. **Căn lời tự động**: khóa ElevenLabs có quyền Forced Alignment.
4. **Claude**: `ANTHROPIC_API_KEY` + `[script] provider = "anthropic"`.

### 8.4 Để sau

PostgreSQL thay SQLite và lưu media trên MinIO/S3 chỉ cần khi chạy nhiều máy chủ; hiện một máy chủ + một worker là đủ cho
quy mô nội bộ. Hàng đợi đã tách được ra tiến trình riêng (`[workers] embedded = false`).

## 9. Dịch vụ AI trả phí (ảnh, video Google Flow, ChatGPT/Claude)

Theo yêu cầu: ảnh tạo bằng AI thật trả phí, video tích hợp Google Flow, kịch bản bằng ChatGPT hoặc Claude. Cấu hình
mẫu (`config.example.toml`) nay mặc định dùng các dịch vụ này.

| Việc | Dịch vụ | Cách gọi | Đã kiểm tra |
|---|---|---|---|
| Kịch bản | **ChatGPT** (`openai`) — mặc định | OpenAI Chat Completions, Structured Outputs (JSON schema strict), `max_completion_tokens`, `reasoning_effort` | Giả lập: đúng định dạng, đúng `scene_id`, tự bỏ tham số model không nhận |
| Kịch bản | **Claude** (`anthropic`) | SDK chính thức, `claude-opus-5-5`, JSON schema, effort, fallback phía máy chủ khi bị từ chối | Kiểm tra định dạng yêu cầu bằng transport giả (giai đoạn 1) |
| Ảnh | **Google Gemini / Nano Banana Pro** (`gemini`) — mặc định | Gemini API `generateContent`, 16:9, 2K, gửi kèm tới 6 ảnh tham chiếu nhân vật/bối cảnh | Giả lập: ảnh tham chiếu gửi thật, cắt về 16:9, báo lỗi khi bị chặn an toàn |
| Ảnh | **GPT Image** (`openai`) | `images/edits` (có ảnh tham chiếu) hoặc `images/generations` | Giả lập |
| Video | **Google Veo — model của Google Flow** (`google`) — mặc định | Gemini API `predictLongRunning`, ảnh đã duyệt làm khung đầu, 1080p × 8 giây, theo dõi operation, tải video | Giả lập: đúng tệp ảnh đã duyệt, bấm 2 lần không gửi 2 lượt, tự bỏ tham số không hỗ trợ, video bị lọc báo rõ |
| Video | **Google Flow thủ công** | Gói ảnh khung đầu + prompt + hướng dẫn; nhập nhiều clip, tự gắn cảnh theo mã `Cxx` | Chạy thật (không cần khóa) |

**Google Flow không có API chính thức.** Hai đường tích hợp: (1) gọi chính model Veo của Flow qua Gemini API — tự động,
tính phí theo giây vào dự án Google Cloud; (2) làm thủ công trong Flow bằng credit gói Google AI Pro/Ultra rồi nhập clip
về. Không dùng các dịch vụ "Flow API" của bên thứ ba (điều khiển tài khoản Flow cá nhân): trái điều khoản của Google,
có thể bị khóa tài khoản.

**Tên model:** Google và OpenAI đổi tên model liên tục (cuối 2026: Veo 3.1 / Gemini Omni Flash; Nano Banana Pro / 2;
GPT-5.x, GPT Image 2.x). Vì vậy `model = "auto"`: app đọc danh mục model của tài khoản (miễn phí) và chọn theo danh sách
ưu tiên; trang **Cài đặt dịch vụ → Xem model khả dụng** cho biết model đang dùng. Dịch vụ video chỉ chọn model hỗ trợ
`predictLongRunning` (giao thức Veo); nếu sau này Google chỉ còn model video theo giao thức khác, trang Cài đặt sẽ báo
"không có model phù hợp" thay vì gọi sai.

**An toàn chi phí:** yêu cầu bị từ chối vì tham số (400) không tính phí và được tự sửa rồi gửi lại một lần; ảnh/video
trả phí đang gửi mà app tắt thì tác vụ chuyển "Chưa rõ", không tự gửi lại; ngân sách dự án chặn yêu cầu vượt mức.

**Chưa gọi thật được trong phiên làm việc này:**
- OpenAI: khóa đã lưu vào môi trường cloud nhưng máy chủ OpenAI vẫn báo thiếu xác thực (khóa chưa được chèn) — cần kiểm
  tra lại khóa trong cài đặt môi trường.
- Gemini: khóa dùng header `x-goog-api-key`, không lưu qua biểu mẫu được; phải thêm trong cài đặt môi trường.
- Claude: khóa Anthropic chỉ đặt được dưới dạng biến môi trường `ANTHROPIC_API_KEY` trong cài đặt môi trường.

Trên máy chủ của BOKIN: đặt `OPENAI_API_KEY`, `GEMINI_API_KEY` (và `ANTHROPIC_API_KEY` nếu dùng Claude) rồi mở
**Cài đặt dịch vụ**: mỗi dịch vụ hiện "✓ Sẵn sàng — model …" là đã gọi được thật.

## 10. Ảnh và video dùng credit gói Google Flow (mặc định)

Google Flow không có API, nên credit gói Google AI Pro/Ultra chỉ dùng được khi tạo **trong Flow**. App biến Flow thành
một bước làm việc liền mạch, không cần sao chép tay giữa các cửa sổ:

| Việc | App chuẩn bị | Người dựng làm trong Flow | App nhận về |
|---|---|---|---|
| Ảnh (bước 4) | Prompt ảnh từng cảnh (mã `C01…`), ảnh tham chiếu nhân vật/bối cảnh đặt tên rõ ràng để làm *Ingredients*, lời hát | Tạo ảnh 16:9, tải về, đặt tên `C05.png` | Kéo thả: tự gắn cảnh, thành phiên bản ảnh mới (nguồn Google Flow), tùy chọn tự duyệt |
| Video (bước 6) | Ảnh đã duyệt làm khung đầu, prompt chuyển động tiếng Anh, cảnh nào cần *Extend* | Frames to Video, 8 giây (+ Extend), tải về, đặt tên `C05.mp4` | Kéo thả: tự gắn cảnh và **đúng ảnh đã duyệt**, chọn bản như clip AI |

- Mặc định `[image] provider = "flow"`, `[video] provider = "flow"`: bấm "Tạo ảnh" / "Tạo chuyển động" sẽ mở Bảng Google Flow
  thay vì gửi yêu cầu tính phí; máy chủ cũng từ chối tạo tác vụ cho dịch vụ "flow" (không thể vô tình tốn tiền API).
- Gói `.zip` cho người làm trên máy khác: ảnh tham chiếu hoặc ảnh khung đầu, `prompts.txt`, `prompts.csv` (mở bằng Excel),
  `HUONG_DAN.txt`, `manifest.json`.
- Không dùng dịch vụ bên thứ ba điều khiển tài khoản Flow tự động (vd. các "Google Flow API" không chính thức): trái điều
  khoản của Google, phải giao phiên đăng nhập Google cho bên thứ ba, có nguy cơ khóa tài khoản.
- Kiểm thử: bảng ảnh/video, gói zip, nhập ảnh/clip với nguồn Google Flow, chặn tạo tác vụ cho dịch vụ "flow"; chạy thử
  trên trình duyệt: mở bảng từ bước 4 và hộp thoại Tạo chuyển động, chọn 2 ảnh `C02_flow.png`, `C04_b.png` → tự gắn đúng
  cảnh 02 và 04 rồi nhập thành công.

## 11. Google Flow tự động — Chrome chạy nền (TẮT mặc định từ bản 1.2)

> Từ bản 1.2 trình chạy nền **không nằm trong luồng sản xuất mặc định**: dịch vụ `flow_auto` chỉ hiện khi quản trị bật
> `[flow_agent] enabled = true`. Luồng chuẩn dùng Google Flow **thủ công** với mã lượt `MV###_C###_imgV##_take##` (mục 12).

Theo yêu cầu "không hiển thị giao diện Flow, Chrome chạy nền, dữ liệu chuyển về app":

- **Trình chạy nền** `tools/flow_agent/flow_agent.py` chạy trên máy có Google Chrome, dùng **hồ sơ Chrome riêng** đã
  đăng nhập tài khoản Google có gói. Chế độ `offscreen` (cửa sổ ngoài màn hình, mặc định) hoặc `headless`.
- **Dịch vụ `flow_auto`** (ảnh + video, chỉ khi bật `[flow_agent] enabled`): bấm Tạo trong app → việc vào hàng đợi → trình chạy nhận, mở dự án
  Flow `BOKIN · <tên MV>`, tải ảnh tham chiếu (ảnh) hoặc ảnh đã duyệt làm khung đầu (video), dán prompt, bấm Tạo, chờ,
  lấy tệp, gửi về; app gắn đúng cảnh, đúng ảnh đã duyệt, hiện tiến độ ngay trong app.
- **An toàn credit:** trình chạy báo "đang bấm Tạo" trước khi bấm; mất kết nối sau đó → app báo "có thể đã trừ credit",
  không tự tạo lại. Hủy trong app trước khi bấm Tạo → trình chạy bỏ qua (không tốn credit). Flow từ chối (chính sách,
  hết credit) → lỗi rõ ràng.
- **Xác thực:** mã bí mật `BOKIN_FLOW_AGENT_TOKEN` dùng chung giữa máy chủ và trình chạy; API riêng `/api/flow-agent/*`.
- **Giao diện Flow thay đổi:** bộ chọn nằm trong `tools/flow_agent/selectors.json`; lệnh `check` (không tốn credit) và
  `inspect` (liệt kê nút + ảnh chụp) để hiệu chỉnh mà không sửa mã.
- **Rủi ro:** Google không hỗ trợ tự động hóa trang Flow; điều khoản không cho phép truy cập tự động → nên dùng tài khoản
  Google riêng. Trình chạy không vượt kiểm tra chống bot.

**Đã kiểm thử:** vòng đầy đủ app → trình chạy → trang Flow giả lập → app, bằng Chromium không cửa sổ (`test_flow_agent.py`):
ảnh có ảnh tham chiếu, video từ đúng tệp ảnh đã duyệt, prompt chuyển động "gió nhẹ" tới Flow, Flow từ chối vì chính sách,
hủy trước khi nhận việc, phát hiện chưa đăng nhập, trình chạy mất kết nối, mã trình chạy sai.

**Chưa chạy trên Google Flow thật:** máy chủ cloud không truy cập được labs.google và không có tài khoản Google. Máy MAY1
đã liên kết nhưng chưa cho phiên cloud dùng thư mục nào (thường do ứng dụng Claude trên máy cần cập nhật). Lần chạy đầu
cần hiệu chỉnh `selectors.json` bằng `check` / `inspect`.

## 12. Bản 1.2 — MV một ca sĩ hát nhép (theo "BOKIN_MV_Studio_Yeu_cau_cho_Claude.txt")

Ngày 03/12/2026. Mục tiêu: một nhân viên BOKIN dựng MV tiếng Việt có **một ca sĩ chính hát nhép đúng bản thu**, từ bài hát
tới MP4, rồi dựng tiếp trên Premiere Pro (Windows).

### 12.1 Thay đổi

| Yêu cầu | Đã làm |
|---|---|
| Luồng mặc định | Dự án mới mặc định **"Một ca sĩ hát nhép"**: nhập bản thu → khóa ca sĩ → đánh dấu câu hát / nhạc dạo → duyệt bằng ảnh tĩnh → cảnh biểu diễn + hát nhép → kiểm tra từng câu → MP4 + bộ Premiere. **"Kể chuyện"** vẫn chọn được ở bước Cách dựng. Dự án cũ (không có `mode`) mở ra vẫn là kể chuyện, giữ nguyên ảnh, clip, bản xuất. |
| Ca sĩ | Khóa **cấp dự án** (ảnh tham chiếu `ca_si`, trang phục theo đoạn). Ảnh cảnh hát luôn gửi kèm ảnh ca sĩ và yêu cầu thấy rõ miệng. |
| Bản thu là đồng hồ chuẩn | Bản phối (mix) là mốc thời gian duy nhất. Stem giọng chỉ dùng cho hát nhép sau khi **kiểm tra khớp** (lệch đầu ≤ nửa khung, chênh độ dài ≤ 0,1 s, tương quan ≥ 0,3); lệch thì có nút **Khớp lại** (dời + cắt/đệm), giữ bản gốc. |
| TXT/LRC chỉ để hiển thị | Phân tích **giọng thật** (vùng hát, khoảng nghỉ, chữ ngân, câu nhanh, đầu chữ). Mốc câu bám giọng; câu vào chậm được dời và giữ mốc LRC cũ để xem lại. Cảnh không có giọng = nhạc dạo, có giọng = cảnh hát. Điểm cắt **không rơi giữa chữ**: phách rơi vào vùng hát thì dời vào khoảng nghỉ gần nhất. Cảnh hát dài tách ở khoảng nghỉ. |
| Lượt hát nhép | Mỗi lượt ghi **công cụ, model, phiên bản ảnh/clip nền, khung bắt đầu–kết thúc, đoạn audio tuyệt đối** (nguồn mix/stem, từ–đến, tệp). Ghép ở **thời điểm tuyệt đối, tốc độ 1×** (không kéo giãn); clip ngắn hơn cảnh thì cảnh báo, không làm chậm. |
| Kiểm tra từng câu | Lặp từng câu, **dịch khung** (+ = hình muộn hơn), tạo lại riêng câu đó; phân tích khẩu hình tự động: khớp / lệch đều N khung (gợi ý dịch) / không khớp / **chỉ chuyển động đầu hoặc máy quay** (không đạt) / không thấy mặt; đo lệch **đầu–giữa–cuối** trên bản xuất. Bảng **Duyệt hát nhép**. |
| Ghim model | Model ảnh/video/hát nhép ghim theo dự án; đổi cấu hình chung không làm đổi model dự án đang làm. |
| Dựng theo câu hát | Khóa điểm cắt, lặp quanh điểm cắt, nhân vật / trang phục theo đoạn / ảnh gốc địa điểm, xem cảnh trước–hiện tại–sau, thêm phương án ảnh. Clip gắn với **phiên bản ảnh**; đổi ảnh → cờ **"cần cập nhật"**; xuất lại chỉ dựng đoạn bị ảnh hưởng. |
| Hai cách tạo video | **API**: hộp xác nhận hiện số lượt, số giây, chi phí trước khi gửi; chi phí thật lưu là **đã xác minh** hoặc **ước tính**. **Google Flow thủ công**: mã lượt `MV023_C014_imgV03_take02`, nhập tệp tự gắn đúng cảnh + đúng phiên bản ảnh. Trình chạy Chrome nền (mục 11) **tắt mặc định**. Credit Flow tính **riêng** với tiền API; credit đám mây chỉ tính khi tài khoản thanh toán đã xác minh. |
| Worker | FastAPI + SQLite trên **ổ đĩa cục bộ**; worker là **tiến trình riêng**, chạy được nhiều worker. Nhận việc bằng lệnh cập nhật nguyên tử có **thẻ thuê**; máy GPU ở nơi khác nhận việc **qua API**. Trạng thái: chưa gửi / đã gửi có mã / **Chờ đối soát** / đã tải về — không bao giờ tự tạo lại lượt có phí. Hai người cùng duyệt → kiểm tra phiên bản (409). |
| Khóa API | Chỉ đọc từ biến môi trường backend. Thiếu khóa hoặc 401 → ghi rõ tích hợp bị chặn, phần còn lại vẫn chạy. |

### 12.2 Khởi động web và worker

```bash
bash scripts/start.sh                 # Linux: web + worker (2 tiến trình)
scripts\start.bat                     # Windows: worker ở cửa sổ riêng + web, tự mở http://localhost:8000
bash scripts/start_web.sh             # chỉ web       — khởi động lại web không làm mất tác vụ
bash scripts/start_worker.sh          # chỉ worker    — chạy thêm worker thì chạy lệnh này nhiều lần
docker compose up -d                  # dịch vụ app + worker
# systemd: deploy/bokin-mv-studio.service + deploy/bokin-mv-worker.service
```

- `config.toml`: `[workers] embedded = false` (mặc định mới). Cấu hình cũ không có dòng này thì hàng đợi chạy trong web như trước.
- Dữ liệu (`data/`, SQLite) phải ở **ổ đĩa cục bộ** của máy chủ, không đặt trên ổ mạng. Máy GPU chỉ cần mở API (ComfyUI) cho máy chủ.
- Nâng cấp từ bản 1.1: tắt hết web + worker cũ rồi mới chạy bản mới (CSDL tự nâng cấp).

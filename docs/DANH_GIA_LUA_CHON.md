# Đánh giá nhanh và lựa chọn triển khai

## 1. Môi trường đã kiểm tra (máy chủ phát triển)

| Hạng mục | Kết quả |
|---|---|
| Repo | `vhung-spec/bokin-mv-music` trống (chưa có commit) → xây mới |
| CPU / RAM | Intel Xeon 4 lõi (có AVX-512, AMX), 15 GB RAM |
| GPU | **Không có** (không có `nvidia-smi`) |
| FFmpeg / ffprobe | 6.1.1 (có libx264, AAC) |
| Python / Node | 3.13 / 22 |
| Dịch vụ đã cấu hình | Khóa **ElevenLabs** và **Vbee** (proxy gắn khóa tự động) |
| ElevenLabs | Có API Flows tạo ảnh (Gemini 3.1 Flash Image, Seedream, GPT Image — nhận tới 6–14 ảnh tham chiếu) và tạo video từ ảnh (Veo 3.1, Seedance 2 — `start_frame` + `generate_audio=false`). **Nhưng khóa hiện tại thiếu quyền `image_video_generation` và `music_generation`, và tài khoản chỉ còn 4 credit** (đã dùng một ít cho giọng hát hướng dẫn của bài mẫu). |
| Vbee | API TTS cần thêm header `App-Id` chưa được cấu hình → trả 401. Không cần cho MV. |
| Mạng | Cho phép huggingface.co, PyPI, npm → tải được model mở để chạy trên CPU |

## 2. Đánh giá 4 dự án

### Mondo Music Video (hodgemann/mondo-music-video, Apache-2.0)
Dự án lớn (~38 nghìn dòng Python), sản xuất MV gần như tự động: phân tích nhạc → planner tự chia
"passage" → LLM viết prompt → model video (MiniMax H3 qua ComfyUI, WaveSpeed, Seedance) → ghép đúng khung với nhạc gốc.

**Đã thử bằng đoạn nhạc ngắn** (bài mẫu 57 giây, 72 BPM, có intro/phiên khúc/điệp khúc/outro):
- Bộ phân tích cho tempo **143,6 BPM** (gấp đôi thực tế) và **chỉ 1 section "low"** cho cả bài.
- Planner chia 5 passage tại 0 / 12,5 / 25,9 / 39,2 / 52,5 s — lệch khỏi ranh giới thật (6,7 / 20,0 / 33,3 / 36,7 / 50,0 s).
  Mỗi passage dài ~13 s là **một clip sinh từ văn bản chứa nhiều shot bên trong**.

Ba câu hỏi kiểm tra:
1. **Sửa được điểm cắt theo nhạc?** Một phần: sửa được section/downbeat (score editor), nhưng điểm cắt từng shot do planner
   (có seed) quyết định; không có thao tác kéo điểm cắt của từng cảnh.
2. **Truyền đúng ảnh người dùng chọn vào bước tạo clip?** Không: luồng chính là text/reference→video theo lưới khung H3
   (17n+5). Ảnh tham chiếu dùng cho "diễn viên", không phải ảnh khung đầu đã duyệt; phần image-to-video còn ở dạng dự kiến.
3. **Thay riêng một clip rồi ghép lại với nhạc gốc?** Có với bản render cục bộ H3 (render lại một passage, chọn take, ghép lại).

Kết luận: phù hợp sản xuất tự động kiểu montage, **không phù hợp quy trình duyệt của BOKIN** (chọn cách kể → chọn cảnh →
duyệt ảnh → xem bản dựng ảnh tĩnh → tạo clip từ đúng ảnh đã duyệt). Muốn dùng phải sửa sâu planner/worker và lưới khung H3.
Ngoài ra cần GPU (CUDA cho Laya), torch/transformers và hai gói git riêng. → **Không tái sử dụng mã**, chỉ học các ý:
"không bao giờ tự gửi lại job tính phí", "ghép theo số khung rồi gắn lại nhạc gốc", "lưu biên nhận để khôi phục".

### Music2Visual (starrythm/music2visual, Apache-2.0)
Bản MVP không phụ thuộc thư viện: phân tích lời/nhạc → "Timeline IR" với shot nguyên khung liền mạch, storyboard, preview SVG.
Chưa có adapter model thật, giao diện chỉ nhận đường dẫn file trên máy chủ. Ý tưởng **shot liền mạch theo số nguyên khung,
kiểm tra không hở/không chồng** được áp dụng vào bộ dựng của BOKIN (`frame_plan`, kiểm tra ≤ 1 khung).

### Qwen-Image (QwenLM/Qwen-Image, Apache-2.0)
Model ảnh 20B, mạnh về bố cục và chữ. **Qwen-Image-Edit-2509 nhận 1–3 ảnh đầu vào** → giữ mặt/trang phục/bối cảnh theo ảnh
tham chiếu. ComfyUI hỗ trợ sẵn (nút `TextEncodeQwenImageEditPlus`). Cần GPU nhiều VRAM (bản fp8 ~20 GB). Có API chính thức
qua Alibaba Cloud Model Studio. → **Tích hợp qua ComfyUI** (workflow mẫu `workflows/comfyui/qwen_image_*.json`).

### Wan2.2 (Wan-Video/Wan2.2, Apache-2.0)
Có **ảnh → video thật (ảnh làm khung đầu)**: TI2V-5B (720p, 24 fps, ~5 giây/121 khung, chạy được trên GPU 24 GB) và
I2V-A14B (chất lượng cao hơn, cần GPU lớn). S2V-14B (theo âm thanh) để dành cho giai đoạn hát nhép. ComfyUI hỗ trợ sẵn.
→ **Tích hợp qua ComfyUI** (`workflows/comfyui/wan22_ti2v_5b_i2v.json`), clip sinh từ đúng tệp ảnh đã duyệt.

## 3. Quyết định

Xây app gọn theo phương án mặc định: **React/TypeScript + FastAPI + SQLite + thư mục media + FFmpeg/ffprobe**.
Ba dịch vụ tách riêng, mỗi dịch vụ có ít nhất một lựa chọn chạy thật ngay trên máy chủ không GPU:

| Dịch vụ | Chạy thật ở máy này | Dùng khi có GPU | API chính thức |
|---|---|---|---|
| Viết ý tưởng/kịch bản | **Qwen3-4B-Instruct (Apache-2.0) qua llama.cpp, chuẩn OpenAI** · mẫu offline | — | **Claude API** (khuyên dùng), hoặc bất kỳ API chuẩn OpenAI |
| Tạo ảnh | **Dreamshaper-8-LCM + IP-Adapter Plus (CPU, ~36 s/ảnh, nhận ảnh tham chiếu)** · phác thảo | ComfyUI Qwen-Image / Edit-2509 | ElevenLabs Flows (Gemini 3.1 Flash Image…) |
| Video từ ảnh | Chuyển động máy quay mô phỏng (FFmpeg, **không AI**) | ComfyUI Wan2.2 TI2V-5B | ElevenLabs Flows (Veo 3.1 / Seedance 2) |

Giấy phép model dùng thật ở máy này: Qwen3-4B (Apache-2.0), Dreamshaper-8-LCM (CreativeML OpenRAIL-M — cho phép thương mại
kèm điều khoản sử dụng), IP-Adapter (Apache-2.0). Model video AI không chạy được trên CPU trong thời gian hợp lý, nên bước
"tạo chuyển động bằng AI" cần GPU (Wan2.2) hoặc API (ElevenLabs cần bật quyền + nạp credit).

# Báo cáo bàn giao — BOKIN MV Studio (bản 1.0)

Ngày bàn giao: 02/12/2026 · Nhánh: `claude/bokin-mv-studio-v50vtl` · Repo: `vhung-spec/bokin-mv-music`

## 1. Tóm tắt

- App web nội bộ chạy trên trình duyệt (Chrome/Edge trên Windows), giao diện tiếng Việt, đủ **7 bước**: Bài hát → Cách kể →
  Chọn cảnh → Tạo & duyệt ảnh → Xem thử bằng ảnh tĩnh → Chuyển động → Xuất MV + bộ dựng Premiere.
- Stack: React/TypeScript (Vite) · Python/FastAPI · SQLite · thư mục media · FFmpeg/ffprobe. Mondo không dùng lại được cho quy
  trình duyệt của BOKIN (lý do và số liệu thử: [`DANH_GIA_LUA_CHON.md`](DANH_GIA_LUA_CHON.md)).
- Ba dịch vụ tách riêng, mỗi dịch vụ có lựa chọn **chạy thật ngay trên máy chủ không GPU**; lựa chọn GPU (ComfyUI
  Qwen-Image / Wan2.2) và API chính thức (Claude, ElevenLabs Flows) đã viết sẵn, kiểm thử qua máy chủ giả lập.
- Cả 3 mốc A, B, C đều đã làm. Phần **video AI thật** chưa chạy được vì máy chủ không có GPU và khóa ElevenLabs thiếu quyền/hết
  credit — clip trong dự án mẫu là **chuyển động máy quay mô phỏng (không AI)**.

## 2. Khởi động

```bash
bash scripts/install.sh && bash scripts/start.sh          # Linux; mở http://<IP-máy-chủ>:8000 từ Windows
scripts\install.bat  rồi  scripts\start.bat                # chạy thẳng trên Windows; mở http://localhost:8000
```
Cấu hình mẫu: `config.example.toml` (sao thành `config.toml`). Khóa API đặt trong biến môi trường: `ANTHROPIC_API_KEY`,
`ELEVENLABS_API_KEY`, `OPENAI_API_KEY`. Dự án mẫu: trang chủ → **Mở gói dự án (.bokin.zip)…** →
`samples/du_an_mau_me_oi_con_ve.bokin.zip`.

## 3. Bước nào chạy bằng AI thật, bước nào dùng media nhập tay

| Bước | Trong dự án mẫu "Mẹ Ơi Con Về" | Ghi chú |
|---|---|---|
| Nhạc mẫu | **Tổng hợp bằng code** (`tools/make_sample_song.py`), lời do app tự viết; giọng hát hướng dẫn = ElevenLabs TTS tiếng Việt | Quyền sử dụng sạch. Không phải giọng hát thật. |
| 3 cách kể, hồ sơ hình ảnh, phương án cảnh, viết lại prompt | **AI thật**: Qwen3-4B-Instruct (Apache-2.0) chạy CPU qua llama.cpp, đúng adapter chuẩn OpenAI | ~5 token/giây; chất lượng tiếng Việt khá, đôi khi chi tiết lạ. Khuyên dùng Claude API. |
| Ảnh cảnh | **AI thật**: Dreamshaper-8-LCM + IP-Adapter Plus trên CPU, **có truyền tệp ảnh tham chiếu nhân vật** | ⟪ANH_GIAY⟫ giây/ảnh. Chất lượng SD1.5: đôi khi thừa người, sai màu đạo cụ. |
| Ảnh tham chiếu nhân vật | Tạo bằng chính model ảnh cục bộ (thay cho ảnh casting thật) | Ở BOKIN: tải ảnh diễn viên thật. |
| Chuyển động | **Không AI**: chuyển động máy quay mô phỏng (đẩy/kéo/lia/đung đưa khi có gió) trên đúng ảnh đã duyệt | Video AI cần GPU (Wan2.2) hoặc API (ElevenLabs Veo/Seedance). |
| Bài 4 phút kiểm tra đồng bộ | **Media nhập tay** (ảnh màu đánh số, clip có sẵn 30 fps / 4:3 / có tiếng / ngắn / dài) | Không cần AI. |
| ComfyUI Qwen-Image/Wan2.2, ElevenLabs Flows | Kiểm thử bằng **máy chủ giả lập** (`tools/mock_services.py`) | Đúng giao thức; chưa chạy model thật. |

## 4. Kết quả nghiệm thu

⟪KET_QUA⟫

## 5. Chi phí

⟪CHI_PHI⟫

## 6. Còn thiếu cấu hình / hạn chế

1. **Video AI thật**: cần một trong hai — (a) máy GPU ≥ 24 GB VRAM chạy ComfyUI + Wan2.2 TI2V-5B (workflow có sẵn
   `workflows/comfyui/wan22_ti2v_5b_i2v.json`), hoặc (b) khóa ElevenLabs có quyền **image_video_generation** và đủ credit
   (`[video] provider = "elevenlabs"`). Khi có, chỉ đổi `config.toml`, không phải sửa mã.
2. **Claude API** cho kịch bản tiếng Việt tốt hơn: đặt `ANTHROPIC_API_KEY`, `[script] provider = "anthropic"`.
3. **Vbee**: thiếu `App-Id` (không cần cho MV ở giai đoạn này).
4. Workflow ComfyUI viết theo tên nút/model chuẩn của ComfyUI; nếu máy GPU dùng tên file model khác cần sửa trong JSON
   (hướng dẫn trong README).
5. Mốc lời tự động cho file TXT chỉ là nháp theo âm tiết + phách; cần chạm nhịp để chỉnh bằng tai (đã có công cụ).
6. Chưa làm (theo phạm vi): hát nhép, karaoke từng chữ, video dọc, đăng nhập/phân quyền nhiều người dùng.

## 7. Tệp bàn giao

⟪TEP⟫

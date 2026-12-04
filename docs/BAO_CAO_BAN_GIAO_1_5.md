# Báo cáo bàn giao — BOKIN MV Studio 1.5: app chỉ lên ý tưởng + tạo ảnh

Yêu cầu: *bỏ chức năng nhép miệng, app chỉ dùng để lên ý tưởng, tạo ảnh.*

Phạm vi đã chốt: **dừng ở ảnh + gói bàn giao**.
- **Bỏ** khỏi app:
  - hát nhép;
  - giao / nhận / duyệt / trả sửa clip;
  - xuất MV hoàn chỉnh.
- **Giữ** trong app:
  - gói bàn giao (ảnh đã duyệt + prompt + mốc và nhạc từng cảnh);
  - bộ Premiere dựng bằng ảnh tĩnh;
  - bản xem thử cả bài bằng ảnh tĩnh.

Tài liệu đi kèm:
- hướng dẫn nhân viên: [`HUONG_DAN_NHAN_VIEN.md`](HUONG_DAN_NHAN_VIEN.md);
- vận hành: [`VAN_HANH.md`](VAN_HANH.md), mục 6 (nâng cấp) và mục 10.6;
- hướng dẫn cách làm cũ, khi bật lại: [`HUONG_DAN_NHAN_VIEN_1_4.md`](HUONG_DAN_NHAN_VIEN_1_4.md).

---

## 1. Cách làm

Phần clip / hát nhép **không bị xóa khỏi mã** mà nằm sau một công tắc cấu hình:

```toml
[app]
clip_workflow = false   # mặc định 1.5. true = cách làm 1.4 (hát nhép, giao / nhận / duyệt clip, xuất MV trong app)
```

Lý do:
- **dự án cũ** (đã có clip, lượt giao, đánh giá khẩu hình, chi phí lô) mở được, dữ liệu **giữ nguyên**;
- quản trị **bật lại** cách làm 1.4 không cần cài bản khác;
- không cần chuyển đổi CSDL; quay lui chỉ cần sửa một dòng cấu hình.

---

## 2. Thay đổi

### 2.1 Giao diện
| Chỗ | Trước (1.4) | 1.5 (mặc định) |
|---|---|---|
| Thanh khu vực | 5 khu: … → Giao clip → Xuất MV | **4 khu**: Bài hát → Kịch bản → Duyệt ảnh → **Bàn giao**. Đường dẫn cũ `giao-viec`, `xuat`, `chuyen-dong` mở Bàn giao |
| Khu **Bàn giao** (mới) | — | Trạng thái duyệt, cảnh báo cảnh chưa duyệt / ghi chú chưa sửa; **⤓ Tải gói bàn giao**; **Xuất bộ dựng Premiere (ảnh tĩnh)**; **Xuất bản xem thử (ảnh tĩnh, 720p)** kèm tỷ lệ khung + karaoke; bảng từng cảnh (ảnh, mốc, giây / khung, chỉ dẫn, prompt EN + nút Chép, ⤓ ảnh, ⤓ nhạc); **Chép tất cả prompt**; các bản đã xuất; ngân sách; đo lường |
| Bài hát | Nhóm **Căn stem giọng**, mục **Giọng hát điều khiển môi** | Ẩn. Giữ **Phân tích giọng hát thật / Khớp câu theo giọng thật** để căn mốc câu |
| Cách dựng | "Một ca sĩ hát nhép (mặc định)" | **"Một ca sĩ (mặc định)"** — cảnh biểu diễn, không buộc thấy rõ miệng |
| Tab cảnh "Chuyển động (n)" | Ô **Cảnh hát nhép**, nhập / tải clip, Duyệt hát nhép, khớp thời lượng, các phiên bản clip | Tab **Chỉ dẫn chuyển động**: chủ thể / môi trường / máy quay, giữ ảnh tĩnh, vào / ra cảnh, tải ảnh / nhạc / gói của cảnh |
| Trình phát | Nút **Ảnh tĩnh / Clip đã chọn** | Chỉ ảnh tĩnh |
| Dải cảnh, timeline | Nhãn ♪ hát nhép, ▶ clip, "Đã chọn clip", "↻ cần cập nhật clip" | Ẩn; cảnh hiện theo ảnh đã duyệt |
| Ghi chú Cần sửa | Có nhóm lỗi **Khẩu hình chưa khớp** | Bỏ nhóm này |
| Đo lường | Chờ duyệt clip, tỷ lệ trả sửa, công cụ ngoài, ghi chi phí lô | Giờ làm thật, giờ máy, lượt ảnh, tiền API. Dòng "Không gồm" ghi rõ chi phí làm chuyển động / dựng ngoài app |
| Trang chủ | Loại MV mặc định "Một ca sĩ hát nhép"; việc "cảnh chờ clip", lượt giao | Loại **"Một ca sĩ"**; khi đã duyệt toàn bài: **"Đã duyệt toàn bài — tải gói bàn giao"** |
| Cài đặt dịch vụ | — | Thẻ **Phạm vi app** cho biết đang ở chế độ nào và cách bật lại |

### 2.2 Máy chủ
- Trả **400** và **không tạo tác vụ nào** cho các yêu cầu sau. Lời báo nêu rõ: *"App chỉ dùng để lên ý tưởng và tạo ảnh…"*.
  - **Giao clip**: lượt giao (xem / tạo / sửa / duyệt / trả sửa / hủy), gói lượt, phiếu việc, ghi chi phí lô.
  - **Clip**: tải clip lên, duyệt clip, nhập clip từ Flow chế độ video.
  - **Hát nhép**:
    - tải / kiểm tra / căn stem giọng;
    - kiểm tra và dịch khung hát nhép;
    - tách cảnh ở chỗ nghỉ, cắt theo clip, nối tiếp clip.
  - **Xuất**: xuất MV hoàn chỉnh (`kind = final`). Bản xem thử (`draft`) và bộ Premiere vẫn chạy.
- **Chia đoạn** không còn đánh dấu `lipsync`.
- **Gợi ý cảnh**:
  - nhánh "Một ca sĩ" (AI và mẫu offline) mô tả cảnh biểu diễn, góc máy đa dạng, không có "khẩu hình rõ" / "mouth clearly visible";
  - dự án cũ có loại "Một ca sĩ hát nhép" được gửi cho model là "Một ca sĩ".
- **Gói bàn giao** `<mã>_<tên>_ban_giao.zip`:
  - hướng dẫn riêng *"GÓI BÀN GIAO"*;
  - không có đoạn giọng tách;
  - bỏ các cột `hat_nhep`, `audio_hat_nhep`, `luot`, `nguoi_phu_trach`, `han`, `da_co_clip`;
  - prompt tiếng Anh không còn câu khớp môi.
- **Bộ Premiere**:
  - luôn dựng bằng **ảnh đã duyệt**; dự án 1.4 đã có clip cũng không đưa clip cũ vào;
  - `HUONG_DAN.txt` hướng dẫn thay ảnh bằng clip tự làm, không còn mục hát nhép.
- `/api/settings` trả thêm `clip_workflow`.

### 2.3 Dự án cũ
- Mở bình thường. Clip, lượt giao, đánh giá khẩu hình, chi phí lô vẫn trong CSDL và trong gói `.bokin.zip`, chỉ ẩn trên giao
  diện.
- Loại MV "Một ca sĩ hát nhép" vẫn được nhận là chế độ một ca sĩ.
- Bật lại `clip_workflow = true` thì giao diện và API như 1.4.

---

## 3. Kết quả kiểm tra

### 3.1 Kiểm thử tự động (backend)
- **164 / 164 đạt** (trước 1.5: 153). Bộ kiểm cũ chạy với `clip_workflow = true` trong `conftest.py` để giữ toàn bộ kiểm tra
  của luồng 1.4.
- Thêm `backend/tests/test_images_only.py` (11 bài, chạy với cờ tắt):

| # | Kiểm | Kết quả |
|---|---|---|
| 1 | Mặc định cấu hình là chỉ ý tưởng + ảnh | Đạt |
| 2 | `/api/settings` báo `clip_workflow = false` | Đạt |
| 3 | 15 API giao / nhận / duyệt clip, stem giọng, hát nhép + nhập clip video từ Flow trả 400, **không sinh tác vụ**; tạo ảnh vẫn chạy | Đạt |
| 4 | Xuất `final` bị chặn; `draft` và `premiere` chạy; bộ Premiere không có "hát nhép", không có cột `hat_nhep`, **không có tệp clip .mp4** dù dự án đã có clip duyệt | Đạt |
| 5 | Gói bàn giao: tên `_ban_giao.zip`, hướng dẫn GÓI BÀN GIAO, không `_giong.wav`, không cột hát nhép / lượt, không "lip sync" | Đạt |
| 6 | Chia đoạn không đánh dấu hát nhép | Đạt |
| 7 | Gợi ý cảnh ca sĩ (mẫu offline + prompt AI) không buộc thấy rõ miệng | Đạt |
| 8 | Trang chủ chỉ tới gói bàn giao, không còn việc clip | Đạt |
| 9 | Dự án 1.4 có clip + hát nhép vẫn mở, dữ liệu clip / cờ cũ giữ nguyên | Đạt |
| 10 | Loại MV mới "Một ca sĩ"; tên cũ vẫn là chế độ một ca sĩ; model nhận "Một ca sĩ" | Đạt |
| 11 | Đo lường ghi rõ chi phí ngoài app không theo dõi | Đạt |

### 3.2 Giao diện (Playwright, Chromium)
Môi trường kiểm tra:
- bản sao dữ liệu nghiệm thu 1.4, gồm dự án "Mẹ Ơi Con Về Rồi" 22 cảnh với 20 clip đã duyệt, cảnh hát nhép, lượt giao và
  chi phí lô;
- chạy với cấu hình mặc định 1.5.

Kết quả: **31 / 31 điểm kiểm đạt**, không có lỗi console. Các nhóm điểm kiểm:
- 4 khu vực; đường dẫn cũ mở Bàn giao; loại MV của dự án cũ hiện "Một ca sĩ";
- không còn công cụ stem, nút clip, nhóm lỗi khẩu hình;
- tải được gói bàn giao;
- bấm xuất bộ Premiere → bộ dựng bằng ảnh (`.png`), không có clip cũ;
- không tràn ngang ở 1366×768, 1536×864, 1920×1080;
- API giao clip / xuất MV hoàn chỉnh bị chặn.

Kết quả JSON và ảnh màn hình: [`nghiem_thu/man_hinh/v15/`](nghiem_thu/man_hinh/v15/).

| Ảnh | Nội dung |
|---|---|
| `01_cai_dat_pham_vi.jpg` | Thẻ Phạm vi app |
| `02_bai_hat.jpg` | Khu Bài hát, chế độ "Một ca sĩ" |
| `03_kich_ban_chi_dan_chuyen_dong.jpg` | Tab Chỉ dẫn chuyển động |
| `04_duyet_can_sua.jpg` | Ghi chú Cần sửa không còn nhóm Khẩu hình |
| `05_ban_giao_1366/1536/1920.jpg` | Khu Bàn giao ở ba cỡ màn hình |
| `06_ban_giao_da_xuat_premiere.jpg` | Sau khi xuất bộ Premiere; ngân sách và đo lường |

Kiểm tra ngược: cùng bản sao với `clip_workflow = true` cho kết quả như 1.4:
- giao diện hiện lại 5 khu (Giao việc & nhận clip, Kiểm tra & xuất MV có nút Xuất bản chính, công cụ stem giọng);
- API lượt giao trả 200;
- không có lỗi console.

### 3.3 Thật / giả lập / còn chờ
| Hạng mục | Trạng thái |
|---|---|
| Giao diện 1.5, chặn API, gói bàn giao, bộ Premiere ảnh tĩnh, bản xem thử, mở dự án 1.4 | **Thật** (dịch vụ ảnh offline, không tốn phí) |
| Mở bộ Premiere ảnh tĩnh trên Windows + thay ảnh bằng clip tự làm | **Còn chờ** — cần một người dựng thử trên máy có Premiere |
| Dịch vụ tạo ảnh trả phí | **Còn chờ**, như báo cáo 1.4. Khóa ElevenLabs hiện trả 401 (thiếu quyền); lần này không gọi dịch vụ trả phí nào |

Lưu ý: chỉ dẫn chuyển động đã lưu trong dự án cũ vẫn có thể còn chữ "khẩu hình rõ" do người dựng hoặc mẫu cũ ghi. App không
tự sửa nội dung người dùng đã ghi; người dựng sửa ở tab **Chỉ dẫn chuyển động** nếu cần.

---

## 4. Lệnh

```bash
# chạy kiểm thử
cd backend && .venv/bin/python -m pytest -q
# kiểm tra giao diện trên bản sao dữ liệu (tắt đăng nhập; bấm xuất bộ Premiere một lần)
node tools/nghiem_thu_15_giao_dien.js http://127.0.0.1:8051 pj_xxx <thư mục ảnh> ket_qua.json
# build lại giao diện (chỉ khi sửa frontend; dist đã build sẵn trong repo)
cd frontend && npx tsc -b && npx vite build
```
Nâng cấp, sao lưu, quay lui: [`VAN_HANH.md`](VAN_HANH.md) mục 5 và 6.

---

## 5. Tệp chính
| Tệp | Nội dung |
|---|---|
| `backend/bokin/config.py`, `config.example.toml` | `[app] clip_workflow` (mặc định `false`) |
| `backend/bokin/main.py`, `service.py`, `flow_routes.py` | Chặn API luồng clip / hát nhép / xuất MV hoàn chỉnh; loại MV "Một ca sĩ"; bộ Premiere chỉ dùng ảnh |
| `backend/bokin/flow_pack.py`, `assignments.py`, `render.py` | Gói bàn giao, prompt không khớp môi, hướng dẫn Premiere ảnh tĩnh |
| `backend/bokin/prompts.py`, `providers/script_template.py` | Gợi ý cảnh "Một ca sĩ" không buộc thấy miệng |
| `backend/bokin/inbox.py`, `ops.py` | Việc "tải gói bàn giao"; đo lường chỉ phần trong app |
| `frontend/src/steps/StepHandoff.tsx` | Khu Bàn giao |
| `frontend/src/pages/ProjectPage.tsx`, `project.tsx` | 4 / 5 khu theo cấu hình, `clipOn()` |
| `frontend/src/editor/SceneMotion.tsx` (`MotionNotes`), `Inspector.tsx` | Tab Chỉ dẫn chuyển động |
| `backend/tests/test_images_only.py`, `tools/nghiem_thu_15_giao_dien.js` | Kiểm thử 1.5 |
| `docs/HUONG_DAN_NHAN_VIEN.md` (mới), `docs/HUONG_DAN_NHAN_VIEN_1_4.md` (bản cũ) | Hướng dẫn nhân viên |

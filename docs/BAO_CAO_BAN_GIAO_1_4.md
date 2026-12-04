# Báo cáo bàn giao — BOKIN MV Studio 1.4

Ngày 04/12/2026 · Nhánh `claude/bokin-mv-studio-v50vtl` · Repo `vhung-spec/bokin-mv-music`
Báo cáo các bản trước (1.0 → 1.3): [`BAO_CAO_BAN_GIAO.md`](BAO_CAO_BAN_GIAO.md). Hướng dẫn thao tác cho nhân viên:
[`HUONG_DAN_NHAN_VIEN_1_4.md`](HUONG_DAN_NHAN_VIEN_1_4.md). Vận hành máy chủ: [`VAN_HANH.md`](VAN_HANH.md) (mục 5, 6, 10.5).

## 1. Tóm tắt

- Bản 1.4 nâng cấp từ 1.3, **dùng lại cùng stack** (React/TS + FastAPI + SQLite + FFmpeg, worker tiến trình riêng).
  Mục tiêu: MV bolero 16:9, **một ca sĩ hát nhép**, dùng bằng Chrome/Edge trên Windows qua LAN, nhân viên tự làm clip
  bằng công cụ ngoài.
- Dự án tạo bằng 1.3 mở được ngay, **không cần lệnh chuyển đổi**. CSDL chỉ được thêm bảng / cột, ID cảnh, lịch sử phiên bản,
  khóa chống gửi trùng, "Chờ đối soát" và gói `.bokin.zip` giữ nguyên. Tạo video bằng AI trong app vẫn **tắt** mặc định.
- **Nghiệm thu trên bản sao lưu dữ liệu 1.3** của dự án "Mẹ Ơi Con Về Rồi" (145,4 s, 22 cảnh):
  - kịch bản API: **5/5 trường hợp đạt, 50/50 điểm kiểm**;
  - giao diện trên Chromium: **22/22 điểm kiểm đạt**, không có lỗi JavaScript.
- Kiểm thử tự động: 1.3 có **124** bài, 1.4 có **153** bài, tất cả đều đạt (mục 6).
- **Chưa chạy thật** (mục 7):
  - dịch vụ ảnh trả phí: khóa ElevenLabs bị từ chối 401 vì thiếu quyền, và chưa có khóa OpenAI / Gemini;
  - một lượt clip thật làm bằng công cụ ngoài (Kling / Flow…);
  - mở bộ Premiere trên Windows.
  Những phần này đều đã dùng giả lập và được ghi rõ là giả lập.

## 2. Thay đổi trong bản 1.4

| Đợt | Nội dung |
|---|---|
| **1 — 5 khu vực + duyệt toàn bài** | Mỗi dự án chia thành **Bài hát → Kịch bản → Duyệt ảnh → Giao clip → Xuất MV**. Đường dẫn cũ vẫn mở đúng chỗ. Trang chủ mở thẳng việc đang chờ. Người duyệt nghe cả bài và bấm **⚑ Cần sửa** đúng lúc đang nghe. Ghi chú được gắn với cảnh, ảnh, mốc thời gian và **nhóm lỗi** (trang phục, lặp góc, điểm cắt, khẩu hình…). Người dựng bấm **Sửa cảnh này** để về đúng mốc. Quyết định duyệt được gắn với phiên bản ảnh và điểm cắt; cảnh nào đổi sau khi duyệt sẽ bị đánh dấu. |
| **2 — giao cảnh, nhận clip, trả sửa** | Bảng giao việc hiện ảnh, mã, loại, người phụ trách, hạn, trạng thái công việc và **trạng thái nguồn** tách riêng. Có bộ lọc Việc của tôi / Chờ duyệt / Cần sửa / Nguồn đổi sau khi giao. **Mỗi lượt giao lưu lại nguồn lúc giao** (ảnh, mốc + khung, hát nhép). Clip nộp từ gói cũ vẫn gắn đúng lượt cũ. Nếu nguồn đã đổi, người duyệt phải xác nhận "Vẫn duyệt". Hai người duyệt cùng lúc thì người sau nhận **xung đột 409**, kèm thông tin ai đã làm gì. **Trả sửa** ghi lý do, ghi chú và mốc, rồi tự mở lượt mới cho cùng người, với mã `take02`, mốc mới và mục TRẢ SỬA trong phiếu việc / `prompts.txt`. Ngoài ra: phiếu việc, prompt tiếng Anh (dịch lại / sửa tay), preset công cụ. Cảnh hát được nghe **lặp ở 1×** (cả cảnh, đầu câu, cuối câu, chữ ngân, qua điểm nối). **Clip hát ngắn** thì có vạch phần thiếu và báo số giây đang hát bị thiếu. |
| **Kịch bản & ảnh** | **Bộ ảnh chuẩn ca sĩ**: ảnh chính diện và ảnh 3/4 được gửi đầu tiên, kèm trang phục theo từng đoạn và bối cảnh nền. Ca sĩ chỉ được gắn vào cảnh có ca sĩ. **Thử 3 cảnh đại diện** (phiên khúc, điệp khúc, nhạc dạo) trước khi tạo cả loạt. **Diễn biến cảm xúc** được làm trước phương án cảnh. Mỗi phương án ghi mục đích, hành động nhìn thấy được, cách nối với cảnh trước và quan hệ với lời; app cảnh báo khi các phương án gần giống nhau. |
| **3 — đo lường** | Thẻ **Đo lường sản xuất** (khu Xuất MV), lấy dữ liệu từ `GET /api/projects/{pid}/ops`, gồm ba nhóm. **Thời gian:** giờ làm thật của từng người, giờ máy, thời gian làm clip, thời gian chờ duyệt. **Lượt:** số ảnh trên mỗi cảnh đã duyệt, tỷ lệ và lý do trả sửa, cảnh phải làm lại sau khi giao. **Chi phí:** chia 3 nhóm không cộng lẫn: *tiền API trong app*, *công cụ ngoài ghi theo lô*, *clip chưa ghi chi phí*. Credit chỉ quy ra tiền khi có đơn giá. **Chi phí mỗi phút MV** ghi rõ gồm và không gồm những gì. Hộp thoại **Ghi chi phí lô** chống ghi trùng: khóa lô là mã hóa đơn, nếu không có thì là băm nội dung tệp. |
| **Quản trị** | `python -m bokin.admin_cli` trên máy chủ: xem danh sách, tạo tài khoản, đặt lại mật khẩu, khóa / mở khóa. |
| **Nghiệm thu** | `tools/project_fingerprint.py` (dấu vân tay dự án trước và sau), `tools/nghiem_thu_14.py` (5 trường hợp, API), `tools/nghiem_thu_14_giao_dien.js` (Playwright). Các công cụ này **không** nằm trong luồng sản xuất. |

## 3. Cách nghiệm thu

| Mục | Giá trị |
|---|---|
| Dữ liệu | Bản sao lưu `bokin_20261204-145401.tar.gz` của dữ liệu thí điểm. `BACKUP_INFO.json` ghi commit **c571c3f (bản 1.3)**. CSDL theo **lược đồ 1.3**: 13 bảng, chưa có `assignments` / `cost_entries`, `integrity_check = ok`. |
| Khôi phục | Dùng `scripts/restore.sh … --target <thư mục riêng>`. Lần đầu script **từ chối** vì app thử còn chạy trên thư mục đó; đây là cơ chế bảo vệ đúng thiết kế. Tắt app rồi chạy lại thì khôi phục xong; dữ liệu cũ được giữ ở `*.before-restore-*`. |
| Trước khi mở | Lấy dấu vân tay của dự án `pj_edd1499934`: ID cảnh, mốc + khung, ảnh / clip đang chọn, lịch sử phiên bản, nhạc. |
| App 1.4 | Web và worker chạy hai tiến trình riêng trên bản sao, **bật đăng nhập**. Tài khoản: `thi_diem` (quản trị), `lan` (làm clip), `duyet1` và `duyet2` (người duyệt). Mật khẩu chỉ nằm trong biến môi trường, không ghi vào kết quả. |
| Thời gian | Kịch bản API chạy 15:51 → 16:00 (UTC, 04/12/2026), sau đó chạy giao diện. |
| Kết quả gốc | [`nghiem_thu/nghiem_thu_14.json`](nghiem_thu/nghiem_thu_14.json) và [`nghiem_thu/man_hinh/v14/ket_qua_giao_dien.json`](nghiem_thu/man_hinh/v14/ket_qua_giao_dien.json). Phần giả lập được ghi trong mục `gia_lap` của từng trường hợp. |

## 4. Kết quả theo 7 yêu cầu nghiệm thu

| # | Yêu cầu | Kết quả | Thật / giả lập |
|---|---|---|---|
| 1 | Bản sao "Mẹ Ơi Con Về Rồi" (145 s, 22 cảnh): mở, sửa, đóng gói, mở lại | **Đạt** — TH1 11/11 | Thật |
| 2 | Sai trang phục, 2 cảnh lặp góc, điểm cắt xấu → sửa theo ghi chú, về đúng mốc; cỡ màn hình Windows | **Đạt** — TH2 6/6 + giao diện | Ảnh sửa tạo bằng dịch vụ `sketch` |
| 3 | Giao cảnh hát V1 → đổi V2 / dời cắt → nhận clip gói cũ → 2 người duyệt → trả sửa tại mốc → lượt mới | **Đạt** — TH3 16/16 | Clip nhân viên tạo bằng ffmpeg |
| 4 | Clip hát ngắn → cảnh báo phần thiếu ở 1×; xuất 1080p24, 720p, dọc, vuông, phụ đề / karaoke, Premiere | **Đạt** — TH4 12/12 + giao diện | Xuất thật; chưa mở Premiere trên Windows |
| 5 | Kiểm thử trước / sau, chống hồi quy; ngắt tác vụ trả phí, không gửi trùng | **Đạt** — mục 6; TH5 5/5 | TH5 dùng dịch vụ giả lập |
| 6 | Dịch vụ ảnh trả phí, lượt clip ngoài, Premiere trên Windows: tách thật / giả lập | Ghi rõ ở mục 7 | **Còn chờ** |
| 7 | Bàn giao: lệnh chạy / cập nhật, sao lưu / khôi phục, ảnh màn hình, kết quả từng trường hợp, hướng dẫn nhân viên | Tài liệu này, `HUONG_DAN_NHAN_VIEN.md`, `VAN_HANH.md` | — |

### TH1 — Mở bản sao 1.3 bằng 1.4, sửa, đóng gói, mở lại (11/11)

- Dấu vân tay **trước và sau khi mở bằng 1.4 giống hệt nhau**: ID cảnh, khung cắt, ảnh / clip đang chọn, lịch sử, nhạc.
- Cả 4 khu vực mới (Duyệt, Giao clip, Kiểm tra xuất, Đo lường) mở được trên dự án cũ.
- Cả **22 cảnh** đã có clip từ 1.3 đều hiện **"Đã có clip (trước 1.4)"**. App không tự tạo lượt giao giả cho các cảnh này.
- Sửa mục đích cảnh thì lưu ngay. Đóng gói ra `.bokin.zip` **31,8 MB**, xóa dự án, rồi mở lại gói: **cùng ID dự án**, dấu
  vân tay vẫn giống, nội dung vừa sửa còn nguyên.
- Nhật ký thao tác ở lại máy chủ, không đi theo gói: 132 dòng trước khi đóng gói, 133 dòng sau khi mở lại.

### TH2 — Duyệt toàn bài, sửa theo ghi chú (6/6)

- `duyet1` ghi 4 ghi chú **Cần sửa** tại mốc đang nghe, rồi chọn quyết định "Cần sửa":
  - trang phục sai ("phải áo dài trắng");
  - 2 cảnh lặp góc;
  - một điểm cắt giữa chữ.

  Cả 4 ghi chú đúng mốc (±0,01 s) và đúng cảnh.
- Người dựng xử lý:
  - tạo lại ảnh: ra phiên bản mới v2, ảnh v1 vẫn nằm trong lịch sử;
  - dời điểm cắt: cảnh sau bắt đầu đúng chỗ cảnh trước kết thúc (93,246 s);
  - đóng từng ghi chú kèm lời đáp.
- `duyet2` (người duyệt thứ hai) duyệt lại: trạng thái `approved`.
- Giao diện, kiểm ở 1366×768:
  - ghi chú lưu đúng mốc đang nghe (lệch dưới 0,35 s, tính cả độ trễ bấm), đúng cảnh, nhóm "Lặp góc";
  - bấm **Sửa cảnh này** thì trình phát về **đúng mốc ghi chú, lệch dưới 0,1 s**.

### TH3 — Giao, đổi nguồn, nhận clip gói cũ, hai người duyệt, trả sửa, lượt mới (16/16)

- Giao 2 cảnh hát cho `lan` (lượt 1). Nhân viên thấy cả hai cảnh ở *Việc của tôi*.
- Gói lượt 1 có: ảnh khung đầu, đoạn nhạc đúng mốc, phiếu việc, prompt tiếng Anh, mã lượt.
- Sau khi giao, nguồn của cả hai cảnh bị đổi:
  - cảnh A: ảnh duyệt đổi **v1 → v2**;
  - cảnh B: dời cắt, khung **450–612 → 450–600**.

  Bảng giao việc báo **"Nguồn đổi sau khi giao"** cho cả 2 cảnh, kèm nội dung thay đổi.
- Nhập clip làm từ **gói cũ**:
  - mỗi clip gắn đúng lượt 1, app không tạo lượt lạ;
  - clip của cảnh A gắn với **ảnh v1** (nguồn lúc giao), không phải v2;
  - duyệt mà không xác nhận "Vẫn duyệt" thì bị từ chối (400).
- Hai người duyệt bấm cùng một lượt: người trước nhận **200**, người sau nhận **409**. Thông báo xung đột ghi: *"Lượt
  MV001_C02_imgV01_take01 vừa được Duyệt 1 duyệt lúc … — trạng thái hiện là "Đã duyệt". Đã tải lại…"*.
- Trả sửa cảnh B với lý do "Khẩu hình lệch", ghi chú "Môi lệch ở chữ thứ hai", tại **19,94 s**. App tự mở **lượt 2** cho
  cùng người:
  - phiếu việc và `prompts.txt` của lượt 2 có mục **TRẢ SỬA** (lý do, ghi chú, mốc);
  - gói lượt 2 dùng **mốc mới** sau khi dời cắt (24,996 s) và mã **`MV001_C03_imgV01_take02`**.
- Nộp lại vào lượt 2 rồi duyệt:
  - lịch sử lượt: lượt 1 trả sửa → lượt 2 duyệt;
  - clip được duyệt trở thành clip đang dùng của cảnh.
- Giao diện: tab **Các lượt** hiện lượt 1 "Đã trả sửa" và lượt 2 "Đã duyệt".

### TH4 — Clip hát ngắn và các kiểu xuất (12/12)

- Clip hát ngắn hơn cảnh: app báo thiếu **3,208 s** (29,788 → 32,996), trong đó **2,412 s đang hát**, và gợi ý trả sửa
  "Clip thiếu đoạn hát".
- Giao diện ở 1366×768:
  - vạch đỏ phần thiếu và nút Duyệt / Trả sửa đều **nằm trong màn hình, không phải cuộn**;
  - **Cả cảnh** phát lặp ở `playbackRate = 1`, nằm trong khoảng của cảnh.
- Kết quả xuất, đo bằng ffprobe (bài dài 145,4 s):

| Bản xuất | Mã hóa | Khung hình | fps | Âm thanh | Thời lượng | Thời gian xuất |
|---|---|---|---|---|---|---|
| MV 1080p24 + karaoke (+ `.srt` YouTube, `.ass` karaoke) | H.264 yuv420p | 1920×1080 | 24 | AAC 48 kHz | 145,417 s | 115,1 s |
| Nháp 720p | H.264 yuv420p | 1280×720 | 24 | AAC 48 kHz | 145,417 s | 23,3 s |
| Dọc 9:16 | H.264 yuv420p | 1080×1920 | 24 | AAC 48 kHz | 145,417 s | 62,4 s |
| Vuông 1:1 | H.264 yuv420p | 1080×1080 | 24 | AAC 48 kHz | 145,417 s | 39,6 s |
| Bộ Premiere `.zip` (53 tệp) | XML timeline + `.srt` + media `.mp4` + script `NOI_LAI_MEDIA` | — | — | — | — | — |

- Trước khi xuất, bước kiểm tra báo **2 cảnh còn ảnh tĩnh tạm**. Người dùng xác nhận thì mới xuất được; app không tự lấp ảnh
  tạm vào.

### TH5 — Ngắt worker giữa tác vụ trả phí, không gửi trùng (5/5, dịch vụ giả lập)

- Cách chạy:
  - kịch bản tự bật worker và gửi yêu cầu tạo ảnh (khóa `k0`);
  - khi tác vụ đã có **mã việc của dịch vụ** (`running`), kịch bản **giết worker bằng SIGKILL**;
  - sau đó bật lại worker.
- Kết quả:
  - tác vụ chạy tiếp và hoàn tất ("Đã tạo ảnh v5");
  - dịch vụ chỉ nhận **đúng 1** yêu cầu tạo ảnh;
  - bấm lại với cùng khóa `k0` thì app trả về tác vụ cũ, không tạo tác vụ mới;
  - tiền ước tính tăng đúng một lần: 0,12 → 0,16 USD, với giá giả lập 0,04 USD/ảnh.
- **Lịch sử chạy (ghi trung thực):** kịch bản phải chạy 3 lần mới đạt. Hai lần đầu sai là **do lỗi của kịch bản**, không
  phải của app:
  1. Lần 1: kịch bản gửi lại khóa con `k0:0` (khóa app tự ghép cho từng ảnh) thay vì khóa gốc `k0`. App coi đó là một
     yêu cầu mới, đúng thiết kế, nên tạo thêm tác vụ và cộng thêm tiền. Đã sửa kịch bản để dùng lại khóa gốc.
  2. Lần 2: kịch bản đếm được 2 yêu cầu. Nguyên nhân là tác vụ thừa từ lần 1 vẫn còn trong hàng đợi. Kiểm tra CSDL thấy
     3 tác vụ ứng với 3 yêu cầu, **mỗi tác vụ đúng 1 yêu cầu**. Đã sửa kịch bản để dọn các tác vụ ElevenLabs đang chờ trước
     khi đếm.
  3. Lần 3: đạt 5/5.

### Giao diện — 22/22 (`tools/nghiem_thu_14_giao_dien.js`, Chromium)

| Nhóm | Điểm kiểm |
|---|---|
| Đăng nhập | Đăng nhập bằng form (người duyệt) |
| Duyệt toàn bài | Chọn cảnh trên dải cảnh, bấm lời để nhảy mốc · lưu Cần sửa đúng mốc, cảnh, nhóm lỗi · người dựng thấy ghi chú trong danh sách · **Sửa cảnh này** về đúng mốc ±0,1 s |
| Giao clip | Vạch phần thiếu và cảnh báo đang hát · 1366×768: cảnh báo và nút Duyệt / Trả sửa nằm trong màn hình · nghe lặp cả cảnh ở 1× · xem các lượt: lượt 1 trả sửa, lượt 2 duyệt |
| Cỡ màn hình Windows | **1366×768, 1536×864, 1920×1080** × 4 khu vực (Duyệt, Kịch bản, Giao clip, Xuất): **không tràn ngang** (12 điểm) |
| Ổn định | Không có lỗi JavaScript trên mọi trang đã mở |

## 5. Lỗi phát hiện trong lúc nghiệm thu và đã sửa

| Lỗi | Sửa |
|---|---|
| Phiếu việc của lượt đang mở sau khi trả sửa (`GET …/ticket`) **thiếu mục TRẢ SỬA**. Gói tải về thì có, nhưng xem trên màn hình thì không. | `assignments.scene_ticket` lấy mục trả sửa từ lượt đang mở. Đã thêm kiểm tra hồi quy trong `test_assignments.py`. |
| Ở **1366×768**, cảnh báo phần thiếu và nút Duyệt / Trả sửa của bảng duyệt clip nằm dưới màn hình, phải cuộn mới thấy. Người duyệt dễ bỏ sót cảnh báo. | Đưa cảnh báo lên trên trình phát, cho thanh nút dính đáy bảng, giới hạn trình phát cao tối đa 30 % màn hình. Đã thêm điểm kiểm "nằm trong màn hình" vào kịch bản giao diện. |
| Kịch bản TH5 dùng sai khóa và đếm lẫn tác vụ thừa. | Đã sửa kịch bản (mục TH5). App không phải sửa gì. |
| Lần chạy toàn bộ cuối: bài mới `test_admin_cli` để lại tài khoản trong CSDL thử dùng chung, nên bài cũ `test_phase3::test_auth_roles_comments_audit` (kiểm thử đăng nhập lần đầu, cần CSDL chưa có tài khoản) **thất bại** khi chạy sau nó. | Lỗi nằm ở bài kiểm thử, không phải ở app. `test_admin_cli` nay tự xóa các tài khoản nó tạo. Đã chạy lại toàn bộ (mục 6). |

## 6. Kiểm thử tự động

| | Bản 1.3 (commit c571c3f) | Bản 1.4 |
|---|---|---|
| Số bài | 124 | **153** |
| Kết quả | 124/124 đạt (chạy lại ngày 04/12/2026 trên mã 1.3, 5 phút 40 giây) | **153/153 đạt** (6 phút 10 giây) |

Bài mới của 1.4:

| Tệp | Kiểm tra |
|---|---|
| `test_full_review.py` (7) | Duyệt toàn bài, ghi chú Cần sửa gắn cảnh / ảnh / mốc, cảnh đổi sau khi duyệt, ảnh tĩnh tạm khi xuất, việc đang chờ, gói giữ ghi chú, **mở CSDL theo lược đồ 1.3 thật** |
| `test_assignments.py` (12) | Lượt giao + nguồn lúc giao + gói, clip gói cũ sau khi đổi V2 / dời cắt, xung đột 409, trả sửa → lượt mới + phiếu việc lượt sửa, tên tệp sai, clip hát ngắn, lỗi dịch, preset, clip có từ trước 1.4, quyền người duyệt, nâng CSDL 1.3 |
| `test_look.py` (4) | Bộ ảnh chuẩn ca sĩ + trang phục, thử 3 cảnh, diễn biến cảm xúc + trường phương án, cảnh báo phương án giống nhau |
| `test_ops.py` (5) | Tỷ lệ trả sửa, thời gian chờ, ảnh / cảnh duyệt, làm lại sau khi giao; chi phí lô không cộng hai lần (cả khi nhập lại tệp hoặc trùng mã hóa đơn); đơn giá credit; chi phí đi theo gói |
| `test_admin_cli.py` (1) | Tạo, đặt lại mật khẩu, khóa / mở khóa tài khoản |

Toàn bộ 124 bài cũ vẫn chạy trong bộ 1.4 để chống hồi quy.

Chạy lại: `cd backend && .venv/bin/python -m pytest -q`, mất khoảng 6 phút.

## 7. Đã chạy thật / mới giả lập / còn chờ

| Phần | Trạng thái | Chi tiết |
|---|---|---|
| App 1.4 (web + worker riêng, đăng nhập, SQLite), mở dữ liệu 1.3, gói `.bokin.zip`, sao lưu / khôi phục | **Thật** | Trên bản sao lưu dữ liệu 1.3 |
| Xuất MP4 (FFmpeg) và đo bằng ffprobe, bộ Premiere `.zip` | **Thật** | Mục TH4 |
| Giao diện | **Thật trên Chromium / Linux** ở cỡ màn hình Windows | Chưa chạy trên Chrome / Edge của máy Windows thật. Font hệ thống có thể khác chút ít. |
| Clip nhân viên nộp về | **Giả lập** | Tạo bằng ffmpeg từ ảnh khung đầu + đoạn nhạc trong gói, đặt đúng tên mã lượt, ghi công cụ "kling" |
| Ảnh sửa trong TH2, TH3 | **Giả lập** | Dịch vụ `sketch` (thẻ phác thảo, không tốn tiền). Luồng phiên bản / duyệt giống hệt dịch vụ AI. |
| Dịch vụ ảnh trả phí trong TH5 | **Giả lập** | `tools/mock_services.py` cổng 8199, cùng giao thức ElevenLabs Flows, giá giả lập 0,04 USD/ảnh |
| **Dịch vụ ảnh trả phí thật** | **Bị chặn** | Khóa ElevenLabs trả **401 (thiếu quyền tạo ảnh)**. Chưa có `OPENAI_API_KEY` / `GEMINI_API_KEY` trên máy chủ thử. Theo yêu cầu, app chỉ đọc khóa từ biến môi trường và không dùng dịch vụ ngoài ngân sách đã cấp. |
| **Lượt clip làm bằng công cụ ngoài thật** | **Còn chờ** | Cần một nhân viên làm 1–2 clip hát nhép bằng Kling / Flow / Hedra từ gói lượt rồi nhập về (theo `HUONG_DAN_NHAN_VIEN_1_4.md`). Chỉ phần này mới đánh giá được chất lượng khẩu hình thật. |
| **Mở bộ Premiere trên Windows** | **Còn chờ** | Máy chủ thử là Linux, không có Premiere. Trên máy Windows: giải nén → chạy `NOI_LAI_MEDIA` → nhập XML → kiểm timeline 24 fps, thứ tự cảnh, phụ đề `.srt`. |

**Để chạy thật phần còn chờ:**
1. **Dịch vụ ảnh:** cấp quyền tạo ảnh cho khóa ElevenLabs, hoặc đặt `OPENAI_API_KEY` / `GEMINI_API_KEY` trong biến môi
   trường của dịch vụ.
   - Tạo 1 ảnh trong một dự án thử, kiểm tra hàng đợi tác vụ và thẻ Đo lường (tiền API).
   - Mã chống gửi trùng là mã đã kiểm ở TH5.
2. **Lượt clip ngoài:** giao 1–2 cảnh hát cho nhân viên → tải gói → làm clip → **Nhập clip nộp về** → duyệt / trả sửa →
   ghi chi phí lô bằng số credit thật.
3. **Premiere trên Windows:** xuất bộ Premiere từ app trên LAN và mở theo `HUONG_DAN.txt` trong gói.

## 8. Số liệu đo lường của dự án nghiệm thu

Lấy từ thẻ **Đo lường sản xuất**. Đây là số của một lần chạy tự động, **không phải năng suất thật**; chỉ dùng để thấy báo
cáo hoạt động.

| Chỉ số | Giá trị |
|---|---|
| Giờ máy (tác vụ chạy, không tính xếp hàng) | 0,338 h: ảnh 0,223 h · xuất 0,091 h · khác 0,025 h |
| Ảnh tạo / cảnh đã duyệt ảnh | 29 / 22, tức **1,32 ảnh mỗi cảnh**; 19 cảnh duyệt ngay ảnh đầu |
| Lượt giao / clip nộp / trả sửa | 5 / 4 / 2, **tỷ lệ trả sửa 50 %**: "Khẩu hình lệch" 1, "Clip thiếu đoạn hát" 1 |
| Cảnh làm lại sau khi giao | 2 (một cảnh 2 lượt do đổi ảnh / điểm cắt; một cảnh nộp khi nguồn đã đổi) |
| Tiền API trong app | 0,16 USD (giả lập) |
| Công cụ ngoài | Chưa ghi lô nào, nên app báo **4 clip chưa ghi chi phí** và không tự đoán ra tiền |

## 9. Chạy, cập nhật, sao lưu / khôi phục

```bash
# Chạy (Linux): web + worker
bash scripts/install.sh && bash scripts/start.sh          # Windows: scripts\install.bat rồi scripts\start.bat
# Cập nhật lên 1.4 (đã cài bằng systemd) — chi tiết VAN_HANH.md mục 6
sudo -u bokin bash scripts/backup.sh && sudo systemctl stop bokin-mv-studio bokin-mv-worker
sudo -u bokin git pull && sudo -u bokin backend/.venv/bin/pip install -r backend/requirements.txt -q
sudo systemctl start bokin-mv-studio bokin-mv-worker
# Sao lưu / khôi phục — VAN_HANH.md mục 5
bash scripts/backup.sh                                     # Windows: scripts\backup.ps1
bash scripts/restore.sh backups/bokin_<ngày>.tar.gz        # tắt app trước; dữ liệu cũ giữ ở *.before-restore-*
# Tài khoản (quên mật khẩu quản trị, khóa người nghỉ) — VAN_HANH.md mục 10.5
cd backend && .venv/bin/python -m bokin.admin_cli dat-lai-mat-khau <tài khoản>
```

- **Lên 1.4 từ 1.3:** không cần bước chuyển đổi. CSDL tự thêm các bảng `assignments`, `tool_presets`, `cost_entries`.
  Mục `[pricing.credit_unit_price]` trong `config.example.toml` là tùy chọn.
- **Nên nghiệm thu trên bản sao trước khi nâng cấp máy thật.** Các bước ở `VAN_HANH.md` mục 10.5: khôi phục vào thư mục
  khác → lấy dấu vân tay → chạy `tools/nghiem_thu_14.py` → chạy `tools/nghiem_thu_14_giao_dien.js`.
- **Quay lui về 1.3:** tắt app → `git checkout c571c3f` → **khôi phục bản sao lưu đã tạo trước khi nâng cấp**. Chưa thử cho
  bản 1.3 mở CSDL đã được 1.4 thêm bảng, nên hãy dùng bản sao lưu.

## 10. Ảnh màn hình (`docs/nghiem_thu/man_hinh/v14/`)

| Tệp | Nội dung |
|---|---|
| `dang_nhap.jpg` | Form đăng nhập |
| `duyet_can_sua_ghi.jpg` | Người duyệt ghi Cần sửa tại mốc, chọn nhóm "Lặp góc" |
| `duyet_danh_sach_can_sua.jpg` | Danh sách Cần sửa phía người dựng |
| `duyet_sua_tu_ghi_chu.jpg` | Bấm **Sửa cảnh này**, trình phát về đúng mốc |
| `gv_thieu_doan.jpg` | Clip hát ngắn: vạch đỏ phần thiếu, cảnh báo, nút Duyệt / Trả sửa trong màn hình 1366×768 |
| `gv_nghe_lap_1x.jpg` | Nghe lặp cả cảnh ở 1× |
| `gv_cac_luot.jpg` | Các lượt của một cảnh: lượt 1 trả sửa (lý do, mốc), lượt 2 duyệt |
| `kich_thuoc_{1366,1536,1920}_{duyet,kich_ban,giao_clip,xuat}.jpg` | 4 khu vực ở 3 cỡ màn hình Windows hay gặp |

## 11. Tệp bàn giao bản 1.4

| Tệp | Nội dung |
|---|---|
| `docs/BAO_CAO_BAN_GIAO_1_4.md` | Báo cáo này |
| `docs/HUONG_DAN_NHAN_VIEN_1_4.md` | Hướng dẫn cho người duyệt, người dựng, người làm clip, quản trị |
| `docs/VAN_HANH.md` | Mục 6 (lên 1.4 từ 1.3, khởi động lại worker), mục 10.5 (tài khoản, đơn giá credit, nghiệm thu trên bản sao) |
| `docs/nghiem_thu/nghiem_thu_14.json` | Kết quả 5 trường hợp API, thông số xuất, số liệu đo lường |
| `docs/nghiem_thu/man_hinh/v14/` | Ảnh màn hình và `ket_qua_giao_dien.json` |
| `tools/nghiem_thu_14.py`, `tools/nghiem_thu_14_giao_dien.js`, `tools/project_fingerprint.py` | Công cụ nghiệm thu, chạy lại được trên bản sao |
| `backend/bokin/review.py`, `assignments.py`, `ops.py`, `admin_cli.py` | Mô-đun mới của 1.4 |

## 12. Việc tiếp theo đề xuất

1. Chạy thật 3 phần còn chờ ở mục 7, theo thứ tự: lượt clip ngoài → Premiere trên Windows → dịch vụ ảnh trả phí.
2. Điền `[pricing.credit_unit_price]` (giá một credit Flow / Kling…) để thẻ Đo lường quy được credit ra tiền.
3. Sau 2–3 MV thật, xem lại tỷ lệ trả sửa theo lý do để điều chỉnh preset công cụ và chỉ dẫn trong phiếu việc.

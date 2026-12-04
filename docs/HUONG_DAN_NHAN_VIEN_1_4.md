# Hướng dẫn nhân viên — BOKIN MV Studio 1.4 (cách làm có giao / nhận clip)

> Từ bản 1.5 app mặc định **chỉ lên ý tưởng và tạo ảnh** — xem [`HUONG_DAN_NHAN_VIEN.md`](HUONG_DAN_NHAN_VIEN.md).
> Hướng dẫn này chỉ dùng khi quản trị bật lại cách làm cũ bằng `[app] clip_workflow = true` (`docs/VAN_HANH.md` mục 10.6).

Mở app bằng Chrome hoặc Edge trên máy Windows trong mạng LAN, theo địa chỉ quản trị gửi (ví dụ `http://192.168.1.20:8000`).
Đăng nhập bằng tài khoản được cấp. Quên mật khẩu thì báo quản trị: quản trị đặt lại trong trang **Tài khoản**, hoặc chạy
lệnh `bokin.admin_cli` trên máy chủ (xem `docs/VAN_HANH.md` mục 10.5).

Có ba vai trò:

| Vai trò | Làm gì |
|---|---|
| **Người dựng** (editor) | Lên kịch bản, cảnh, ảnh; giao cảnh cho nhân viên làm clip; nhập clip nộp về; xuất MV |
| **Người duyệt** (reviewer) | Nghe cả bài, ghi "Cần sửa"; duyệt ảnh; duyệt hoặc trả sửa clip. Không sửa nội dung |
| **Quản trị** (admin) | Như người dựng, thêm tài khoản, cài đặt dịch vụ, ngân sách |

Trang chủ hiện **việc đang chờ bạn**: cảnh chờ duyệt, ghi chú Cần sửa, clip trả về. Bấm vào một việc là app mở đúng khu vực.

Mỗi dự án có 5 khu vực ở thanh trên: **Bài hát → Kịch bản → Duyệt ảnh → Giao clip → Xuất MV**.

---

## 1. Người dựng

### 1.1 Bài hát
- Tải bản thu (mix) và, nếu có, stem giọng ca sĩ. Dán lời có mốc (LRC) hoặc canh mốc trong app.
- **Bộ ảnh chuẩn ca sĩ**: chọn 1 ảnh **chính diện** và 1 ảnh **góc 3/4**. Hai ảnh này luôn đi đầu khi tạo ảnh cảnh có ca sĩ
  để giữ đúng mặt.
- **Trang phục theo đoạn**: ghi trang phục cho từng đoạn (Intro, Phiên khúc, Điệp khúc…), thêm ảnh mẫu nếu có. Phần tiếng
  Anh là tùy chọn.
- **Bối cảnh nền**: nơi ca sĩ đứng hát khi phương án cảnh không ghi địa điểm riêng.
- Cảnh minh họa không người (bờ sông, căn bếp trống…) **không** bị gắn mặt ca sĩ. Bỏ ô **Cảnh có ca sĩ** trong mô tả cảnh nếu
  app đoán sai.

### 1.2 Kịch bản — làm theo đúng thứ tự
1. **① Cách kể**: chọn một trong các cách kể chuyện app gợi ý, hoặc tự viết.
2. **② Diễn biến cảm xúc**: bấm **Gợi ý diễn biến**. Nếu không dùng AI, bấm **Dựng theo tên đoạn**. Sửa cảm xúc, cường độ
   (1–5 chấm) và hình ảnh / ánh sáng chủ đạo của từng đoạn, rồi bấm **Lưu thay đổi**. Chốt phần này **trước** khi gợi ý
   phương án cảnh.
3. **③ Chia cảnh**: chia cảnh theo nhạc, rồi bấm gợi ý phương án. Mỗi phương án ghi:
   - mục đích của cảnh;
   - hành động nhìn thấy được;
   - cách nối với cảnh trước;
   - quan hệ với lời hát.

   Phương án có nhãn **"Gần giống phương án N"** hoặc **"Lặp góc / bối cảnh của cảnh liền trước"** thì nên đổi. Chọn một
   phương án rồi sửa trực tiếp bằng tiếng Việt.
4. **Thử 3 cảnh trước cả loạt**: app chọn sẵn một cảnh phiên khúc, một cảnh điệp khúc và một cảnh nhạc dạo / không hát. Tạo
   ảnh cho 3 cảnh đó, xem kỹ mặt (phóng to), trang phục, bối cảnh, rồi bấm:
   - **✓ Đạt — chạy cả loạt**: mở khóa tạo ảnh cả loạt.
   - **✗ Chưa đạt** (kèm ghi chú): sửa bộ ảnh chuẩn / trang phục rồi thử lại.

   Chỉ bấm **Bỏ qua thử** khi đã chắc chắn.

### 1.3 Giao clip (nhân viên làm clip bằng công cụ ngoài)
- Bảng có các bộ lọc:
  - **Tất cả**
  - **Việc của tôi**
  - **Sẵn sàng giao**
  - **Đã giao**
  - **Chờ duyệt**
  - **Cần sửa**
  - **Nguồn đổi sau khi giao**
- **Giao**:
  1. Tích ô ☐ các cảnh đã duyệt ảnh, rồi bấm **Giao n cảnh…**.
  2. Chọn người, hạn và công cụ (Flow, Kling, Hailuo, Hedra…).
  3. Tùy chọn: kèm **ảnh cuối** (để nối động tác) hoặc **clip tham chiếu**.

  Mỗi lần giao là một **lượt**. Lượt giữ nguyên ảnh khung đầu, mốc, số khung và đoạn nhạc **tại lúc giao**.
- **Dịch chỉ dẫn**: chuyển chỉ dẫn chuyển động tiếng Việt sang prompt tiếng Anh. Lời hát luôn để riêng, không dán vào prompt.
  Bản dịch lỗi thì sửa tay ở tab **Phiếu việc & prompt**, hoặc bấm dịch lại.
- **⇩ Tải gói**: gửi gói này cho nhân viên làm clip. Gói gồm ảnh khung đầu, nhạc / giọng đúng đoạn, phiếu việc, prompt
  tiếng Anh và tên tệp cần đặt.
- **⇪ Nhập clip nộp về**: kéo các tệp clip vào. App nhận ra lượt theo tên tệp (mã lượt). Tên tệp sai thì app so khung hình
  đầu và để bạn chọn cảnh.
- Nếu đổi ảnh hoặc dời điểm cắt **sau khi giao**, cảnh hiện ở bộ lọc **Nguồn đổi sau khi giao**. Clip nộp từ gói cũ vẫn gắn
  đúng lượt cũ. Khi duyệt, app hỏi **Vẫn duyệt** hay trả sửa.
- **Ghi chi phí lô**: mỗi lần nhận một lô clip, ghi công cụ, số take, số credit hoặc số tiền, kèm mã hóa đơn nếu có.
  - Ghi lại cùng lô (cùng tệp, hoặc cùng mã hóa đơn) sẽ **không** bị cộng hai lần.
  - Credit chỉ quy ra tiền khi có đơn giá.
- **Timeline clip**: căn khẩu hình (dịch ±1 khung) và nối clip, như bản 1.3.

### 1.4 Xuất MV
- **Kiểm tra trước khi xuất** nhóm theo việc cần làm:
  - cảnh còn ảnh tạm;
  - clip ngắn;
  - ghi chú chưa sửa;
  - …

  Bản chính 1080p24 H.264/AAC. Có thêm:
  - nháp 720p;
  - dọc 9:16 và vuông 1:1;
  - karaoke chữ chạy;
  - phụ đề `.srt` cho YouTube;
  - **bộ Premiere** (XML + media + `NOI_LAI_MEDIA.bat` để nối lại media trên Windows).
- **Đo lường sản xuất** (cuối trang):
  - **Thời gian**: giờ làm thật của người, giờ máy chạy, thời gian chờ duyệt clip.
  - **Lượt làm**: số ảnh trên mỗi cảnh đã duyệt, tỷ lệ trả sửa và lý do, cảnh làm lại sau khi giao.
  - **Chi phí**: ba nhóm tách riêng — tiền API, công cụ ngoài, clip chưa ghi chi phí.
  - **Chi phí / phút MV**: ghi rõ **gồm** và **không gồm** những gì.

---

## 2. Người làm clip (nhân viên dùng Flow / Kling / Hailuo / Hedra…)

1. Vào **Giao clip → Việc của tôi**. Nếu app chưa bật đăng nhập, chọn tên mình ở ô **Tôi là…**.
2. Bấm **⇩ Tải gói**, giải nén. Với mỗi cảnh, đọc phần tương ứng trong `prompts.txt` (hoặc tab **Phiếu việc & prompt**):
   - **CẦN TẠO**: cảnh cần gì; **HÁT NHÉP** nếu là cảnh hát.
   - **DÀI**: số giây và số khung @24 fps. Clip hát phải dài **ít nhất** bằng số này, bắt đầu đúng đầu đoạn nhạc, tốc độ 1×.
   - **GIỮ NGUYÊN**: mặt, trang phục, bối cảnh, ánh sáng.
   - **Khung đầu**: `frames/<mã lượt>.png`.
   - **Audio hát nhép**: `audio/<mã lượt>_giong.wav` (hoặc `_nhac.wav`).
   - **PROMPT** (tiếng Anh): dán vào công cụ. Lời tiếng Việt chỉ để đối chiếu, **không** dán vào prompt.
3. Làm xong, **đặt tên tệp đúng mã lượt** (`Tên tệp khi xong` trong `prompts.txt`, ví dụ `MV003_C07_imgV01_take01.mp4`)
   rồi nộp lại cho người dựng, hoặc tự nhập ở **⇪ Nhập clip nộp về** nếu được cấp quyền.
4. Bị **trả sửa**: cảnh hiện ở **Cần sửa**. Phiếu việc lượt mới có dòng **↩ Trả sửa lượt N: lý do — ghi chú (mốc mm:ss)**.
   - Tải **gói mới**: mã lượt mới (take02…); mốc có thể đã đổi.
   - Làm lại theo ghi chú và nộp bằng **tên tệp mới**.
   - Clip làm từ gói cũ vẫn được nhận, nhưng sẽ bị báo "nguồn đã đổi".
5. Ghi lại số credit / tiền đã dùng cho mỗi lô và gửi người dựng để ghi **chi phí lô**.

---

## 3. Người duyệt

### 3.1 Duyệt toàn bài (khu vực Duyệt ảnh)
- Bấm **▶ Xem cả bài** (phát từ đầu đến cuối bằng ảnh tĩnh, khung bên phải đi theo cảnh đang phát). Thấy chỗ chưa ổn thì bấm **⚑ Cần sửa** (phím **C**). App chốt **đúng cảnh và mốc** lúc bấm.
  - Chọn nhóm lỗi để lưu ngay, nhạc vẫn chạy: **Sai trang phục, Lặp góc máy, Điểm cắt chưa đẹp, Khẩu hình chưa khớp,
    Sai mặt / nhân vật, Ảnh chưa đạt…**
  - Muốn ghi thêm thì gõ vào ô ghi chú rồi bấm **Lưu & phát tiếp**.
- Tab **Duyệt cảnh**: so sánh các phiên bản, bấm **✓ Duyệt ảnh vN & sang cảnh sau**.
- Tab **Cần sửa (n)**:
  - Bấm **▶ mm:ss** để nghe lại từ trước mốc 1,5 giây.
  - Người dựng bấm **Sửa cảnh này**: trình phát về đúng mốc, mở phần sửa.
  - Sửa xong bấm **✓ Đã sửa**. Tích **Hiện cả ghi chú đã sửa** để xem lại các ghi chú cũ.
- Tab **Đổi sau duyệt**: cảnh đổi ảnh / điểm cắt sau khi bạn đã duyệt, cần xem lại.
- Nghe hết bài rồi bấm **Chốt duyệt toàn bài…**: **Duyệt** hoặc **Cần sửa**.

### 3.2 Duyệt clip (khu vực Giao clip → Chờ duyệt)
1. Bấm vào một dòng để mở bảng bên phải, tab **Xem / duyệt clip**.
2. Cảnh hát nhép: dùng **Nghe lặp (1×)** — **⟲ Đầu câu, ⟲ Cuối câu, ⟲ Chữ ngân, ⟲ Qua điểm nối, ⟲ Cả cảnh**. Luôn nghe ở
   tốc độ 1×.
3. Vạch **đỏ sọc** ngay trên khung xem kèm dòng "⚠ Clip ngắn hơn cảnh…": clip **ngắn hơn cảnh** (ghi số giây thiếu và
   đoạn nào). Nếu phần thiếu rơi vào lúc đang hát, trả sửa với lý do **Clip thiếu đoạn hát**. Nút Duyệt / Trả sửa luôn nằm
   ở đáy bảng, không cần cuộn (kể cả màn hình 1366×768).
4. Quyết định:
   - **✓ Duyệt clip lượt N**: clip thành clip đang dùng của cảnh.
   - **↩ Trả sửa tại mm:ss…**: chọn lý do, ghi chú, hạn mới, rồi bấm **Trả sửa & giao lượt mới**. App ghi mốc đang xem và tự
     mở lượt mới cho cùng người.
5. Hai người cùng duyệt một clip: người bấm sau thấy thông báo **ai đã duyệt / trả sửa lúc nào**, và bảng tự tải lại. Không
   có thao tác nào bị ghi đè.

---

## 4. Lưu ý chung
- App tự lưu. Đóng tab giữa chừng không mất việc.
- Các tác vụ tốn phí (tạo ảnh AI…) đều có **khóa chống trùng**: bấm lại hoặc mất mạng giữa chừng cũng không gửi hai lần.
  Tác vụ bị ngắt đúng lúc gửi chuyển sang **Chờ đối soát**; báo quản trị kiểm tra trước khi chạy lại.
- Video AI trong app **tắt mặc định**: clip do nhân viên làm bằng công cụ ngoài.
- Cỡ màn hình đã thử: 1366×768, 1536×864, 1920×1080 (Chrome / Edge).

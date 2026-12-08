# Hướng dẫn nhân viên — BOKIN MV Studio 1.5

Từ bản 1.5, app **chỉ dùng để lên ý tưởng và tạo ảnh**:
- App lo bài hát, kịch bản, chia cảnh, nhân vật, ảnh từng cảnh và duyệt toàn bài.
- App **không** hát nhép, **không** giao / nhận / duyệt clip và **không** xuất MV hoàn chỉnh.
- Việc làm chuyển động (ảnh → video) và dựng MV làm **ngoài app**: dùng **gói bàn giao** và **bộ Premiere ảnh tĩnh** tải ở
  khu **Bàn giao**.

> Quản trị có thể bật lại cách làm cũ (giao / nhận clip, hát nhép, xuất MV trong app). Khi đó dùng
> [`HUONG_DAN_NHAN_VIEN_1_4.md`](HUONG_DAN_NHAN_VIEN_1_4.md).

Mở app bằng Chrome hoặc Edge trên máy Windows trong mạng LAN, theo địa chỉ quản trị gửi (ví dụ `http://192.168.1.20:8000`).
Đăng nhập bằng tài khoản được cấp. Quên mật khẩu thì báo quản trị: quản trị đặt lại trong trang **Tài khoản**, hoặc chạy
lệnh `bokin.admin_cli` trên máy chủ (xem `docs/VAN_HANH.md` mục 10.5).

Có ba vai trò trong app:

| Vai trò | Làm gì |
|---|---|
| **Người dựng** (editor) | Lên kịch bản, cảnh, ảnh; viết chỉ dẫn chuyển động; tải gói bàn giao và bộ Premiere; làm ảnh bìa YouTube |
| **Người duyệt** (reviewer) | Nghe cả bài, ghi "Cần sửa", duyệt ảnh, chốt duyệt toàn bài. Không sửa nội dung |
| **Quản trị** (admin) | Như người dựng, thêm tài khoản, cài đặt dịch vụ, ngân sách |

Người **làm chuyển động / dựng MV** làm việc ngoài app, chỉ cần gói bàn giao (mục 2).

Trang chủ hiện **việc đang chờ bạn**: cảnh chưa có ảnh, ảnh chờ duyệt, ghi chú Cần sửa, chờ duyệt toàn bài, và khi đã duyệt
xong: **"Đã duyệt toàn bài — tải gói bàn giao"**. Bấm vào một việc là app mở đúng khu vực.

Mỗi dự án có 4 khu vực ở thanh trên: **Bài hát → Kịch bản → Duyệt ảnh → Bàn giao**. Đường dẫn cũ (Giao clip, Xuất MV) tự mở
khu Bàn giao.

---

## 1. Người dựng

### 1.1 Bài hát
- Tải bản thu (mix). Dán lời có mốc (LRC) hoặc canh mốc trong app.
- **Cách dựng**: **Một ca sĩ** (mặc định) hoặc **Kể chuyện**.
  - **Một ca sĩ**: cảnh có lời là cảnh ca sĩ biểu diễn (đổi góc máy, cỡ cảnh, bối cảnh). Không còn yêu cầu "thấy rõ miệng".
  - **Phân tích giọng hát thật** / **Khớp câu theo giọng thật**: để mốc câu (và điểm cắt cảnh) rơi đúng lúc ca sĩ vào giọng.
- **Bộ ảnh chuẩn ca sĩ**: chọn 1 ảnh **chính diện** và 1 ảnh **góc 3/4**. Hai ảnh này luôn đi đầu khi tạo ảnh cảnh có ca sĩ
  để giữ đúng mặt.
- **Trang phục theo đoạn**: ghi trang phục cho từng đoạn (Intro, Phiên khúc, Điệp khúc…), thêm ảnh mẫu nếu có. Phần tiếng
  Anh là tùy chọn.
- **Bối cảnh nền**: nơi ca sĩ đứng hát khi phương án cảnh không ghi địa điểm riêng.
- Cảnh minh họa không người (bờ sông, căn bếp trống…) **không** bị gắn mặt ca sĩ. Bỏ ô **Cảnh có ca sĩ** trong mô tả cảnh nếu
  app đoán sai.
- **Căn từng chữ (karaoke)**: chỉ cần khi muốn chữ karaoke trong bản xem thử.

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
5. **Tab "Chỉ dẫn chuyển động"** của từng cảnh (bảng bên phải): ghi **Chủ thể / Môi trường / Máy quay** bằng tiếng Việt cho
   người làm chuyển động. Phần này in vào gói bàn giao, kèm prompt tiếng Anh.
   - **Giữ ảnh tĩnh có chủ đích**: cảnh không cần làm chuyển động (bộ Premiere giữ ảnh, có thể đẩy / kéo rất chậm).
   - **Vào cảnh / Ra cảnh**: cắt thẳng hoặc mờ từ / về đen.
   - Có nút tải riêng ảnh, đoạn nhạc và gói của **một cảnh**.

### 1.3 Bàn giao (khu vực 4)
Làm sau khi người duyệt **chốt duyệt toàn bài**. Đầu trang hiện trạng thái duyệt, số cảnh đã duyệt ảnh và cảnh báo nếu còn
cảnh chưa duyệt / ghi chú chưa sửa.

- **⤓ Tải gói bàn giao (.zip)** — gửi cho người làm chuyển động. Gói gồm:
  - `frames/`: ảnh đã duyệt của từng cảnh (khung đầu);
  - `audio/`: đoạn nhạc cắt đúng mốc từng cảnh;
  - `chuyen_dong.csv` (mở bằng Excel) và `prompts.txt`: mã cảnh, mốc trong bài, số giây, số khung @24 fps, chỉ dẫn tiếng
    Việt, prompt tiếng Anh, lời hát;
  - `HUONG_DAN.txt`.

  Gói chỉ gồm cảnh **đã duyệt ảnh** và không "giữ ảnh tĩnh".
- **Xuất bộ dựng Premiere (ảnh tĩnh)**: XML timeline 24 fps đúng nhạc gốc, mỗi cảnh là ảnh đã duyệt đúng độ dài, kèm
  `anh_goc/`, `chuyen_dong.csv` và `NOI_LAI_MEDIA.bat` (nối lại media trên Windows). Gửi cho người dựng MV.
- **Xuất bản xem thử (ảnh tĩnh, 720p)**: MP4 dựng bằng ảnh theo đúng nhạc, để nghe / xem lại cả bài. **Không** phải MV
  hoàn chỉnh. Có thể bật chữ karaoke.
- **Tỷ lệ khung**: 16:9, 9:16 dọc hoặc 1:1 vuông, áp dụng cho bộ Premiere và bản xem thử.
- **Bảng từng cảnh**: ảnh, mốc, số giây / số khung, chỉ dẫn chuyển động, prompt tiếng Anh (nút **Chép**), nút **⤓ Ảnh** và
  **⤓ Nhạc** từng cảnh. Nút **Chép tất cả prompt** ở trên.
- **Đo lường sản xuất** (cuối trang): giờ làm thật của người, giờ máy chạy, số ảnh trên mỗi cảnh đã duyệt, cảnh duyệt ngay
  ảnh đầu, tiền API trong app. Chi phí làm chuyển động và dựng MV ngoài app **không** được tính (ghi rõ ở dòng "Không gồm").
- **Ảnh bìa YouTube**: chọn một cảnh đã duyệt rồi bấm **Làm ảnh bìa từ ảnh cảnh này** (tên bài tự điền từ dự án), hoặc
  **Tải ảnh nền khác…**. Các ảnh bìa đã làm cho dự án hiện ngay trong thẻ này. Cách làm: mục 1.4.

### 1.4 Ảnh bìa YouTube (trang chủ → **Ảnh bìa YouTube**)
Ghép chữ lên ảnh nền đúng phong cách kênh: font, màu ánh kim, gạch trang trí, logo đều có sẵn. Không cần Photoshop.

![Trình sửa ảnh bìa](anh_bia/cong_cu_mv.jpg)

1. **Ảnh nền**: dùng ảnh **không có chữ**, 16:9, rộng từ 1280 px, ca sĩ ở một bên, bên kia chừa trống (gợi ý prompt có sẵn
   trên trang). Chọn tệp, **kéo thả** vào khung, hoặc **dán** ảnh (Ctrl+V). Có thể gõ tên bài trước khi tải ảnh.
2. App tự **tìm mặt ca sĩ** và đặt chữ ở **phía bên kia**, tự gợi ý **tông màu** (Tím / Xanh đêm / Vàng phòng trà) theo
   màu nền. Muốn đổi thì bấm **Chữ bên: Trái / Phải** và ô màu.
3. Chọn **mẫu**:
   - **MV một bài**: dòng nhỏ `MV OFFICIAL`, tên bài, ca sĩ;
   - **MV + Sáng tác**: tên bài, `Sáng tác: …`, dòng nhỏ dưới cùng;
   - **Album / Liên khúc**: chữ `Album`, tiêu đề (`TÌNH CA Xưa`), dòng phụ, danh sách bài (tự chia 1 hoặc 2 cột).
4. **Tên bài**: gõ bình thường (`Giọt nước mắt ngà`). App tự chia dòng xen kẽ *viết tay* / **IN HOA** như kênh. Bấm vào
   từng từ để đổi kiểu chữ, bấm **⏎** giữa hai từ để xuống dòng / nối dòng. Gõ vài chữ đầu để chọn tên trong danh mục.
5. **Danh sách bài (album)**: dán mỗi dòng một bài, hoặc dán **cả mô tả YouTube có mốc giờ** (`00:00 Mưa Chiều`): app tự bỏ
   mốc giờ, số thứ tự, dòng tiêu đề / hashtag.
6. **Chỉnh nhẹ** (nếu cần):
   - kéo trên ảnh để **dời khối chữ**; chọn **🖼 Dời ảnh nền** + kéo thanh **Phóng ảnh nền** để chọn phần ảnh;
   - **Tinh chỉnh**: cỡ chữ, độ sáng chữ, làm tối nền sau chữ, ngôi sao / nét lượn / gạch hai bên, vị trí logo, đổi font
     trong bộ font đã duyệt. **Về mặc định** để làm lại.
7. Xem **bản nhỏ** dưới ảnh (cỡ điện thoại và cỡ cột "Video tiếp theo", có ô giờ `4:32` giả như YouTube) và khung
   **Kiểm tra**. App cảnh báo khi:
   - chữ đè mặt ca sĩ, nằm ở góc dưới phải (YouTube đè giờ video lên đó), sát mép, chạm logo;
   - tên bài quá nhỏ ở cỡ cột "Video tiếp theo" (168×94), nền sau chữ quá sáng;
   - **sai dấu** so với danh mục bài hát / ca sĩ / nhạc sĩ (ví dụ `Mua chieu` → `Mưa Chiều`), bài trùng trong danh sách.

   Phần lớn cảnh báo có **nút sửa ngay** (đổi bên chữ, sửa chính tả, tăng làm tối nền…). Bật **Hiện khung mặt / vùng giờ**
   để thấy các vùng cần tránh.
8. **Xuất JPG** (nút góc trên hoặc thẻ **Xuất**): mặc định 1920×1080, ≤ 2 MB, tải về ngay với tên chuẩn
   `ten-bai_bia_v1.jpg`. Mỗi lần xuất là một **phiên bản** (v1, v2…), tải lại được bất cứ lúc nào.
   - **Xuất 3 tông màu**: ra 3 phiên bản Tím / Xanh / Vàng để thử A/B (*Thử nghiệm & So sánh* trong YouTube Studio).
   - **Đặt làm ảnh bìa video YouTube**: dán link video đã đăng → đặt bản mới nhất. Chỉ hiện khi quản trị đã cấu hình
     OAuth YouTube; nếu chưa, tải JPG lên YouTube Studio bằng tay.
9. App **tự lưu** thiết kế. Mở lại để sửa chữ, xuất lại. **Nhân bản** để làm biến thể khác mà không mất bản cũ. Đổi tên ảnh
   bìa ở ô tên trên cùng.

Quản trị: nút **Logo kênh** (tải logo PNG nền trong suốt, rộng từ 400 px; app đang dùng logo tách từ ảnh bìa cũ, độ phân
giải thấp) và **Danh mục tên bài** (mỗi dòng `Tên bài | Nhạc sĩ`, danh sách ca sĩ, nhạc sĩ) ở trang Ảnh bìa YouTube.
Người duyệt xem và tải được ảnh bìa nhưng không sửa.

---

## 2. Người làm chuyển động & dựng MV (ngoài app)

1. Nhận **gói bàn giao** (.zip) từ người dựng, giải nén. Đọc `HUONG_DAN.txt`.
2. Với mỗi cảnh (một dòng trong `chuyen_dong.csv` / một mục trong `prompts.txt`):
   - dùng ảnh `frames/...` làm **khung đầu** (image-to-video) trong công cụ quen dùng (Google Flow, Kling, Runway, Hailuo…);
   - dán **PROMPT** tiếng Anh. Lời tiếng Việt chỉ để đối chiếu, **không** dán vào prompt;
   - làm **đủ số giây** ở cột `can_giay` (dài hơn cũng được, cắt khi dựng);
   - nên đặt tên clip theo cột `ten_tep_tai_ve`, bản khác thì tăng số take.
3. Mở **bộ Premiere** (người dựng xuất ở khu Bàn giao). Nếu Premiere báo thiếu media, chạy `NOI_LAI_MEDIA.bat` trong thư mục
   bộ dựng rồi mở lại.
4. Thay từng ảnh tĩnh bằng clip của mình (**Replace Footage**), đặt clip ở đúng đầu cảnh, giữ điểm vào / ra của cảnh.
5. Luôn dùng **nhạc gốc** trên timeline. Bỏ âm thanh do công cụ làm clip tự sinh.
6. Cần đổi ảnh / chỉ dẫn: báo người dựng sửa trong app rồi tải gói mới (gói luôn lấy ảnh và prompt hiện tại).

---

## 3. Người duyệt

### 3.1 Duyệt toàn bài (khu vực Duyệt ảnh)
- Bấm **▶ Xem cả bài** (phát từ đầu đến cuối bằng ảnh tĩnh, khung bên phải đi theo cảnh đang phát). Thấy chỗ chưa ổn thì bấm **⚑ Cần sửa** (phím **C**). App chốt **đúng cảnh và mốc** lúc bấm.
  - Chọn nhóm lỗi để lưu ngay, nhạc vẫn chạy: **Sai trang phục, Lặp góc máy, Điểm cắt chưa đẹp, Sai mặt / nhân vật, Ảnh
    chưa đạt, Khác**.
  - Muốn ghi thêm thì gõ vào ô ghi chú rồi bấm **Lưu & phát tiếp**.
- Tab **Duyệt cảnh**: so sánh các phiên bản, bấm **✓ Duyệt ảnh vN & sang cảnh sau**.
- Tab **Cần sửa (n)**:
  - Bấm **▶ mm:ss** để nghe lại từ trước mốc 1,5 giây.
  - Người dựng bấm **Sửa cảnh này**: trình phát về đúng mốc, mở phần sửa.
  - Sửa xong bấm **✓ Đã sửa**. Tích **Hiện cả ghi chú đã sửa** để xem lại các ghi chú cũ.
- Tab **Đổi sau duyệt**: cảnh đổi ảnh / điểm cắt sau khi bạn đã duyệt, cần xem lại trước khi bàn giao.
- Nghe hết bài rồi bấm **Chốt duyệt toàn bài…**: **Duyệt** hoặc **Cần sửa**. Duyệt xong, người dựng thấy việc "tải gói
  bàn giao" ở trang chủ.

---

## 4. Lưu ý chung
- App tự lưu. Đóng tab giữa chừng không mất việc.
- Các tác vụ tốn phí (tạo ảnh AI…) đều có **khóa chống trùng**: bấm lại hoặc mất mạng giữa chừng cũng không gửi hai lần.
  Tác vụ bị ngắt đúng lúc gửi chuyển sang **Chờ đối soát**; báo quản trị kiểm tra trước khi chạy lại.
- Dự án làm ở bản 1.4 (đã có clip, có cảnh hát nhép) vẫn mở bình thường. Clip cũ vẫn lưu trong dự án nhưng app chỉ hiện ảnh;
  gói `.bokin.zip` (nút **Đóng gói**) vẫn mang theo đủ dữ liệu cũ.
- Cỡ màn hình đã thử: 1366×768, 1536×864, 1920×1080 (Chrome / Edge).

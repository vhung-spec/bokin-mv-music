# Hướng dẫn nhân viên: app Ảnh bìa YouTube

App riêng để ghép chữ lên ảnh nền **đúng phong cách kênh**: font, màu ánh kim, gạch trang trí, logo đều có sẵn. Không cần
Photoshop. Có **✨ Claude đề xuất**: Claude xem ảnh nền và tên bài rồi đưa 3 phương án chữ, bấm là dùng.

Mở app bằng địa chỉ quản trị gửi (ví dụ `http://may-chu:8010`). App này **không liên quan** đến BOKIN MV Studio: tài khoản,
dữ liệu riêng.

![Trình sửa ảnh bìa](anh/cong_cu_mv.jpg)

## Vai trò

| Vai trò | Làm gì |
|---|---|
| **Người làm ảnh bìa** | Tạo, sửa, xuất ảnh bìa; dùng Claude đề xuất; đặt ảnh bìa cho video YouTube (nếu đã cấu hình) |
| **Người duyệt** | Xem và tải ảnh bìa đã xuất. Không sửa |
| **Quản trị** | Như người làm ảnh bìa, thêm tài khoản, xem nhật ký, thay **Logo kênh**, sửa **Danh mục tên bài** |

Lần đầu mở app: màn hình **Tạo tài khoản quản trị**. Sau đó quản trị vào **Tài khoản** (góc trên phải) để tạo tài khoản
cho nhân viên.

## Làm một ảnh bìa

1. **Ảnh nền**: dùng ảnh **không có chữ**, 16:9, rộng từ 1280 px, ca sĩ ở một bên, bên kia chừa trống (gợi ý prompt có sẵn
   trên trang). Gõ **tên bài, ca sĩ, nhạc sĩ** (không bắt buộc, có gợi ý từ danh mục), rồi chọn tệp, **kéo thả** vào khung
   hoặc **dán** ảnh (Ctrl+V).
2. App tự **tìm mặt ca sĩ** và đặt chữ ở **phía bên kia**, tự gợi ý **tông màu** (Tím / Xanh đêm / Vàng phòng trà) theo
   màu nền. Muốn đổi thì bấm **Chữ bên: Trái / Phải** và ô màu.
3. **✨ Claude đề xuất** (thẻ đầu tiên bên phải):
   - (không bắt buộc) ghi chú cho Claude, ví dụ *muốn tông ấm*, *có nêu tên nhạc sĩ*, *đây là liên khúc*;
   - bấm **✨ Đề xuất bố cục**, chờ 15–60 giây;
   - Claude đưa **3 phương án**, mỗi phương án có **ảnh vẽ thử** ngay trên ảnh nền của bạn, kèm lý do. Phương án có ★ là
     Claude khuyên dùng nhất;
   - bấm vào ảnh hoặc **Dùng phương án này** → thiết kế đổi theo, vẫn sửa tiếp được như thường. Bấm
     **↶ Về thiết kế trước** nếu không ưng;
   - mở **Nhận xét ảnh nền + prompt tạo lại**: Claude nói ảnh nền đã hợp làm bìa chưa, và cho một prompt tiếng Anh để tạo
     lại ảnh nền tốt hơn trong Google Flow / Gemini (**Chép prompt**);
   - mỗi lần đề xuất tốn khoảng **0,03–0,06 USD** tiền Claude API (ghi ngay dưới kết quả). Nếu thẻ báo *Chưa cấu hình
     Claude API*: báo quản trị.
4. Chọn **mẫu** (nếu chưa dùng phương án của Claude):
   - **MV một bài**: dòng nhỏ `MV OFFICIAL`, tên bài, ca sĩ;
   - **MV + Sáng tác**: tên bài, `Sáng tác: …`, dòng nhỏ dưới cùng;
   - **Album / Liên khúc**: chữ `Album`, tiêu đề (`TÌNH CA Xưa`), dòng phụ, danh sách bài (tự chia 1 hoặc 2 cột).
5. **Tên bài**: gõ bình thường (`Giọt nước mắt ngà`). App tự chia dòng xen kẽ *viết tay* / **IN HOA** như kênh. Bấm vào
   từng từ để đổi kiểu chữ, bấm **⏎** giữa hai từ để xuống dòng / nối dòng. Gõ vài chữ đầu để chọn tên trong danh mục.
6. **Danh sách bài (album)**: dán mỗi dòng một bài, hoặc dán **cả mô tả YouTube có mốc giờ** (`00:00 Mưa Chiều`): app tự bỏ
   mốc giờ, số thứ tự, dòng tiêu đề / hashtag.
7. **Chỉnh nhẹ** (nếu cần):
   - kéo trên ảnh để **dời khối chữ**; chọn **🖼 Dời ảnh nền** + kéo thanh **Phóng ảnh nền** để chọn phần ảnh;
   - **Tinh chỉnh**: cỡ chữ, độ sáng chữ, làm tối nền sau chữ, ngôi sao / nét lượn / gạch hai bên, vị trí logo, đổi font
     trong bộ font đã duyệt. **Về mặc định** để làm lại.
8. Xem **bản nhỏ** dưới ảnh (cỡ điện thoại và cỡ cột "Video tiếp theo", có ô giờ `4:32` giả như YouTube) và khung
   **Kiểm tra**. App cảnh báo khi:
   - chữ đè mặt ca sĩ, nằm ở góc dưới phải (YouTube đè giờ video lên đó), sát mép, chạm logo;
   - tên bài quá nhỏ ở cỡ cột "Video tiếp theo" (168×94), nền sau chữ quá sáng;
   - **sai dấu** so với danh mục bài hát / ca sĩ / nhạc sĩ (ví dụ `Mua chieu` → `Mưa Chiều`), bài trùng trong danh sách.

   Phần lớn cảnh báo có **nút sửa ngay**. Bật **Hiện khung mặt / vùng giờ** để thấy các vùng cần tránh.
9. **Xuất JPG** (nút góc trên hoặc thẻ **Xuất**): mặc định 1920×1080, ≤ 2 MB, tải về ngay với tên chuẩn
   `ten-bai_bia_v1.jpg`. Mỗi lần xuất là một **phiên bản** (v1, v2…), tải lại được bất cứ lúc nào.
   - **Xuất 3 tông màu**: ra 3 phiên bản Tím / Xanh / Vàng để thử A/B (*Thử nghiệm & So sánh* trong YouTube Studio).
   - **Đặt làm ảnh bìa video YouTube**: dán link video đã đăng → đặt bản mới nhất. Chỉ hiện khi quản trị đã cấu hình
     OAuth YouTube; nếu chưa, tải JPG lên YouTube Studio bằng tay.
10. App **tự lưu** thiết kế. Mở lại để sửa chữ, xuất lại. **Nhân bản** để làm biến thể khác mà không mất bản cũ. Đổi tên
    ảnh bìa ở ô tên trên cùng.

![Album, danh sách 2 cột](anh/cong_cu_album.jpg)

## Việc của quản trị

- **Logo kênh** (trang chủ app): tải logo PNG nền trong suốt, rộng từ 400 px. App đang dùng logo tách từ ảnh bìa cũ, độ
  phân giải thấp.
- **Danh mục tên bài** (trang chủ app): mỗi dòng `Tên bài | Nhạc sĩ`, danh sách ca sĩ, nhạc sĩ. App dùng để gợi ý khi gõ,
  cảnh báo sai dấu, và gửi cho Claude để viết đúng tên.
- **Tài khoản**: thêm / khóa tài khoản, đặt lại mật khẩu; **Nhật ký thao tác** cho biết ai xuất, ai dùng Claude, lúc nào.
- **Bật Claude đề xuất**: đặt khóa Claude API vào biến môi trường `ANTHROPIC_API_KEY` trên máy chủ rồi khởi động lại app
  (xem [`../README.md`](../README.md)).

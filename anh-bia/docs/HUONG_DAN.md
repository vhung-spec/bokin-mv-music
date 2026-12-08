# Hướng dẫn nhân viên: app Ảnh bìa YouTube

App riêng để ghép chữ lên ảnh nền **đúng phong cách kênh**: font, màu ánh kim, gạch trang trí, logo đều có sẵn. Không cần
Photoshop. Có **✨ Claude đề xuất**: Claude xem ảnh nền và tên bài rồi đưa 3 phương án chữ, bấm là dùng. App **tự tách ca sĩ
khỏi nền** để đặt chữ sau tóc / vai, làm tối riêng nền, thêm viền sáng quanh ca sĩ hoặc ghép ca sĩ lên nền khác.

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
     Claude khuyên dùng nhất. Khi ảnh đã tách nền ca sĩ, Claude biết ca sĩ chiếm chỗ nào và có thể đề xuất thêm *chữ sau
     ca sĩ*, *viền sáng*, *tối nền* (ghi ngay dưới tên phương án);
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
7. **Ca sĩ (tách nền)** (thẻ bên phải): app tự tách ca sĩ khỏi ảnh nền ngay sau khi tải ảnh lên, mất vài giây (thẻ báo
   *Đang tách nền…* rồi *✓ Đã tách ca sĩ khỏi nền*). Sau đó dùng được:
   - **Giữ ca sĩ sáng khi làm tối nền sau chữ** (bật sẵn): thanh *Làm tối nền sau chữ* không phủ lên ca sĩ;
   - **Làm tối nền (trừ ca sĩ)**: nền tối đi, ca sĩ giữ nguyên — hợp khi nền rối hoặc sáng;
   - **Viền sáng quanh ca sĩ**: viền phát sáng cùng màu chữ, tách ca sĩ khỏi nền tối;
   - **Chữ nằm sau ca sĩ**: tóc / vai che nhẹ mép chữ, kiểu bìa tạp chí. Kéo khối chữ chạm vào ca sĩ mới thấy tác dụng; đừng
     để ca sĩ che quá nhiều chữ (app sẽ cảnh báo);
   - **Ghép ca sĩ lên nền mới**: bấm một ô trong bảng nền ngay dưới — **nền có sẵn** (Tím lung linh, Xanh đêm, Phòng trà
     vàng, Sân khấu đèn rọi, Đêm trăng, Hoa rơi, Mưa đêm phố, Khói sương tím, **Ảnh gốc làm mờ** = chính ảnh nền đã xóa
     ca sĩ và làm mờ), hoặc ô **＋ Tải ảnh nền…** để dùng ảnh của bạn (16:9, không có người). Bỏ chọn *Ghép ca sĩ lên nền
     mới* để về ảnh gốc. Ghép lên nền khác màu hẳn có thể lộ viền màu nền cũ ở tóc: chọn nền cùng tông, thêm *Viền sáng*
     sẽ đỡ hơn;
   - **Dời ca sĩ** (khi đã ghép lên nền mới): bấm **👤 Dời ca sĩ** trên thanh công cụ (hoặc **👤 Kéo ca sĩ trên ảnh**
     trong thẻ) rồi kéo ca sĩ trên ảnh; thanh **Cỡ ca sĩ** (50–200 %) phóng / thu quanh chân ca sĩ; **Lật ngang** để ca sĩ
     quay sang phía kia; **Về chỗ cũ** để đặt lại. Trên ảnh nền gốc thì không dời được ca sĩ (chỗ cũ vẫn còn ca sĩ);
   - tách chưa khéo (mất micro, dính mảng nền): bấm **Tách lại**, hoặc nhờ quản trị đổi sang model đẹp hơn. Nếu thẻ báo
     *Tách nền đang tắt*: báo quản trị.

   ![Ghép ca sĩ lên nền mới](anh/ghep_nen_moi.jpg)

   ![Nền có sẵn, dời và thu nhỏ ca sĩ](anh/ca_si_nen_co_san.jpg)
8. **Chỉnh nhẹ** (nếu cần):
   - kéo trên ảnh để **dời khối chữ**; chọn **🖼 Dời ảnh nền** + kéo thanh **Phóng ảnh nền** để chọn phần ảnh;
   - dùng **bàn phím** cũng được: bấm vào ảnh, rồi **phím mũi tên** dời 10 điểm ảnh (giữ **Shift**: 60), **T** / **B** /
     **C** chuyển giữa dời chữ / dời nền / dời ca sĩ, **+** / **−** đổi cỡ ca sĩ, **Home** đưa về chỗ chuẩn;
   - **Tinh chỉnh**: cỡ chữ, **giãn dòng** (0 = các dòng sát nhau nhưng không bao giờ chồng lên nhau), độ sáng chữ, làm tối
     nền sau chữ, ngôi sao / nét lượn / gạch hai bên, vị trí logo. **Về mặc định** để làm lại;
   - **Font**: bấm một **bộ font phối sẵn** (Kênh, Cổ điển thanh, Sang trọng, Phòng trà, Trữ tình, Hiện đại, Mềm mại, Đậm
     nét), hoặc chọn riêng từng font — ô chọn hiện mẫu bằng chính chữ trên ảnh bìa. Có 13 font in hoa, 18 font viết tay,
     9 font dòng nhỏ; tất cả đủ dấu tiếng Việt, giấy phép SIL OFL, chạy được không cần mạng.

   ![Bộ font phối sẵn và ô chọn font có xem trước](anh/chon_font.jpg)
9. Xem **bản nhỏ** dưới ảnh (cỡ điện thoại và cỡ cột "Video tiếp theo", có ô giờ `4:32` giả như YouTube) và khung
   **Kiểm tra**. App cảnh báo khi:
   - chữ đè mặt ca sĩ; đã tách nền thì cả **chữ đè người** (tóc, vai, micro) theo đúng hình ca sĩ, hoặc ca sĩ che mất nhiều
     chữ khi để *chữ sau ca sĩ*;
   - hai dòng chữ chồng lên nhau (nút sửa: *Giãn dòng thêm*); ca sĩ bị dời ra ngoài khung; dời / thu nhỏ ca sĩ làm lộ
     **đường cắt thẳng** ở chỗ ảnh gốc cắt ngang tóc / vai (kéo ca sĩ sát mép đó hoặc phóng to);
   - chữ nằm ở góc dưới phải (YouTube đè giờ video lên đó), sát mép, chạm logo;
   - tên bài quá nhỏ ở cỡ cột "Video tiếp theo" (168×94), nền sau chữ quá sáng;
   - **sai dấu** so với danh mục bài hát / ca sĩ / nhạc sĩ (ví dụ `Mua chieu` → `Mưa Chiều`), bài trùng trong danh sách.

   Phần lớn cảnh báo có **nút sửa ngay**. Bật **Hiện khung mặt / ca sĩ / vùng giờ** để thấy các vùng cần tránh (vùng ca
   sĩ tô màu xanh ngọc).
10. **Xuất JPG** (nút góc trên hoặc thẻ **Xuất**): mặc định 1920×1080, ≤ 2 MB, tải về ngay với tên chuẩn
   `ten-bai_bia_v1.jpg`. Mỗi lần xuất là một **phiên bản** (v1, v2…), tải lại được bất cứ lúc nào.
   - **Xuất 3 tông màu**: ra 3 phiên bản Tím / Xanh / Vàng để thử A/B (*Thử nghiệm & So sánh* trong YouTube Studio).
   - **Đặt làm ảnh bìa video YouTube**: dán link video đã đăng → đặt bản mới nhất. Chỉ hiện khi quản trị đã cấu hình
     OAuth YouTube; nếu chưa, tải JPG lên YouTube Studio bằng tay.
11. App **tự lưu** thiết kế. Mở lại để sửa chữ, xuất lại. **Nhân bản** để làm biến thể khác mà không mất bản cũ. Đổi tên
    ảnh bìa ở ô tên trên cùng.

![Album, danh sách 2 cột](anh/cong_cu_album.jpg)

**Tự lưu & hai người cùng sửa.** Mọi thay đổi tự lưu sau chưa tới 1 giây; đóng tab khi chưa lưu xong thì trình duyệt hỏi
lại. Nếu người khác vừa sửa cùng ảnh bìa, app báo *"Ảnh bìa vừa được người khác sửa"*, ngừng tự lưu và khóa nút Xuất để
không ghi đè bản của họ: bấm **Tải lại** để xem bản mới rồi sửa tiếp. Hết phiên đăng nhập giữa chừng: đăng nhập lại, mở
ảnh bìa là app khôi phục thay đổi chưa kịp lưu.

## Việc của quản trị

- **Logo kênh** (trang chủ app): tải logo PNG nền trong suốt, rộng từ 400 px. App đang dùng logo tách từ ảnh bìa cũ, độ
  phân giải thấp.
- **Danh mục tên bài** (trang chủ app): mỗi dòng `Tên bài | Nhạc sĩ`, danh sách ca sĩ, nhạc sĩ. App dùng để gợi ý khi gõ,
  cảnh báo sai dấu, và gửi cho Claude để viết đúng tên.
- **Tài khoản**: thêm / khóa tài khoản, đặt lại mật khẩu; cột **Đang đăng nhập** cho biết tài khoản đang mở app ở mấy máy /
  trình duyệt, nút **Đăng xuất mọi máy** khi ai đó quên đăng xuất ở máy dùng chung (đặt lại mật khẩu hoặc khóa tài khoản
  cũng đăng xuất khỏi mọi máy). **Nhật ký thao tác** cho biết ai xuất, ai dùng Claude, ai xóa / lấy lại ảnh bìa, lúc nào.
- **Thùng rác**: ảnh bìa bị xóa nằm trong **🗑 Thùng rác** (trang chủ) 30 ngày rồi tự xóa hẳn cả tệp. Ai làm ảnh bìa cũng
  **Lấy lại** được; chỉ quản trị **Xóa hẳn** ngay hoặc **Dọn sạch thùng rác**. Đổi số ngày ở `[trash] days` của
  `config.toml` (0 = xóa là mất luôn).
- **Tách nền ca sĩ**: bật sẵn. Lần đầu dùng máy chủ tự tải model (~171 MB); máy chủ không ra được Internet thì tải
  trước (xem [`../README.md`](../README.md)). Đổi model / tắt ở mục `[segment]` của `config.toml`.
- **Bật Claude đề xuất**: mở thẻ **✨ Claude đề xuất** trong trình sửa → dán khóa Claude API (`sk-ant-...`) → **Lưu khóa**;
  dùng được ngay. Hoặc đặt biến môi trường `ANTHROPIC_API_KEY` trên máy chủ rồi khởi động lại app (xem
  [`../README.md`](../README.md)).

## Dùng app trên một máy Windows (AnhBia.exe)

1. Lấy bộ cài **AnhBia-Setup** (quản trị tải ở GitHub, xem [`../README.md`](../README.md)) → bấm đúp. Windows báo *"Windows
   protected your PC"* thì bấm **More info → Run anyway**. Không cần quyền quản trị.
2. Mở **Ảnh bìa YouTube** ở menu Start hoặc Desktop: app mở trong cửa sổ riêng, không cần đăng nhập.
3. Lần đầu bấm tách nền ca sĩ, app tự tải model (~171 MB, cần mạng) — đợi khoảng một phút.
4. Muốn dùng ✨ Claude: dán khóa Claude API vào thẻ Claude → **Lưu khóa** (một lần).
5. Đóng cửa sổ app thì app vẫn chạy ngầm (mở lại bằng lối tắt là thấy ngay); muốn tắt hẳn bấm **Thoát** ở cửa sổ nhỏ
   *"Ảnh bìa YouTube"* dưới thanh tác vụ — không làm gì thì 15 phút sau app tự tắt. Ảnh, thiết kế, bản xuất nằm ở
   `%LOCALAPPDATA%\AnhBia` (bấm **Mở thư mục dữ liệu** ở cửa sổ nhỏ). Gỡ app không xóa dữ liệu.

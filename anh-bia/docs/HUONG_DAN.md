# Hướng dẫn nhân viên: app Ảnh bìa YouTube

App riêng để ghép chữ lên ảnh nền **đúng phong cách kênh**: font, màu ánh kim, gạch trang trí, logo đều có sẵn. Không cần
Photoshop. Có **✨ Gợi ý bố cục (Claude)**: Claude xem ảnh nền và tên bài rồi đưa 3 phương án chữ, bấm là dùng. App **tự tách ca sĩ
khỏi nền** để đặt chữ sau tóc / vai, làm tối riêng nền, thêm viền sáng quanh ca sĩ hoặc ghép ca sĩ lên nền khác.

Mở app bằng địa chỉ quản trị gửi (ví dụ `http://may-chu:8010`). App này **không liên quan** đến BOKIN MV Studio: tài khoản,
dữ liệu riêng.

![Trình sửa ảnh bìa](anh/trinh_sua_1366.jpg)

## Vai trò

| Vai trò | Làm gì |
|---|---|
| **Người làm ảnh bìa** | Tạo, sửa, xuất ảnh bìa; dùng Gợi ý bố cục (Claude); đặt ảnh bìa cho video YouTube (nếu đã cấu hình) |
| **Người duyệt** | Xem và tải ảnh bìa đã xuất. Không sửa |
| **Quản trị** | Như người làm ảnh bìa, thêm tài khoản, xem nhật ký, thay **Logo kênh**, sửa **Danh mục tên bài** |

Lần đầu mở app: màn hình **Tạo tài khoản quản trị**. Sau đó quản trị vào **Tài khoản** (góc trên phải) để tạo tài khoản
cho nhân viên.

## Làm một ảnh bìa (1–2 phút)

Cách nhanh nhất: **chọn ảnh → gõ tên bài, ca sĩ → xem kết quả → Xuất JPG**. Mọi thứ khác là tùy chọn.

1. **Trang danh sách**: gõ **tên bài, ca sĩ** (nhạc sĩ nếu có; có gợi ý từ danh mục), chọn **Mẫu** (mẫu mặc định của
   kênh chọn sẵn), rồi chọn tệp, **kéo thả** vào khung hoặc **dán** ảnh (Ctrl+V). Ảnh nền nên **không có chữ**, 16:9,
   rộng từ 1280 px, ca sĩ ở một bên.
2. App mở **trình sửa**: ảnh chiếm khoảng 2/3 màn hình bên trái, bên phải có 3 mục. App tự **tìm mặt ca sĩ**, đặt chữ ở
   **phía bên kia**, gợi ý **tông màu** theo ảnh, và **tách ca sĩ khỏi nền** (vài giây).
3. Nhìn ảnh lớn, bản nhỏ **điện thoại** và **cột "Video tiếp theo" (168×94, có ô giờ `4:32` giả như YouTube)** ngay dưới
   ảnh, và khung **Kiểm tra**. Ổn thì bấm **Xuất JPG** (nút cam góc trên phải): tải về ngay `ten-bai_bia_v1.jpg`,
   1920×1080, ≤ 2 MB. Xong.

![Trình sửa ở màn hình 1366×768](anh/trinh_sua_1366.jpg)

### Thanh trên cùng

| Nút | Làm gì |
|---|---|
| **← Danh sách** | về trang danh sách |
| ô tên | đổi tên ảnh bìa |
| **Đã lưu / Đang lưu… / Chưa lưu được** | trạng thái tự lưu. *Chưa lưu được* (mất mạng, hết phiên): bấm **Thử lại**; thay đổi vẫn còn trên màn hình |
| **↶ ↷** | **Hoàn tác / Làm lại** (Ctrl+Z / Ctrl+Y). Một lần kéo, một lượt gõ, một lần đổi bộ chữ, một lần bấm nút sửa cảnh báo, một lần dùng gợi ý AI = **một bước**. Đang gõ trong ô chữ thì Ctrl+Z hoàn tác trong ô đó (không ảnh hưởng bộ gõ tiếng Việt). Lịch sử giữ riêng từng ảnh bìa cho tới khi tải lại trang |
| **Phiên bản & đăng ▾** | cỡ xuất (1920×1080 / 1280×720), **Xuất 3 tông màu** (thử A/B), **Nhân bản ảnh bìa**, danh sách phiên bản (Tải, **YouTube…**) |
| **Xuất JPG** | xuất đúng ảnh đang thấy (lúc bấm). Bấm đúp hay mạng chập chờn cũng chỉ ra **một** phiên bản |

### Mục "Nội dung" (mở sẵn)

- **Loại mẫu**: **MV một bài** (dòng nhỏ `MV OFFICIAL`, tên bài, ca sĩ) · **MV + Sáng tác** (thêm ô Nhạc sĩ) ·
  **Album / Liên khúc** (tiêu đề, dòng phụ, danh sách bài).
- **Tên bài**, **Ca sĩ**, dòng nhỏ. App tự chia tên bài thành dòng *viết tay* / **IN HOA** như kênh.
- **Khẩu hiệu dưới tên bài** (mẫu MV): dòng chữ nhỏ in hoa giãn rộng có gạch hai bên ngay dưới tên bài, vd.
  *—— BOLERO XƯA ——*, *TÌNH CA BẤT HỦ* (rất hay gặp ở bìa nhiều lượt xem). Để trống = không có.
- **Album**: dán mỗi dòng một bài, hoặc dán **cả mô tả YouTube có mốc giờ** (`00:00 Mưa Chiều`) — app tự bỏ mốc giờ, số
  thứ tự, dòng tiêu đề. **Làm sạch mốc giờ** để làm lại; **Số cột**: Tự động / 1 cột / 2 cột.

### Mục "Chữ & bố cục"

- **Vị trí chữ**: **Chữ bên trái / Tự động / Chữ bên phải**. *Tự động* = phía không có mặt ca sĩ (thay ảnh gốc thì tính lại).
- **Bộ chữ**: 13 bộ font phối sẵn, mỗi ô xem trước bằng **chính tên bài đang có** — thêm *Chữ khắc La Mã* (Spectral SC +
  Bonheur Royale: kiểu chữ khắc vàng kim trên nền phòng trà, phổ biến nhất ở các kênh), *Hoa nhỏ sang* (Playfair Display SC
  + Playball), *Nét cọ phòng trà* (Fraunces + Pacifico), *Áp phích* (Oswald + Pattaya). Font riêng có thêm Noto Serif đậm,
  Anton (áp phích) và nhóm **Nét cọ đậm** (Pacifico, Pattaya, Water Brush, Comforter Brush) — đều đủ dấu tiếng Việt.
- **Tông màu** (9 tông): Tím / Xanh đêm / Vàng phòng trà / **Vàng kim** (bạc trắng ánh vàng, hợp sân khấu xanh tím đêm,
  Noel) / **Hồng xuân** (bạc ánh hồng, hợp nền đỏ Tết, hoa đào) / **Bạc** (bạc lạnh như crôm: đêm đông, sân khấu xanh) /
  **Đỏ son** (vàng trên, đỏ dưới: Tết, áp phích phòng trà — không dùng trên nền đỏ) / **Trắng tinh** (trắng phát sáng dịu,
  mộc mạc: nhạc Trịnh, nền tối trầm) / **Vàng rực** (vàng đậm kiểu áp phích, nổi nhất khi xem nhỏ).
- **Dòng nhấn màu** (tên bài từ 2 dòng): chọn một dòng tô bằng tông khác — vd. *KHÔNG VỀ* đỏ son dưới *Xuân Này Con* vàng
  kim, hoặc dòng viết tay trắng trên dòng in hoa vàng rực. Gần một nửa số bìa nhiều lượt xem có kiểu nhấn này.
- **Trang trí** (mẫu MV): **Họa tiết** nhỏ có gạch hai bên giữa nét lượn và tên ca sĩ — Không / ✦ Sao / ❀ Hoa / ❄ Tuyết;
  **Dòng nhỏ** ("MV OFFICIAL") đặt **Trên tên bài** hoặc **Dưới tên ca sĩ**.
  Ví dụ kiểu sân khấu xuân: tông Vàng kim + họa tiết ✦ + dòng nhỏ dưới tên ca sĩ + nền *Sân khấu hoa đào*.
- **✨ Gợi ý bố cục (Claude)**: chỉ chạy khi bấm. Trong lúc chờ (15–60 giây) vẫn sửa bình thường; app báo *Đang gửi… /
  Đang chờ lượt… / Claude đang xem ảnh…*. Xong có **3 phương án** có ảnh vẽ thử → **Dùng phương án này** (Ctrl+Z để bỏ).
  Nếu trong lúc chờ bạn **đổi ảnh gốc hoặc tên bài / ca sĩ**, kết quả ghi rõ *"làm cho bản trước"* và **không tự áp dụng**;
  bấm dùng chỉ lấy bố cục, màu, font — giữ nguyên chữ đang có. Mỗi lần ~0,03–0,06 USD.
  - Claude được dạy **chia dòng tên bài theo nghĩa** (không tách cụm từ: *Một Cõi | Đi Về*, *Ngày Xuân | Tái Ngộ*), từ khóa
    in hoa to, từ mềm viết tay, chọn tông theo màu nền phía chữ, chọn họa tiết / dòng nhỏ / giãn dòng / font dòng nhỏ, và
    — khi đã tách nền ca sĩ — có thể đề xuất **nền vẽ sẵn** (Tết, hoa đào, Noel…) nếu nền gốc xấu hoặc rối. Claude cũng
    chọn được các font / tông mới, **bóng đổ**, **viền chữ**, **dòng nhấn màu** và **khẩu hiệu dưới tên bài**.
  - **Tự tách nền ca sĩ trước khi gợi ý**: ảnh chưa tách nền thì bấm gợi ý là máy chủ tự tách trước (báo *Đang tách nền
    ca sĩ…*, 1–15 giây; lần đầu có thể lâu hơn vì tải model) rồi mới gửi Claude — Claude biết chính xác tóc, vai, micro ở
    đâu nên đặt chữ chuẩn hơn và được dùng các hiệu ứng theo người. Tách lỗi lần trước thì không tự tách lại (tách lại ở
    thẻ **Ca sĩ**). Quản trị tắt được bằng `ai = false` ở mục `[segment]` trong config.toml.
  - **Dời / phóng / lật ca sĩ**: khi phương án đổi sang nền vẽ sẵn, Claude có thể đẩy ca sĩ ra sát mép cho khối chữ rộng
    hơn, phóng to ca sĩ nhỏ / xa, thu nhỏ ca sĩ quá to, hoặc **lật ca sĩ sang bên kia** (chữ đổi bên theo). Nếu dời làm lộ
    đường cắt thẳng của ảnh gốc (tóc, vai bị cắt ở mép ảnh), công cụ **tự kéo ca sĩ che đường cắt** trước khi vẽ thử. Áp
    dụng xong vẫn chỉnh tay được ở thẻ **Ca sĩ** (kéo trên ảnh, + / − đổi cỡ).
  - **Học từ kênh tương tự**: app có sẵn thư viện mô tả **hơn 420 ảnh bìa nhiều lượt xem** của gần 150 kênh bolero / nhạc
    xưa / nhạc Trịnh / tình ca phối AI (Quỳnh Ngân Bolero, Tâm Như Bolero, Trạm Nhạc 9x, Bolero 1999, BOLERO Cát Bụi, 1992
    BOLERO và hơn 140 kênh khác): cách chia dòng, chữ viết tay / in hoa, **kiểu font** (chữ khắc La Mã, didone, nét cọ…),
    màu, **hiệu ứng** (bóng đổ, viền, ánh kim), **dòng nhấn màu**, bố cục, nền. Mỗi lần gợi ý, app **tự chọn ~6 bìa hợp bài** (cùng mùa Xuân / Tết /
    Đông / Noel…, cùng hình ảnh mưa / chiều / đêm / quê, tên dài gần bằng; mẫu *album* thì lấy bìa liên khúc) gửi kèm để
    Claude học cách làm — không chép chữ hay câu câu view của kênh khác. Dưới kết quả có mục **📚 Đã tham khảo…** liệt kê
    các bìa đó, bấm để mở video gốc. Thư viện chỉ lưu chữ mô tả, không lưu ảnh của kênh khác.
  - Mỗi phương án được **vẽ thử và tự kiểm tra** bằng đúng bộ kiểm tra của khung chính; cảnh báo nào có nút sửa (giãn dòng,
    đưa chữ sang bên kia, dời chữ khỏi ô giờ video, làm tối nền sau chữ…) được **tự sửa trước** — dưới mỗi phương án ghi
    *✓ Đạt kiểm tra* hoặc cảnh báo còn lại, và các bước đã tự sửa. Bấm dùng là lấy đúng bản đã sửa như ảnh vẽ thử.
  - **🎨 Nhờ Claude xem bản vẽ thử và chỉnh đẹp hơn**: gửi 3 ảnh vẽ thử (kèm cảnh báo) để Claude nhìn như người xem trên
    điện thoại rồi trả 3 phương án đã chỉnh (thêm một lần gọi, ~0,04–0,08 USD).
- **Tùy chỉnh thêm** (bấm để mở): kiểu từng từ (bấm từ để đổi *viết tay* ⇄ **IN HOA**, bấm ⏎ giữa hai từ để xuống dòng),
  cỡ chữ, giãn dòng, độ sáng chữ, làm tối nền sau chữ, **viền chữ** (viền tối quanh nét — chữ rõ trên nền sáng / rối),
  **bóng đổ** (bóng tối lệch xuống dưới, chữ nổi khối), ngôi sao / nét lượn / gạch hai bên, vị trí logo, **font riêng**
  từng loại (danh sách font dùng được cả bàn phím: ↑ ↓ Enter, Esc), **Về mặc định**. Quản trị có thêm **Lưu làm mẫu của
  kênh…**.

### Mục "Ảnh & ca sĩ"

1. **Ảnh gốc**: **Thay ảnh gốc…** (đổi cả ca sĩ và nền; không hoàn tác được, app hỏi lại trước), **Phóng ảnh gốc**,
   **Dời phần ảnh đang thấy**, **Vừa khung**.
2. **Tách nền ca sĩ**: trạng thái tách; **Xem vùng đã tách** (phủ xanh vùng ca sĩ, khung mặt, ô giờ video — có nhãn *"lớp
   này không có trong ảnh xuất"* và nút **Xem ảnh thật**; mặc định tắt, ảnh luôn hiện **màu thật**); **Giữ ca sĩ sáng khi
   làm tối nền sau chữ**; **Chữ nằm sau ca sĩ**; **Làm tối nền (trừ ca sĩ)**; **Viền sáng quanh ca sĩ**; **Tách lại**.
3. **Đổi nền phía sau ca sĩ**: bật **Ghép ca sĩ lên nền mới**, chọn nền có sẵn hoặc **＋ Tải ảnh nền…**.
   - Nền có sẵn theo phong cách ảnh bìa kênh (sân khấu / phòng trà chụp khẩu độ lớn: đèn rọi qua khói, bokeh nhiều lớp,
     nhạc cụ nhòe ở xa, hoa tím tiền cảnh): Sân khấu tím + piano, Hòa nhạc tím xanh, Phòng trà nến, Hoa tím, Tím lung
     linh, Xanh đêm, Vàng champagne, Sân khấu đèn rọi, Khói sương tím, Hoa rơi, Đêm trăng, Mưa đêm phố, Ảnh gốc làm mờ.
     Nền theo mùa: **Tết đỏ hoa đào** (đèn lồng, pháo hoa, cành đào + mai), **Sân khấu hoa đào**, **Xuân hoa mai**,
     **Đêm Noel** (cây thông, tuyết, nến), **Thánh đường nến** (ô kính màu).
   - Muốn giống ảnh kênh hơn nữa: bấm **Chép prompt**, dán vào Google Flow / Gemini để tạo ảnh sân khấu **không có
     người**, rồi **＋ Tải ảnh nền…**.
4. **Chỉnh vị trí ca sĩ** (khi đã ghép nền mới): **Kéo ca sĩ trên ảnh**, **Cỡ ca sĩ**, **Lật ngang**, **Về chỗ cũ**.

Chuyển qua lại giữa 3 mục **không mất gì** (chữ đang gõ, ô đang mở, gợi ý AI đang chờ).

### Kéo trên ảnh, bàn phím

Ba nút trên ảnh: **✥ Dời chữ**, **🖼 Dời ảnh**, **👤 Dời ca sĩ**. Bấm vào ảnh rồi dùng **phím mũi tên** (Shift: bước lớn),
**T / B / C** chuyển chữ / ảnh / ca sĩ, **+ / −** cỡ ca sĩ, **Home** về chỗ chuẩn.

**Kéo riêng từng dòng chữ** (✥ Dời chữ, chọn **Từng dòng**): rê chuột lên ảnh thấy khung nét đứt quanh từng phần — dòng nhỏ,
từng dòng tên bài, nét lượn, họa tiết, tên ca sĩ, dòng Sáng tác, chữ "Album", dòng phụ, danh sách bài. **Bấm vào phần nào rồi
kéo** thì chỉ phần đó dời (khung vàng = đang chọn, tên phần hiện trên thanh công cụ). Phím mũi tên dời phần đang chọn,
**Esc** bỏ chọn, **Home** / **Dòng này về chỗ cũ** đưa riêng phần đó về chỗ. Kéo ở **chỗ trống** = dời cả khối; chọn
**Cả khối** thì kéo ở đâu cũng dời cả khối. **Chữ về chỗ chuẩn** đưa cả khối và mọi dòng về chỗ chuẩn. Mỗi lần kéo là
một bước **Hoàn tác**; cảnh báo (chồng dòng, đè mặt ca sĩ, chạm ô giờ video…) tính theo chỗ mới của từng dòng.

### Kiểm tra: cảnh báo nói rõ chỗ và cách sửa

Số cảnh báo hiện ngay trên ảnh (bấm để xem). Mỗi cảnh báo nói **dòng nào, ở đâu** và có **nút sửa một chạm**, ví dụ:

| Cảnh báo | Nút sửa |
|---|---|
| *Tên bài chạm ô thời lượng video (góc dưới phải)* | **Dời chữ lên** (dời vừa đủ) |
| *Tên ca sĩ sát mép dưới hoặc tràn ra ngoài khung* | **Dời chữ vào trong** |
| *Tên bài đè lên mặt ca sĩ* / *đè lên người ca sĩ (35 % chữ bị che)* | **Đưa chữ sang trái/phải** hoặc **Đặt chữ sau ca sĩ** |
| *Dòng chữ nhỏ chồng lên tên bài* | **Giãn dòng thêm** |
| *Ca sĩ "Thuy Lan" khác danh mục ("Thúy Lan") — có thể sai dấu* | **Sửa thành "Thúy Lan"** hoặc **Giữ cách viết** (không nhắc lại tên đó) |
| *Tên bài nhỏ khi xem ở cỡ 168×94* | **Tăng cỡ chữ** |
| Album: *Tiêu đề album nhỏ…* (riêng) và *Danh sách bài (16 bài) cỡ 11 px — khó đọc trên điện thoại* (thông tin) | **Tăng cỡ chữ** / **Chia 2 cột** |

### Xuất, phiên bản, YouTube

- **Xuất JPG** lưu đúng thiết kế lúc bấm, kể cả khi app đang tự lưu thay đổi vừa gõ; sửa tiếp trong lúc đang xuất thì
  phần sửa đó được lưu sau, không lẫn vào phiên bản vừa xuất.
- **Phiên bản & đăng → YouTube…** ở phiên bản muốn đặt → dán link / mã video → **Kiểm tra**: app hiện **kênh đăng**, **tên
  video**, **ảnh bìa hiện tại → ảnh phiên bản sẽ đặt**. Video thuộc kênh khác thì bị chặn; không xác nhận được kênh thì
  phải đánh dấu *"tôi đã kiểm tra đúng video"*. Chỉ đăng khi bấm **Đặt vN làm ảnh bìa video**. Chưa cấu hình OAuth
  YouTube: tải JPG lên YouTube Studio bằng tay.

![Xác nhận trước khi đặt ảnh bìa YouTube](anh/youtube_xac_nhan.jpg)

### Danh sách: tìm nhanh

Ô **Tìm theo tên bài hoặc ca sĩ** tìm **không cần dấu** (`mua chieu` thấy *Mưa Chiều*, `dem dong` thấy *Đêm Đông*). Mỗi
thẻ ghi tên bài – ca sĩ, **người sửa cuối**, lúc sửa và số phiên bản; ảnh bìa mới sửa nằm trước. (Ảnh bìa làm từ bản cũ
chưa ghi người sửa thì để trống.)

### Hai người cùng sửa một ảnh bìa

Người kia lưu trước thì app hiện dải đỏ *"Ảnh bìa vừa được … lưu trước. Phần bạn sửa vẫn còn trên màn hình nhưng chưa được
lưu"*, ngừng tự lưu và không cho xuất (để không ghi đè bản của họ). Chọn:

- **Lưu phần tôi sửa thành bản riêng**: tạo ảnh bìa mới *"… (bản của <tên bạn>)"* đúng như màn hình đang thấy (cùng ảnh
  gốc, mặt nạ, nền ghép), rồi mở bản đó; hoặc
- **Mở bản mới nhất**: bỏ phần mình sửa (app hỏi lại) và mở bản của người kia.

Phần mình sửa chỉ mất khi bạn chọn một trong hai. Đóng tab khi chưa lưu xong thì trình duyệt hỏi lại; hết phiên đăng nhập
giữa chừng: đăng nhập lại, mở ảnh bìa là app khôi phục thay đổi chưa kịp lưu.

## Việc của quản trị

- **Mẫu của kênh**: trong trình sửa, chỉnh một ảnh bìa đẹp → **Chữ & bố cục → Tùy chỉnh thêm → Lưu làm mẫu của kênh…**
  (đặt tên, chọn có làm mặc định không). Mẫu chỉ giữ **phong cách** (loại mẫu, bên chữ, tông màu, font, cỡ chữ, giãn dòng,
  trang trí, vị trí logo, hiệu ứng ca sĩ) — **không** giữ tên bài, ca sĩ, nhạc sĩ, danh sách bài, ảnh hay mặt nạ. Nhân viên
  chọn mẫu ở ô **Mẫu** khi tạo ảnh bìa. Nút **Mẫu của kênh** ở trang chủ: đặt / bỏ mặc định, đổi tên, xóa. Đổi mẫu hay mẫu
  mặc định **chỉ ảnh hưởng ảnh bìa tạo sau đó**; ảnh bìa cũ giữ nguyên.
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
- **Bật Gợi ý bố cục (Claude)**: trong trình sửa mở **Chữ & bố cục** → thẻ **✨ Gợi ý bố cục (Claude)** → dán khóa Claude API (`sk-ant-...`) → **Lưu khóa**;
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

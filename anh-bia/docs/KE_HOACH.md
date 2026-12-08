# Kế hoạch: công cụ làm ảnh bìa YouTube theo phong cách kênh "Nhạc Trịnh Tân Thời"

> **Tóm tắt.**
> - **Đề xuất:** làm thêm trang **Ảnh bìa** trong BOKIN MV Studio. Nhân viên tải ảnh nền lên, chọn 1 trong 6 bố cục có sẵn, gõ tên
>   bài / ca sĩ / danh sách bài, rồi xuất JPG.
> - **Nhận diện kênh được khóa sẵn:** font, màu ánh kim, gạch trang trí, logo.
> - **Công nghệ:**
>   - lõi canvas **Fabric.js 7** (MIT);
>   - font Google **OFL**, tự lưu trên máy chủ, đều đã kiểm tra đủ dấu tiếng Việt;
>   - không cần GPU, không thêm dịch vụ trả phí.
> - **Đã chạy thử** 2 bố cục (MV một bài, album 22 bài) và đạt yêu cầu (mục 5).
> - **Thời gian:** bản dùng được (GĐ0 + GĐ1) khoảng **2 tuần** cho 1 lập trình viên; đầy đủ kiểm tra tự động + gắn dự án thêm ~1 tuần.

## Trạng thái triển khai (08/12/2026)

> **Đổi kiến trúc:** theo yêu cầu của công ty, Ảnh bìa là **app riêng, tách khỏi BOKIN MV Studio** (thư mục `anh-bia/`):
> máy chủ, giao diện, dữ liệu, tài khoản và cổng chạy (8010) riêng; không dùng dự án / ảnh cảnh của BOKIN. Mục 6 bên dưới
> (kiến trúc "khu mới trong BOKIN") chỉ còn giá trị tham khảo. Cách cài, chạy: [`../README.md`](../README.md). Hướng dẫn
> nhân viên: [`HUONG_DAN.md`](HUONG_DAN.md).

**Đã làm GĐ1 + GĐ2** (mục 7), trừ phần gắn với dự án BOKIN (nút ở khu Bàn giao, lấy ảnh cảnh đã duyệt), và **thêm
"✨ Claude đề xuất"**: Claude xem ảnh nền + tên bài, đưa 3 phương án bố cục chữ đúng phong cách kênh, vẽ thử ngay trên ảnh;
bấm là dùng. Kèm nhận xét ảnh nền và prompt tạo lại ảnh nền tốt hơn.

| Ảnh MV một bài | Album, danh sách 2 cột |
|---|---|
| ![MV](anh/cong_cu_mv.jpg) | ![Album](anh/cong_cu_album.jpg) |

- **Mã** (trong `anh-bia/`):
  - giao diện `frontend/src/` (bộ vẽ `thumbnail/engine/` bằng Fabric.js 7.4);
  - máy chủ `backend/anhbia/` (FastAPI + SQLite), Claude ở `backend/anhbia/ai.py`;
  - danh mục mặc định `backend/anhbia/defaults/thumbnail_catalog.json`: 45 bài, 3 ca sĩ, 11 nhạc sĩ lấy từ tên video của
    kênh. Quản trị sửa trong app.
- **Kiểm thử:** `backend/tests/` (pytest, Claude và YouTube chạy trên máy giả lập); nghiệm thu giao diện
  `tools/nghiem_thu.js` (Playwright).
- **Khác kế hoạch:**
  - 6 bố cục ở mục 2.1 = 3 mẫu (MV một bài, MV + Sáng tác, Album) × chữ bên trái / phải. Album tự chọn 1 hay 2 cột, chọn tay
    được.
  - Xuống dòng tên bài bằng nút **⏎** giữa hai từ, không kéo thả.
  - Các dòng chữ xếp theo **nét mực thật** (đo bằng trình duyệt), không theo cỡ chữ. Lý do: Playfair Display đặt dấu thanh
    **chồng lên dấu mũ** (Ề, Ấ, Ổ…), cao hơn chữ hoa gần nửa cỡ chữ; xếp theo cỡ chữ thì dấu bị dòng viết tay phía trên
    che. Prata đặt dấu cạnh nhau, gọn hơn: chọn được ở **Tinh chỉnh → Chữ in hoa**.
  - Khối chữ cùng phía logo bắt đầu dưới logo. Khối chữ MV dừng trên vùng giờ video.
  - Claude **chỉ chọn tham số** (mẫu, bên chữ, tông, cách chia dòng, font trong bộ đã duyệt, độ sáng…); chữ vẫn do bộ vẽ của
    app vẽ, nên nhận diện kênh và dấu tiếng Việt không đổi. Claude không vẽ ảnh.
- **Tìm mặt:**
  - OpenCV Haar có sẵn, chạy CPU, 0,2–0,4 giây / ảnh;
  - trên 30 ảnh bìa của kênh: tìm đúng mặt ca sĩ chính 30/30, đúng bên 30/30, không nhận nhầm sau khi lọc.
- **Chưa làm:**
  - GĐ3: làm hàng loạt từ CSV, chữ sau tóc, chế độ *Thiết kế mẫu*, nhiều kênh;
  - nghiệm thu 20 ảnh thật với người thiết kế (mục 8): cần công ty làm;
  - chưa gọi Claude thật từ môi trường phát triển (không có khóa): đã kiểm bằng máy giả lập đúng định dạng Claude API.
- **Công ty cần gửi:** **logo gốc** PNG nền trong suốt. Logo mặc định tách từ ảnh bìa cũ nên độ phân giải thấp; quản trị
  thay ở trang chủ app → **Logo kênh**.

---|---|
| ![MV](anh/cong_cu_mv.jpg) | ![Album](anh/cong_cu_album.jpg) |

- **Mã:**
  - giao diện `frontend/src/thumbnail/` (bộ vẽ `engine/` bằng Fabric.js 7.4, tải riêng khi mở trang);
  - máy chủ `backend/bokin/thumbnails.py`, `thumbnail_routes.py`;
  - danh mục mặc định `backend/bokin/defaults/thumbnail_catalog.json`: 45 bài, 3 ca sĩ, 11 nhạc sĩ lấy từ tên video của kênh.
    Quản trị sửa trong app.
- **Kiểm thử:**
  - `backend/tests/test_thumbnails.py` (26 ca);
  - nghiệm thu giao diện `tools/nghiem_thu_anh_bia.js` (30 mục, Playwright).
- **Khác kế hoạch:**
  - 6 bố cục ở mục 2.1 = 3 mẫu (MV một bài, MV + Sáng tác, Album) × chữ bên trái / phải. Album tự chọn 1 hay 2 cột, chọn tay
    được.
  - Xuống dòng tên bài bằng nút **⏎** giữa hai từ, không kéo thả.
  - Các dòng chữ xếp theo **nét mực thật** (đo bằng trình duyệt), không theo cỡ chữ. Lý do: Playfair Display đặt dấu thanh
    **chồng lên dấu mũ** (Ề, Ấ, Ổ…), cao hơn chữ hoa gần nửa cỡ chữ; xếp theo cỡ chữ thì dấu bị dòng viết tay phía trên
    che. Prata đặt dấu cạnh nhau, gọn hơn: chọn được ở **Tinh chỉnh → Chữ in hoa**.
  - Khối chữ cùng phía logo bắt đầu dưới logo. Khối chữ MV dừng trên vùng giờ video.
- **Tìm mặt:**
  - OpenCV Haar có sẵn, chạy CPU, 0,2–0,4 giây / ảnh;
  - trên 30 ảnh bìa của kênh: tìm đúng mặt ca sĩ chính 30/30, đúng bên 30/30, không nhận nhầm sau khi lọc.
- **Chưa làm:**
  - GĐ3: làm hàng loạt từ CSV, chữ sau tóc, chế độ *Thiết kế mẫu*, nhiều kênh;
  - gói dự án `.bokin.zip` chưa mang theo ảnh bìa (sao lưu `scripts/backup.*` thì có);
  - nghiệm thu 20 ảnh thật với người thiết kế (mục 8): cần công ty làm.
- **Công ty cần gửi:** **logo gốc** PNG nền trong suốt. Logo mặc định tách từ ảnh bìa cũ nên độ phân giải thấp; quản trị
  thay ở trang Ảnh bìa → **Logo kênh**.

---

## 1. Kênh mẫu làm ảnh bìa thế nào

Đã tải và xem **30 video gần nhất** của kênh [@nhactrinhtanthoi](https://www.youtube.com/@nhactrinhtanthoi/videos)
(ngày 08/12/2026). Mô tả kênh: *"những tình khúc Trịnh Công Sơn quen thuộc được khoác lên màu sắc âm thanh mới qua những bản
phối mới bằng AI"*.

![8 ảnh bìa tiêu biểu của kênh](anh/kenh_mau.jpg)

| Hạng mục | Kênh đang làm | Số liệu (30 ảnh) |
|---|---|---|
| Loại ảnh | **MV một bài** (tên bài + ca sĩ / nhạc sĩ) và **Album / Liên khúc** (tiêu đề + danh sách 10–26 bài) | 17 MV, 13 album |
| Vị trí ca sĩ | Ca sĩ nửa người cầm micro một bên, chữ chiếm 40–50 % bên còn lại | ca sĩ trái 21, phải 9 |
| Tên bài | 2–4 dòng **xếp tầng**, xen kẽ chữ in hoa có chân tương phản cao (NƯỚC, NGÀ, ĐÔNG) và chữ viết tay hoa mỹ (Giọt, Mắt, Xưa) | hầu hết |
| Dòng nhỏ | Chữ in hoa có chân, **giãn chữ rất rộng**, có gạch ngang hai bên: `—— MV OFFICIAL ——`, `—— THÚY LAN ——`, `Sáng tác: NGUYỄN TÂM` | |
| Danh sách bài | Đánh số, chữ in hoa có chân, 1 cột (≤ 14 bài) hoặc 2 cột | 13 ảnh album |
| Hiệu ứng chữ | **Ánh kim** (bạc ánh tím / bạc ánh xanh / vàng champagne) + **phát sáng ngoài**, ngôi sao lấp lánh, nét lượn dưới tên bài | |
| Màu chủ đạo | Tím (các video mới nhất) → xanh đêm → vàng ấm phòng trà (các video ~2 tháng trước) | tím ≈ 13, xanh ≈ 11 (vài ảnh lẫn tím–xanh), vàng 6 |
| Logo | Logo "TT · Nhạc Trịnh Tân Thời" nhỏ ở một góc trên (phải hoặc trái) | |

**Vấn đề của cách làm hiện tại.** Chữ đang được AI vẽ luôn cùng ảnh nên có lỗi. Ví dụ ảnh album
[`5YXGagD8H-4`](https://www.youtube.com/watch?v=5YXGagD8H-4):
- danh sách ghi `GIỌT NƯỚC MẮT NG À` (tách chữ);
- tên bài bị lặp: `MƯA CHIỀU` ở số 5 và 20, `CHỜ ĐÔNG` ở số 1 và 25, `ĐÂU PHẢI BỞI MÙA THU` ở số 10 và 21.

Mỗi ảnh font hơi khác nhau, nên nhận diện kênh không đồng đều.

**Hướng của công cụ:** tách làm hai phần.
- **Ảnh nền:** AI tạo (Google Flow / Gemini như hiện nay), **không có chữ**, chừa trống một bên.
- **Chữ:** công cụ ghép chữ chuẩn chính tả, đúng font, đúng hiệu ứng của kênh.

---

## 2. Công cụ làm gì (phía nhân viên)

Luồng làm một ảnh, mục tiêu **≤ 3 phút**:

1. **Tải ảnh nền:**
   - kéo thả, dán (Ctrl+V), hoặc chọn ảnh cảnh đã duyệt của một dự án;
   - ảnh khác 16:9 thì công cụ cắt và cho kéo chọn vùng.
2. **Chọn mẫu:**
   - công cụ tìm vị trí mặt ca sĩ và **gợi ý sẵn** chữ bên trái hay bên phải;
   - gợi ý **tông màu** theo màu nền vùng đặt chữ (tím / xanh / vàng).
3. **Điền chữ:** các ô theo mẫu (mục 2.2). Ảnh xem trước cập nhật ngay.
4. **Chỉnh nhẹ (nếu cần):**
   - kéo / phóng to cả khối chữ, tăng giảm cỡ chữ;
   - chỉnh độ sáng phát sáng;
   - bật tắt ngôi sao / nét lượn;
   - đổi giữa các font trong **bộ font đã duyệt**.
5. **Kiểm tra & xuất:**
   - xem trước cỡ nhỏ như trên điện thoại;
   - công cụ tự cảnh báo lỗi (mục 2.3), rồi tải JPG xuống.

Nhân viên **không** tự chọn font ngoài bộ, không đổi màu tự do, không sửa mẫu: để giữ nhận diện kênh. Người có quyền
**Quản trị** mới vào chế độ *Thiết kế mẫu* (GĐ3).

### 2.1. Sáu mẫu bố cục ban đầu

![Sơ đồ 6 mẫu bố cục](anh/bo_cuc_mau.png)

| Mã | Mẫu | Ô chữ | Lấy từ ảnh kênh |
|---|---|---|---|
| M1 | MV một bài, chữ bên phải | Dòng nhỏ trên (`MV OFFICIAL`), Tên bài, Ca sĩ | Giọt Nước Mắt Ngà, Chờ Đông, Thu Sầu |
| M2 | MV một bài, chữ bên trái | (lật gương M1) | Sang Ngang, Đâu Phải Bởi Mùa Thu |
| M3 | MV + "Sáng tác" | Tên bài, `Sáng tác: …`, dòng nhỏ | Rong Rêu, Mưa Chiều, Để Nhớ Một Thời Ta Đã Yêu |
| A1 | Album, chữ phải, danh sách 2 cột | `Album`, Tiêu đề (`TÌNH CA Xưa`), Dòng phụ (`PHỐI MỚI AI …`), Danh sách | Tình Ca Xưa (5YXGagD8H-4) |
| A2 | Album, chữ trái, 1 cột (≤ 14 bài) | như A1 | Liên khúc Rong Rêu, Mưa Chiều |
| A3 | Album, chữ trái, 2 cột | như A1 | Liên khúc Chờ Đông, Mưa Chiều |

Mỗi mẫu đều **lật gương được**. Mẫu chừa sẵn **vùng giờ video** ở góc dưới phải: YouTube đè thời lượng lên đó.

### 2.2. Ô nhập chữ

- **Tên bài:**
  - gõ bình thường, ví dụ `Giọt nước mắt ngà`;
  - công cụ tự chia 2–4 dòng và **gợi ý xen kẽ** chữ viết tay / chữ in hoa giống kênh: *Giọt* · **NƯỚC** · *Mắt* · **NGÀ**;
  - mỗi từ là một nút: bấm để đổi kiểu *viết tay ⇄ in hoa*, kéo để đổi chỗ xuống dòng.
- **Ca sĩ / Sáng tác / Dòng nhỏ:** có danh sách gợi ý (ca sĩ, nhạc sĩ của công ty) để gõ đúng chính tả.
- **Danh sách bài:**
  - dán nhiều dòng, hoặc dán **mô tả YouTube có mốc giờ** (`00:00 Chờ Đông`): công cụ tự bỏ mốc giờ và đánh số;
  - tự chọn 1 / 2 cột và tự co cỡ chữ cho vừa khung.

### 2.3. Kiểm tra tự động trước khi xuất

- Chữ đè lên **mặt ca sĩ** (theo vị trí mặt đã phát hiện).
- Chữ nằm trong **vùng giờ video** (góc dưới phải) hoặc sát mép (< 24 px).
- Chữ quá nhỏ khi xem ở cỡ **168×94** (cỡ ở cột "Video tiếp theo") và **360×202** (điện thoại).
- **Tên bài trùng** trong danh sách album, tên bài không có trong danh mục bài hát công ty (gợi ý sửa).
- Tệp > 2 MB (không xảy ra với cài đặt mặc định).

### 2.4. Xuất

- **Ảnh JPG:**
  - mặc định **1920×1080** (~0,3 MB), tùy chọn 1280×720;
  - đạt yêu cầu YouTube: 16:9, rộng ≥ 640 px, JPG / PNG, **≤ 2 MB**. 2 MB là mức chắc chắn qua được mọi cách tải, kể cả
    tải từ điện thoại.
- **Tên tệp chuẩn:** `<ma-du-an>_<ten-bai>_bia_v<n>.jpg`.
- **Lưu thiết kế** dạng JSON (ảnh nền + chữ + mẫu). Mở lại để sửa chữ, không phải làm lại từ đầu. Mỗi lần xuất là một
  **phiên bản**.
- **(GĐ2)** Xuất **3 biến thể** (đổi màu / bố cục) để dùng *Thử nghiệm & So sánh* trong YouTube Studio (nếu kênh có tính năng
  này).
- **(GĐ2)** Đặt ảnh bìa cho video đã đăng qua API `thumbnails.set`. App đã có sẵn OAuth YouTube trong `backend/bokin/youtube.py`.

---

## 3. Bộ font đề xuất (đã kiểm tra dấu tiếng Việt)

Đã tải **27 font Google Fonts** (giấy phép **SIL OFL 1.1**: dùng thương mại, nhúng, tự lưu trên máy chủ đều được). Kết quả:
- cả 27 font có đủ **134/134** chữ có dấu tiếng Việt (kiểm tra bằng fontTools);
- đã in thử bằng chính tên bài của kênh để soát vị trí dấu chồng (Ấ, Ộ, Ủ, Ữ).

| Vai trò | Font chính | Dự phòng | Ghi chú |
|---|---|---|---|
| Tên bài — chữ in hoa có chân | **Playfair Display** (600–700) | Prata, Playfair Display SC | Tương phản nét dày–mảnh giống kênh nhất |
| Tên bài — chữ viết tay | **Great Vibes** | Pinyon Script, Alex Brush, Imperial Script | Great Vibes đậm, rõ dấu, gần chữ "Giọt", "Mắt" của kênh |
| Dòng nhỏ giãn chữ, ca sĩ, danh sách bài | **Cormorant SC** (SemiBold) | Playfair Display SC | Giãn chữ 300–400 |
| Nhãn phụ, chữ giao diện | Be Vietnam Pro | Montserrat | Font sans của người Việt thiết kế |

![Chữ in hoa có chân](anh/font_serif.jpg)
![Chữ viết tay](anh/font_script.jpg)

**Loại:**
- Lavishly Yours, WindSong: dấu khó đọc, nét quá rối ở cỡ nhỏ.
- Bodoni Moda, Cinzel, Marcellus, Parisienne, DM Serif Display: **không có** bộ ký tự tiếng Việt trên Google Fonts.

**Font Việt hóa thương mại** (UTM…, 1FTV…): nhiều font chỉ miễn phí cho cá nhân, hoặc Việt hóa từ font chưa rõ bản quyền.
Mặc định công cụ **chỉ dùng font OFL**. Quản trị có thể tải thêm font công ty đã mua (TTF / OTF / WOFF2), kèm ghi chú
giấy phép.

---

## 4. Dự án mã nguồn mở: chọn gì, bỏ gì

Số sao và giấy phép đọc ngày 08/12/2026 (GitHub, npm).

| Dự án | Giấy phép | Tình trạng | Dùng? | Lý do |
|---|---|---|---|---|
| [Fabric.js](https://github.com/fabricjs/fabric.js) 7.4 | MIT | ★31,6k, cập nhật liên tục | **Chọn — lõi canvas** | (1) **Trộn font trong một dòng chữ** (style từng ký tự), đúng kiểu "TÌNH CA *Xưa*". (2) Gradient + bóng đổ cho chữ. (3) Sửa chữ trực tiếp trên canvas. (4) Lưu / mở thiết kế dạng JSON (`toJSON` / `loadFromJSON`). (5) Xuất ảnh theo hệ số phóng. Đã chạy thử (mục 5). |
| [Konva](https://github.com/konvajs/konva) + react-konva | MIT | ★15,1k | Không | Hợp React hơn, nhưng mỗi đoạn chữ chỉ 1 font, không sửa chữ trực tiếp. Mẫu "xen kẽ 2 font" phải tự ghép nhiều mảnh. |
| [vue-fabric-editor](https://github.com/ikuaitu/vue-fabric-editor) (Kuaitu) | MIT | ★8,0k, đang cập nhật | Tham khảo | Trình sửa kiểu Canva đầy đủ trên Fabric, có mẫu, font, lớp. Nhưng viết bằng **Vue 3** (app dùng React), giao diện tiếng Trung là chính, quá nhiều tính năng. Học cách lưu mẫu JSON và cách nạp font. |
| [yft-design](https://github.com/dromara/yft-design) | MIT | ★1,7k | Tham khảo | Tương tự vue-fabric-editor (Vue 3 + Fabric). |
| [react-design-editor](https://github.com/salgum1114/react-design-editor) | MIT | ★1,7k | Không | React + Fabric nhưng hướng sơ đồ / quy trình, Fabric bản cũ. |
| [Polotno](https://polotno.com/) | **Thương mại** | — | Không | Trình sửa đẹp nhất (dựng trên Konva) nhưng giấy phép trả phí theo thời hạn, không kèm mã nguồn. |
| [Satori](https://github.com/vercel/satori) | MPL-2.0 | ★14,3k | Không | Đổi HTML/CSS → SVG trên máy chủ. Hiệu ứng chữ hạn chế. Render hàng loạt sẽ chạy chính bộ vẽ Fabric trong Chromium nền, cho ảnh giống hệt. |
| [Penpot](https://github.com/penpot/penpot) | MPL-2.0 | ★63k | Không | Nền tảng thiết kế kiểu Figma, quá nặng; mẫu không chuyển sang Fabric được. |
| [rembg](https://github.com/danielgatis/rembg) + [BiRefNet](https://github.com/ZhengPeng7/BiRefNet) | MIT / MIT | ★26k / ★4,5k | GĐ3 (tùy chọn) | Tách ca sĩ khỏi nền: đặt **chữ nằm sau tóc / vai** và kiểm tra chữ đè người. Chạy CPU trên máy chủ. |
| OpenCV (app đã có) + YuNet ([opencv_zoo](https://github.com/opencv/opencv_zoo)) | Apache-2.0 | | **Chọn** (GĐ2) | Tìm mặt ca sĩ → gợi ý trái / phải, cảnh báo chữ đè mặt. Hoặc MediaPipe Tasks Vision (Apache-2.0) chạy ngay trong trình duyệt. |
| [Fontsource](https://fontsource.org/) (`@fontsource/*`) | OFL-1.1 | | **Chọn** | Đóng gói font Google để tự lưu, không phụ thuộc mạng ngoài. |
| [@imgly/background-removal](https://github.com/imgly/background-removal-js) | **AGPL-3.0** | ★7,4k | Tránh | Ràng buộc AGPL. |
| BRIA RMBG-1.4 | Phi thương mại | | Tránh | Cấm dùng thương mại. |
| [Backstage](https://github.com/amajorai/backstage), [youtube-thumbnail-maker](https://github.com/paradite/youtube-thumbnail-maker) | AGPL-3.0 / MIT | ★5 / ★1 | Không | Dự án nhỏ, ít người dùng. Backstage còn kèm model tách nền phi thương mại. |

**Kết luận:** không có dự án nguồn mở nào làm sẵn đúng việc "mẫu ảnh bìa có khóa nhận diện cho nhân viên". Dựng một trang
gọn trên **Fabric.js** trong app hiện có là nhanh nhất và dễ bảo trì nhất. Các trình sửa kiểu Canva (vue-fabric-editor,
yft-design) chỉ dùng để tham khảo.

---

## 5. Bản thử kỹ thuật (đã chạy)

Mã: [`tools/anh_bia_thu_nghiem/`](../tools/anh_bia_thu_nghiem/README.md). Đã dùng:
- Fabric.js 7.4.0 trong Chromium không giao diện (cùng loại trình duyệt nhân viên dùng);
- font Playfair Display + Great Vibes + Cormorant SC;
- logo kênh đã tách nền.

Ảnh nền làm bằng cách **xóa chữ cũ** khỏi 2 ảnh bìa của kênh. Vệt mờ chỗ xóa là do cách làm nền thử, không phải do công cụ.

![Bản thử bố cục M1 (tông xanh)](anh/thu_nghiem_mv.jpg)
![Bản thử bố cục A3 (tông tím, 22 bài)](anh/thu_nghiem_album.jpg)

**Đã kiểm chứng:**
- Trộn chữ in + chữ viết tay **trong cùng một dòng** ("TÌNH CA *Xưa*"), dấu tiếng Việt đúng vị trí.
- Chữ ánh kim:
  - gradient dọc 5 điểm màu, theo bảng màu của từng tông;
  - **2 lớp phát sáng** (mỗi đối tượng Fabric chỉ có 1 bóng, nên chồng 2 bản).
- Ngôi sao lấp lánh, gạch hai bên dòng nhỏ, nét lượn: vẽ bằng hình Fabric, không cần ảnh ngoài.
- Tự co cỡ chữ theo bề ngang, co cả khối theo chiều cao. Danh sách 22 bài tự chia 2 cột, số thứ tự canh thẳng.
- **Dung lượng:** JPG 1280×720 ≈ **180 KB**, 1920×1080 ≈ **280 KB**.

**So sánh chữ viết tay** (trái Pinyon Script, phải Great Vibes). Great Vibes được chọn làm mặc định:

![So sánh Pinyon Script và Great Vibes](anh/so_sanh_pinyon_greatvibes.jpg)

**Giới hạn cần nói rõ:**
- **Ánh kim phẳng hơn:** chữ do AI vẽ có ánh kim 3D và lóa sáng phong phú hơn chữ vẽ bằng canvas.
  - Bù bằng lớp ánh sáng phụ, vài ảnh lóa sáng (PNG) đặt sẵn trong mẫu, và độ sáng chỉnh được.
  - Người thiết kế duyệt ở GĐ0 trên 10 ảnh nền thật.
  - Đổi lại: chữ **đúng chính tả 100 %**, đồng nhất, và sửa được trong vài giây.
- **Ba lưu ý khi viết bản thật** (ghi trong README bản thử):
  1. Fabric 7 đặt điểm neo mặc định ở tâm.
  2. Phải chờ font tải xong rồi xóa bộ đệm đo chữ.
  3. Khoảng cách dòng phải tính theo chiều cao thật của dấu chồng.

---

## 6. Kiến trúc

Làm thành **một khu mới trong BOKIN MV Studio**: dùng lại tài khoản, máy chủ LAN, kho dữ liệu và ảnh cảnh đã duyệt.
Không phải cài thêm gì trên máy nhân viên.

```
Trình duyệt (Chrome/Edge)                         Máy chủ (FastAPI, đang chạy)
┌──────────────────────────────────────┐          ┌───────────────────────────────────────────┐
│ Trang #/anh-bia (React)              │  HTTP    │ /api/thumbnails …   (thêm mới)            │
│  ├ Form ô chữ + chọn mẫu + tông màu  │ ───────► │  ├ lưu ảnh nền, thiết kế JSON, bản xuất   │
│  ├ Bộ vẽ (TypeScript thuần, Fabric 7)│          │  ├ tìm mặt (OpenCV YuNet)                 │
│  │   templates / layout / effects    │ ◄─────── │  ├ danh mục bài hát, ca sĩ, nhạc sĩ       │
│  └ Kiểm tra + xuất JPG (canvas)      │          │  └ (GĐ2) đặt ảnh bìa YouTube (youtube.py) │
└──────────────────────────────────────┘          └───────────────────────────────────────────┘
```

**Giao diện:** thêm `frontend/src/thumbnail/`.
- `ThumbnailStudio.tsx`: trang chính, đường dẫn `#/anh-bia` và `#/anh-bia/<id>`.
  - Lối vào: nút trên **Trang chủ** và nút *Làm ảnh bìa* ở khu **Bàn giao** của dự án (lấy sẵn ảnh cảnh đã duyệt, tên bài,
    ca sĩ).
- `engine/` (không phụ thuộc React, dùng lại cho render hàng loạt):
  - `templates.ts`: 6 mẫu;
  - `layout.ts`: xếp tầng, co chữ, chia cột;
  - `effects.ts`: ánh kim, phát sáng, ngôi sao, gạch;
  - `render.ts`: thiết kế JSON → canvas;
  - `checks.ts`: các kiểm tra mục 2.3.
- **Font:** đặt trong `frontend/public/fonts/` (WOFF2 + `OFL.txt`).
- **Build:** theo đúng quy ước của repo, `frontend/dist` build sẵn và commit, máy chủ không cần Node.js.

**Máy chủ:** thêm `backend/bokin/thumbnails.py` + các đường dẫn API. Lưu dữ liệu tại `data/thumbnails/<id>/`:
- `background.jpg`;
- `design.json`;
- `v<n>.jpg`.

Có `project_id` thì gắn với dự án. Sao lưu / khôi phục theo cơ chế sẵn có (`scripts/backup.*`).

**Mẫu là dữ liệu, không phải mã.** Thêm / sửa mẫu không phải build lại. Ví dụ mẫu M1:

```json
{
  "id": "mv-chu-phai",
  "name": "MV một bài — chữ bên phải",
  "size": [1280, 720],
  "mirrorable": true,
  "textBox": { "x": 760, "y": 118, "w": 460, "h": 572, "align": "center" },
  "slots": [
    { "key": "kicker", "label": "Dòng nhỏ trên", "default": "MV OFFICIAL", "font": "caps", "size": 30, "tracking": 380, "rules": true },
    { "key": "title", "label": "Tên bài", "kind": "stacked", "serifSize": 132, "scriptSize": 150, "minSize": 56, "maxLines": 4 },
    { "key": "swash", "kind": "ornament", "sparkle": true },
    { "key": "singer", "label": "Ca sĩ", "font": "caps", "size": 46, "tracking": 380, "rules": true }
  ],
  "logo": { "corner": "top-right", "width": 100 },
  "safeZones": [{ "name": "giờ video", "x": 1100, "y": 650, "w": 172, "h": 62 }]
}
```

**Tông màu** (bảng gradient + màu phát sáng) và **bộ font** khai báo một chỗ, gọi là *bộ nhận diện kênh*. Muốn làm cho kênh
khác thì thêm một bộ nhận diện mới (logo, màu, font, mẫu).

**Render hàng loạt (GĐ3):** Chromium nền đã có trong app (trình chạy Google Flow) chạy **chính bộ vẽ** `engine/`, nên ảnh
giống hệt ảnh nhân viên xem trên màn hình. Không dùng Pillow vẽ lại, vì sẽ lệch số đo chữ.

---

## 7. Lộ trình

Ước tính cho 1 lập trình viên quen React / FastAPI.

| Giai đoạn | Thời gian | Nội dung | Bàn giao |
|---|---|---|---|
| **GĐ0. Chốt nhận diện** | 2–3 ngày | Chốt bộ font, 3 tông màu, logo PNG nền trong suốt, nét lượn / lóa sáng. Người thiết kế duyệt 6 mẫu trên 10 ảnh nền thật (dùng bản thử). | Bộ nhận diện + 6 mẫu JSON đã duyệt |
| **GĐ1. Bản dùng được** | 8–10 ngày | Trang `#/anh-bia`: tải ảnh / dán / cắt 16:9, chọn mẫu + lật gương, ô chữ (tên bài xen kẽ in / viết tay bấm đổi), danh sách bài tự chia cột, 3 tông màu, kéo / phóng khối chữ, xem trước cỡ nhỏ, xuất JPG, lưu thiết kế + phiên bản. API lưu trữ. Font tự lưu. | Nhân viên làm được ảnh MV và album |
| **GĐ2. Thông minh + gắn quy trình** | 5–7 ngày | Tìm mặt → gợi ý trái / phải, cảnh báo đè mặt. Gợi ý tông màu theo ảnh. Kiểm tra mục 2.3. Danh mục bài / ca sĩ / nhạc sĩ. Dán mô tả có mốc giờ. Nút ở khu Bàn giao. 3 biến thể A/B. Đặt ảnh bìa cho video YouTube có sẵn. | Ít lỗi, ít thao tác |
| **GĐ3. Mở rộng (tùy chọn)** | 6–10 ngày | Làm hàng loạt từ CSV. Chữ sau tóc (rembg + BiRefNet). Chế độ *Thiết kế mẫu* cho quản trị. Nhiều kênh. Mẫu prompt ảnh nền AI "chừa chỗ chữ" gắn với bước tạo ảnh. | Quy mô nhiều kênh |

**Gợi ý prompt ảnh nền** (cho GĐ0, dùng ngay với Flow / Gemini):

> *…female singer holding a microphone, positioned on the left third of the frame, the right 45% is soft purple bokeh
> stage lights with empty dark space, cinematic, 16:9, **no text, no letters, no logo, no watermark***

---

## 8. Nghiệm thu

- Làm **20 ảnh bìa thật** (10 MV, 10 album) bằng công cụ, đặt cạnh ảnh hiện tại của kênh. Người thiết kế chấm "đúng nhận
  diện kênh" ≥ 8/10 mỗi ảnh.
- Thời gian trung bình **≤ 3 phút / ảnh** (tính từ lúc có ảnh nền). Đo bằng số liệu giờ làm sẵn có của app.
- **0 lỗi chính tả / dấu** trên 20 ảnh. Bộ kiểm thử tự động in tất cả chữ có dấu (Ấ…Ỵ) bằng từng font của bộ nhận diện.
- Ảnh xuất đúng 16:9, ≤ 2 MB. Mở lại thiết kế cũ, sửa tên bài, xuất lại được.

---

## 9. Rủi ro

| Rủi ro | Cách xử lý |
|---|---|
| Chữ canvas "phẳng" hơn chữ AI vẽ | Lớp sáng phụ, ảnh lóa sáng PNG, tinh chỉnh tông màu ở GĐ0 với người thiết kế. Có thể thêm 1–2 kiểu chữ "ánh kim đậm". |
| Ảnh nền AI để chữ đè lên chỗ rối (sân khấu sáng) | Mẫu prompt chừa chỗ chữ. Tùy chọn lớp tối mờ phía sau khối chữ. Cảnh báo độ tương phản. |
| Font Việt hóa không rõ bản quyền | Chỉ dùng OFL mặc định. Font công ty mua thì quản trị tải lên kèm giấy phép. |
| Nhân viên chỉnh lung tung, lệch nhận diện | Ô nhập cố định, chỉ chọn trong bộ font / màu đã duyệt, nút *Về mặc định*. |
| Fabric đổi phiên bản lớn (7 → 8) | Ghim phiên bản (`fabric@7.4.x`), bộ vẽ tách riêng `engine/` có kiểm thử chụp ảnh so sánh. |
| Logo hiện chỉ có bản cắt từ ảnh bìa | Công ty cung cấp logo gốc PNG nền trong suốt (≥ 400 px). |

---

## 10. Công ty cần chuẩn bị

1. **Logo kênh** bản gốc, PNG nền trong suốt.
2. **10–20 ảnh nền thật** không có chữ (đủ 3 tông màu, ca sĩ trái và phải) để duyệt mẫu ở GĐ0.
3. **Danh mục chuẩn chính tả:** tên bài, ca sĩ (Thúy Lan, Linh Anh, Lan Anh…), nhạc sĩ (Trịnh Công Sơn, Ngô Thụy Miên, Anh
   Bằng…).
4. Người thiết kế dành **~1 buổi** duyệt bộ font + 6 mẫu.
5. Quyết định font Việt hóa thương mại: có mua để dùng thêm hay chỉ dùng bộ OFL.

---

## Nguồn

- Kênh mẫu: <https://www.youtube.com/@nhactrinhtanthoi/videos> (30 video, ảnh `maxresdefault` 1280×720)
- Yêu cầu ảnh bìa YouTube: <https://support.google.com/youtube/answer/72431>
- Fabric.js: <https://github.com/fabricjs/fabric.js>, <https://www.npmjs.com/package/fabric>
- Konva: <https://github.com/konvajs/konva>
- vue-fabric-editor: <https://github.com/ikuaitu/vue-fabric-editor>; yft-design: <https://github.com/dromara/yft-design>
- Giấy phép Polotno: <https://polotno.com/legal/studio-license>
- Satori: <https://github.com/vercel/satori>; Penpot: <https://github.com/penpot/penpot>
- rembg: <https://github.com/danielgatis/rembg>; BiRefNet: <https://github.com/ZhengPeng7/BiRefNet>
- @imgly/background-removal: <https://github.com/imgly/background-removal-js>
- opencv_zoo (YuNet): <https://github.com/opencv/opencv_zoo>; MediaPipe: <https://github.com/google-ai-edge/mediapipe>
- Font Google (METADATA, OFL): <https://github.com/google/fonts>; Fontsource: <https://fontsource.org/>

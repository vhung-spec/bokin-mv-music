# Bản thử kỹ thuật: ghép chữ ảnh bìa bằng Fabric.js 7

Bản thử dùng một lần để kiểm chứng kế hoạch [`docs/KE_HOACH_ANH_BIA.md`](../../docs/KE_HOACH_ANH_BIA.md). Đây **không phải** mã của
công cụ thật (công cụ thật viết lại bằng TypeScript trong `frontend/src/thumbnail/`). Kết quả:
[`docs/anh_bia/thu_nghiem_mv.jpg`](../../docs/anh_bia/thu_nghiem_mv.jpg), [`thu_nghiem_album.jpg`](../../docs/anh_bia/thu_nghiem_album.jpg).

Bản thử đã kiểm chứng:
- trộn chữ in (Playfair Display) và chữ viết tay (Great Vibes) trong **một** dòng bằng style từng ký tự (`styles`);
- chữ ánh bạc bằng gradient dọc + 2 lớp phát sáng (Fabric chỉ có 1 `shadow` / đối tượng nên chồng 2 bản);
- tự co cỡ chữ theo bề ngang khung, co cả khối chữ theo chiều cao;
- danh sách bài tự chia 2 cột, số thứ tự canh phải;
- xuất JPG 1280×720 (~180 KB) và 1920×1080 (~280 KB), đều dưới giới hạn 2 MB của YouTube.

Ba điều cần nhớ khi viết bản thật:
1. Fabric 7 đổi điểm neo mặc định (`originX/originY`) thành **tâm**. Ảnh và chữ canh trái phải đặt rõ `originX: 'left', originY: 'top'`.
2. Phải chờ font tải xong (`document.fonts.load(...)`) rồi gọi `cache.clearFontCache()` trước khi tạo chữ, nếu không Fabric đo
   chữ bằng font thay thế và lệch vị trí.
3. Dấu chồng tiếng Việt (Ấ, Ổ, Ữ) cao hơn chữ hoa thường: khoảng cách dòng phải tính theo chiều cao thật, không theo cỡ chữ.

## Chạy lại

Cần Node.js và Chromium + Playwright (máy chủ phát triển có sẵn).

```bash
cd tools/anh_bia_thu_nghiem
npm init -y && npm install fabric@7.4.0
# Font (OFL) lấy từ https://github.com/google/fonts: ofl/playfairdisplay/PlayfairDisplay[wght].ttf,
# ofl/greatvibes/GreatVibes-Regular.ttf, ofl/pinyonscript/PinyonScript-Regular.ttf, ofl/cormorantsc/CormorantSC-SemiBold.ttf
# Ảnh: bg_single.jpg, bg_album.jpg (1280×720, không chữ), logo.png (nền trong suốt)
node run.cjs                       # → out_single.jpg, out_album.jpg, out_single2x.jpg
node run.cjs "Pinyon Script" _pinyon   # thử font viết tay khác
```

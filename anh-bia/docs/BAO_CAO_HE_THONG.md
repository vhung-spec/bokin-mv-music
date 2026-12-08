# Báo cáo hệ thống: App "Ảnh bìa" (tạo thumbnail YouTube cho kênh Nhạc Trịnh Tân Thời)

> Phiên bản 1.0.4 · 08/12/2026 · Mã nguồn: `github.com/vhung-spec/bokin-mv-music`, nhánh `claude/epic-bohr-tjjdh4`,
> thư mục `anh-bia/`. Báo cáo này viết để gửi một trợ lý AI khác (ChatGPT) rà soát và đề xuất tối ưu.

---

## 0. Yêu cầu gửi người rà soát

Bạn là kỹ sư phần mềm cấp cao kiêm nhà thiết kế UX. Hãy đọc báo cáo (và ảnh chụp đính kèm nếu có), rồi:

1. **Hệ thống**: chỉ ra điểm yếu về kiến trúc, hiệu năng, bảo mật, độ tin cậy, khả năng mở rộng, bảo trì. Ưu tiên
   những gì gây hại thật cho một đội 5–20 nhân viên làm ảnh bìa hằng ngày.
2. **Giao diện / trải nghiệm**: chỉ ra chỗ khó hiểu, thừa bước, dễ bấm nhầm, thiếu phản hồi, chưa tiện cho người không
   rành máy tính; đề xuất bố cục, luồng thao tác, tên nút (tiếng Việt) tốt hơn.
3. Với mỗi đề xuất ghi: **mức ưu tiên** (Cao / Vừa / Thấp), **lợi ích**, **công sức ước tính** (S / M / L), **rủi ro**,
   và **cách làm cụ thể** (file / hàm liên quan trong mục 4–5 nếu được).
4. Không đề xuất thay đổi "cho đẹp" mà không có lý do; nói rõ khi nào một đề xuất chỉ đáng làm nếu quy mô lớn hơn.
5. Mục 10 liệt kê các hạn chế đã biết — hãy xếp hạng lại chúng và bổ sung những gì còn thiếu.

Trả lời bằng tiếng Việt, dạng bảng + giải thích ngắn.

---

## 1. Mục đích và người dùng

- Kênh YouTube nhạc Trịnh / nhạc xưa phối mới bằng AI cần ảnh bìa **đồng bộ nhận diện**: ca sĩ một bên, khối chữ ánh kim
  phát sáng bên kia; tên bài xếp tầng xen kẽ **chữ viết tay** và **CHỮ IN HOA có chân**; dòng nhỏ "MV OFFICIAL", tên ca
  sĩ / "Sáng tác: …"; logo kênh góc trên; tránh góc dưới phải (YouTube đè thời lượng video).
- Người dùng: nhân viên dựng video (không phải designer). Mục tiêu: **tải ảnh nền lên → có ảnh bìa đúng phong cách
  trong 1–2 phút**, không phải mở Photoshop, chữ tiếng Việt luôn đúng dấu.
- Vai trò: **quản trị** (tài khoản, logo, danh mục, xóa hẳn), **người làm bìa** (tạo / sửa / xuất), **người duyệt**
  (chỉ xem).
- Chạy theo 2 cách: **máy chủ nội bộ** (Docker / Python, nhiều người dùng qua trình duyệt) và **app Windows** (AnhBia.exe,
  một người, không cần đăng nhập, chạy hoàn toàn trên máy).

## 2. Tính năng hiện có

| Nhóm | Tính năng |
|---|---|
| Tạo | Tải ảnh nền (JPG / PNG / WebP, tự thu về ≤ 2560 px, kiểm tỉ lệ ≤ 4:1, chặn ảnh > 40 MP), nhập tên bài / ca sĩ / nhạc sĩ; tự tìm mặt (OpenCV Haar) → tự đặt chữ phía không có mặt; tự gợi ý tông màu theo màu nền |
| Mẫu | 3 mẫu: **MV một bài**, **MV + Sáng tác**, **Album / Liên khúc** (danh sách bài 1–2 cột, dán mô tả YouTube có mốc giờ tự làm sạch) |
| Chữ | Tách tên bài thành 1–4 dòng xen kẽ viết tay / IN HOA, bấm từng từ đổi kiểu, nối / tách dòng; 3 tông ánh kim (Tím, Xanh đêm, Vàng phòng trà); cỡ chữ, **giãn dòng**, độ sáng, làm tối nền sau chữ, ngôi sao, nét lượn, gạch hai bên, vị trí logo |
| Font | 13 font in hoa + 18 font viết tay + 9 font dòng nhỏ (SIL OFL, đủ dấu tiếng Việt, đóng gói sẵn, chỉ tải font đang dùng); 8 bộ font phối sẵn; ô chọn font có xem trước bằng chính chữ trên ảnh |
| Bố cục | Xếp dòng theo **nét mực thật** (đo dấu tiếng Việt, nét hoa viết tay) → các dòng không chồng nhau; co chữ tự động cho vừa khung; kéo / phím mũi tên dời khối chữ, dời / phóng ảnh nền |
| Tách nền ca sĩ | ISNet (ONNX, CPU) chạy nền ở máy chủ ~1–3 s / ảnh; giữ ca sĩ sáng khi làm tối nền, viền sáng quanh ca sĩ, chữ nằm sau ca sĩ (tóc che chữ), **ghép ca sĩ lên nền mới** (ảnh tải lên, 8 nền vẽ bằng mã, hoặc "ảnh gốc làm mờ") và **dời / phóng / lật ca sĩ** |
| Kiểm tra trước khi xuất | Chữ đè mặt / đè người (theo mặt nạ từng điểm ảnh), chữ vào vùng giờ video, sát mép, chạm logo, hai dòng chồng nhau, tên bài quá nhỏ ở cỡ 168×94, nền sau chữ quá sáng, sai dấu so với danh mục bài / ca sĩ / nhạc sĩ, bài trùng, đường cắt ảnh gốc lộ ra khi dời ca sĩ; phần lớn có **nút sửa một chạm** |
| Xem trước | Khung chính 1280×720 + bản thu nhỏ cỡ điện thoại (360×202) và cột "Video tiếp theo" (168×94) có ô giờ giả |
| AI | **✨ Claude đề xuất**: gửi ảnh nền thu nhỏ + khung mặt + lưới vùng ca sĩ + tên bài + danh mục → 3 phương án bố cục (mỗi phương án vẽ thử ngay), nhận xét ảnh nền, prompt tiếng Anh để tạo lại ảnh nền; ~0,03–0,06 USD / lần, có ghi chi phí |
| Xuất | JPG 1920×1080 (hoặc 1280×720) ≤ 2 MB, tự hạ chất lượng; mỗi lần xuất là một phiên bản (v1, v2…); "Xuất 3 tông màu" cho thử A/B; đặt làm thumbnail YouTube qua API (nếu cấu hình OAuth) |
| Cộng tác | Tự lưu (debounce 800 ms, tuần tự), số phiên bản `rev` chống ghi đè (409 khi người khác vừa sửa), khôi phục thay đổi chưa lưu khi mất phiên; nhân bản ảnh bìa |
| Quản lý | Danh sách ảnh bìa (chưa có ô tìm kiếm); **thùng rác** 30 ngày (lấy lại / xóa hẳn / tự dọn); tài khoản + nhật ký thao tác; phiên đăng nhập lưu máy chủ (đăng xuất mọi máy); logo kênh, danh mục tên bài |

## 3. Kiến trúc

```
Trình duyệt (React 18 + Vite + TypeScript)
  ├─ Trang danh sách / thùng rác / tài khoản
  └─ Trình sửa ảnh bìa
       ├─ engine/ (không phụ thuộc React): design.ts (mô hình JSON), render.ts (Fabric.js 7 StaticCanvas),
       │  checks.ts (kiểm tra), brand.ts (font, tông màu), scenes.ts (nền vẽ bằng mã)
       └─ Vẽ & xuất JPG HOÀN TOÀN Ở TRÌNH DUYỆT; máy chủ chỉ lưu thiết kế JSON + tệp ảnh
            │  REST JSON + multipart, cookie phiên
            ▼
Máy chủ FastAPI (Python 3.12+, 1 tiến trình uvicorn)
  ├─ thumbnails.py  ảnh nền (Pillow, OpenCV tìm mặt), phiên bản, thùng rác, luồng dọn rác 6 giờ/lần
  ├─ segment.py     tách nền ONNX (onnxruntime CPU) — 1 luồng nền + hàng đợi, tự tải model, nhả RAM sau 10 phút
  ├─ ai.py          Claude API (SDK anthropic, structured output JSON schema), lưu kết quả + chi phí
  ├─ youtube.py     thumbnails.set qua OAuth refresh token
  ├─ auth.py        tài khoản scrypt, phiên trong bảng sessions, cookie HMAC, chặn đoán mật khẩu, kiểm Origin/Host
  ├─ db.py          SQLite (WAL), cột JSON dạng TEXT, thêm cột kiểu "ADDED_COLUMNS" thay cho migration
  └─ storage.py     ghi tệp nguyên tử (tmp + replace, thử lại khi Windows khóa tệp)
Dữ liệu: data/ = app.db + thumbnails/<id>/{nen.jpg, mat_na.png, nen_moi.jpg, v1.jpg…} + models/*.onnx

App Windows: PyInstaller (one-folder) + Inno Setup; launcher.py = bảng Tk nhỏ (trạng thái, nút Mở / Thoát),
  mở Edge/Chrome chế độ --app, chọn cổng trống, mutex chống chạy 2 lần, tự tắt sau 15 phút không có tab nào ping.
```

**Vì sao vẽ ở trình duyệt:** font, glow, gradient ánh kim cho kết quả giống hệt bản xem trước; máy chủ nhẹ (không cần
Chromium / GPU). Đổi lại: xuất 3 tông = vẽ 3 lần ở máy nhân viên, và không làm hàng loạt từ máy chủ được (chưa cần).

### Mô hình thiết kế (lưu ở cột `design`, ví dụ rút gọn)

```json
{
  "v": 1, "template": "mv-credit", "side": "right", "theme": "tim",
  "fields": { "kicker": "MV OFFICIAL", "title": [[{"text":"Một","style":"script"}],[{"text":"Cõi","style":"serif"}]],
              "singer": "", "creditLabel": "Sáng tác:", "composer": "Trịnh Công Sơn", "tracks": [], "columns": "auto" },
  "style": { "serif": "playfair", "script": "great-vibes", "caps": "cormorant-sc", "textScale": 1, "lineGap": 1,
             "glow": 1, "shade": 0.25, "sparkle": true, "swash": true, "rules": true, "logo": "auto" },
  "offset": { "x": 0, "y": 0 }, "bg": { "zoom": 1, "x": 0, "y": 0 },
  "person": { "keep": true, "dim": 0, "rim": 0, "behind": false, "swap": true, "scene": "tim-bokeh",
              "x": 120, "y": 0, "scale": 1.1, "flip": false }
}
```

Thiết kế cũ mở lại được: trình sửa bổ sung trường thiếu bằng giá trị mặc định (`migrate()` trong ThumbEditor.tsx).

### Thứ tự vẽ một ảnh bìa (render.ts → `renderDesign`)

1. Ảnh nền (cắt "phủ kín" theo zoom / dời) — hoặc nền mới nếu ghép ca sĩ.
2. Lớp làm tối riêng nền (ca sĩ vẽ lại phía trên), lớp làm tối gradient phía sau chữ.
3. Ca sĩ đã tách nền (ảnh nền cắt theo mặt nạ PNG) + viền sáng (2 bóng Fabric), đã dời / phóng / lật quanh chân.
4. Khối chữ: `stack()` dựng từng dòng, đo nét mực bằng `measureText` (actualBoundingBox), co từng dòng cho vừa bề ngang,
   co cả khối cho vừa chiều cao, xếp dòng sau dưới nét mực thấp nhất của dòng trước + khoảng giãn dòng.
   Mỗi chữ = 2 đối tượng (bản phát sáng mờ + bản gradient ánh kim có bóng).
5. Ca sĩ vẽ đè lần nữa nếu "chữ nằm sau ca sĩ"; 6. logo.
Kết quả trả về vị trí từng khối chữ (khung nét mực) → `runChecks()` dùng để cảnh báo.

## 4. Mã nguồn (số dòng)

| Phần | Tệp chính (dòng) |
|---|---|
| Máy chủ (~2.700 dòng Python) | thumbnails.py 811, segment.py 469, ai.py 356, auth.py 353, routes.py 279, main.py 226, db.py 178, storage.py 104, config.py 83, youtube.py 67 |
| Giao diện (~4.000 dòng TS/TSX/CSS) | ThumbEditor.tsx 796, engine/render.ts 643, styles.css 599, engine/scenes.ts 349, ThumbList.tsx 301, AiSuggest.tsx 253, engine/brand.ts 245, engine/checks.ts 205, thumbApi.ts 188, engine/design.ts 159, PersonCard.tsx 149, thumb.css 147, UsersPage.tsx 125, auth.tsx 109, TitleEditor.tsx 85, FontPicker.tsx 62 |
| App Windows | desktop/launcher.py 416, smoke_test.py 84, installer.iss, anhbia.spec |
| Kiểm thử | backend/tests (81 test pytest), tools/nghiem_thu.js (49 mục nghiệm thu bằng Playwright trên app thật) |

Thư viện: FastAPI, uvicorn, Pillow, NumPy, OpenCV headless, onnxruntime, anthropic, httpx; React 18.3, Fabric.js 7.4,
Vite 5, TypeScript 5.6, @fontsource (font OFL).

## 5. API (REST, tiền tố `/api`)

- Hệ thống: `GET /ping` (tab còn mở — app Windows dùng để tự tắt), `GET /health`, `GET /settings`.
- Đăng nhập: `GET /auth/me`, `POST /auth/setup` (tạo quản trị lần đầu), `POST /auth/login`, `POST /auth/logout`.
- Tài khoản (quản trị): `GET/POST /users`, `PATCH /users/{id}`, `POST /users/{id}/logout-all`, `GET /audit`.
- Ảnh bìa `/thumbnails`: `GET ""` (danh sách + số trong thùng rác), `POST ""` (tạo từ tệp), `GET/PUT/DELETE /{id}`
  (PUT kèm `base_rev`, 409 nếu cũ), `POST /{id}/background`, `POST /{id}/export` (nhận JPG đã vẽ + thiết kế),
  `GET /{id}/versions/{n}/download`, `POST /{id}/duplicate`, `POST /{id}/youtube`, `POST /{id}/cutout`,
  `POST|DELETE /{id}/backdrop`, `POST /{id}/suggest` (Claude).
- Thùng rác: `GET|DELETE /thumbnails/trash`, `POST /{id}/restore`, `DELETE /{id}/purge`.
- Cấu hình chung: `GET|PUT /thumbnails/catalog`, `GET /thumbnails/brand`, `POST|DELETE /thumbnails/brand/logo`,
  `GET /thumbnails/{youtube,ai,segment}-status`, `PUT /thumbnails/ai-key`.
- Tệp: `GET /media/{path}` (kiểm quyền), còn lại trả giao diện SPA.

## 6. Dữ liệu

SQLite 1 tệp, WAL. Bảng:
- `thumbnails` (id, name, background, bg_width, bg_height, faces JSON, design JSON, hints JSON, versions JSON, youtube
  JSON, ai JSON, cutout JSON, backdrop, rev, deleted, deleted_at, deleted_by, created_by, created_at, updated_at)
- `users` (scrypt), `sessions` (id, user_id, expires_at, last_seen, user_agent, ip), `audit`.

Mảng (versions, youtube…) lưu JSON trong một cột; mọi thay đổi = đọc–sửa–ghi cả bản ghi kèm tăng `rev`.

## 7. Bảo mật đã làm

- Mật khẩu scrypt (n=2^14), khóa 5 phút sau nhiều lần sai; cookie httpOnly, SameSite=Lax, Secure khi HTTPS, ký HMAC;
  phiên lưu máy chủ (thu hồi được), đổi mật khẩu / khóa tài khoản thu hồi mọi phiên.
- Chặn ghi từ trang web lạ (kiểm `Origin`); bản Windows (tắt đăng nhập) chỉ nghe 127.0.0.1 và kiểm `Host` (chống DNS
  rebinding); từ chối chạy tắt đăng nhập trên địa chỉ không phải loopback.
- Giới hạn kích thước tệp tải lên, chặn ảnh quá nhiều điểm ảnh trước khi giải mã (bom giải nén), ghi tệp nguyên tử.
- Khóa Claude chỉ ở máy chủ (biến môi trường hoặc tệp quyền 600), trình duyệt không thấy.
- Phân quyền 3 vai trò; nhật ký thao tác.

## 8. Hiệu năng đo được

| Mục | Số liệu |
|---|---|
| Gói JS giao diện | 1 tệp 527 KB (170 KB gzip) — Fabric.js chiếm phần lớn, chưa tách chunk |
| CSS | 74 KB (14 KB gzip) |
| Thư mục build (gồm font woff/woff2) | 5,3 MB; font chỉ tải khi dùng |
| Tách nền ISNet | ~1 s suy luận, 2–3 s cả đọc / ghi ảnh (CPU 4 nhân); RAM thêm ~0,9 GB khi đang dùng |
| Claude đề xuất | 15–60 s, 0,03–0,06 USD / lần |
| Xuất JPG 1920×1080 | vài trăm ms ở máy văn phòng (chưa đo chính thức) |
| App Windows | bộ cài 75 MB, bản portable 107 MB (gồm onnxruntime, OpenCV; model 171 MB tải lần đầu) |
| Vẽ lại khi kéo chữ | mỗi thay đổi thiết kế vẽ lại toàn bộ canvas trong `requestAnimationFrame` + chạy kiểm tra (chưa đo FPS) |

## 9. Kiểm thử và phát hành

- CI GitHub Actions: pytest máy chủ; build giao diện và **so khớp `frontend/dist` đã commit** với bản build mới;
  workflow Windows: PyInstaller → smoke test (thư mục dữ liệu tên tiếng Việt, tải model, tách nền thật) → kiểm bảng Tk →
  cài im lặng vào đường dẫn có dấu → smoke test lại → đóng gói bộ cài Inno Setup.
- Nghiệm thu 49 mục bằng Playwright trên app chạy thật (tạo, tách nền, Claude giả lập, bố cục, kiểm tra chính tả, xuất,
  album, nhân bản, không tràn ngang ở 1366×768 / 1920×1080, không lỗi console).
- Chưa có kiểm thử đơn vị cho engine giao diện (render / checks) và chưa có kiểm thử so ảnh (visual regression).

## 10. Hạn chế đã biết / câu hỏi mở

1. **ThumbEditor.tsx 796 dòng**: một component giữ quá nhiều trạng thái (thiết kế, lưu, xung đột, tách nền, chế độ kéo,
   xuất…); khó bảo trì. Chưa có **hoàn tác / làm lại (Ctrl+Z)** trong trình sửa (chỉ có "về thiết kế trước" sau khi áp
   dụng phương án Claude).
2. Vẽ lại toàn bộ canvas mỗi thay đổi; kiểm tra chữ đè người đọc lại điểm ảnh mỗi lần — có thể chậm trên máy yếu khi kéo.
3. Gói JS một khối 527 KB; chưa tách trang danh sách / tài khoản khỏi trình sửa.
4. Giao diện chỉ tối ưu cho máy tính (≥ 1366 px); chưa có bố cục điện thoại / máy tính bảng.
5. Thanh bên phải dài (Claude, Mẫu, Chữ, Ca sĩ, Tinh chỉnh, Xuất) → phải cuộn nhiều; chưa có nhóm thu gọn / tab.
   Ô chọn font bật ra trong khung cuộn nên có thể bị che một phần.
6. Hai người cùng sửa một ảnh bìa: người sau bị dừng tự lưu và phải tải lại (khóa lạc quan), chưa có gộp thay đổi hay
   báo "đang có người khác mở".
7. SQLite + JSON trong cột: ổn cho vài chục nghìn ảnh bìa, một máy chủ; không chia sẻ nhiều máy chủ được. Thêm cột kiểu thủ
   công (`ADDED_COLUMNS`), chưa có công cụ migration.
8. Tách nền chạy 1 luồng tuần tự: nhiều người tải ảnh cùng lúc thì xếp hàng; ISNet còn hở tóc / micro ở ảnh khó
   (BiRefNet đẹp hơn nhưng ~13 s và 6,5 GB RAM).
9. Ghép ca sĩ lên nền khác màu có thể lộ viền màu nền cũ ở tóc (chưa có xử lý tràn màu / decontaminate).
10. Dời / thu nhỏ ca sĩ làm lộ đường cắt nếu ảnh gốc cắt ngang đầu / vai (hiện chỉ cảnh báo).
11. App Windows **chưa ký số** → SmartScreen cảnh báo khi cài; bộ cài 75 MB; chưa có tự cập nhật.
12. Chưa có làm hàng loạt (nhiều bài một lúc từ danh sách), chưa có thư viện mẫu do quản trị tự tạo / khóa bố cục.
13. Chưa có số liệu sử dụng (thời gian làm một bìa, tỉ lệ dùng phương án Claude, CTR sau khi đăng) để biết tính năng nào
    đáng đầu tư.
14. Không có kiểm thử đơn vị engine và kiểm thử so ảnh → sửa bố cục dễ làm hỏng mẫu cũ mà không ai biết.
15. Truy cập bằng bàn phím / trình đọc màn hình mới ở mức cơ bản (khung xem trước có phím, nút có aria-pressed).

## 11. Luồng làm việc điển hình của nhân viên

1. Danh sách ảnh bìa → **Làm ảnh bìa mới** → chọn ảnh nền, gõ tên bài, ca sĩ (gợi ý từ danh mục) → **Tạo**.
2. Trình sửa mở: chữ đã đặt sẵn phía trống, tông màu đã gợi ý, máy chủ tách nền ca sĩ trong vài giây.
3. (Tùy chọn) **✨ Đề xuất bố cục** → chọn 1 trong 3 phương án.
4. Sửa tên bài / kiểu chữ từng từ, chọn mẫu, bộ font; (tùy chọn) ghép ca sĩ lên nền có sẵn, dời ca sĩ.
5. Xem khung **Kiểm tra** + 2 bản thu nhỏ → bấm nút sửa nếu có cảnh báo.
6. **Xuất JPG** (tự tải về) hoặc **Xuất 3 tông màu**; (tùy chọn) đặt làm thumbnail YouTube.

## 12. Ảnh chụp giao diện (đính kèm trong gói)

| Tệp | Nội dung |
|---|---|
| 01_danh_sach.jpg | Trang danh sách ảnh bìa |
| 02_trinh_sua_mv.jpg | Trình sửa, mẫu MV một bài, khung kiểm tra |
| 03_claude_de_xuat.jpg | Thẻ ✨ Claude đề xuất với 3 phương án vẽ thử |
| 04_tach_nen_vien_sang.jpg | Tách nền: làm tối nền giữ ca sĩ, viền sáng |
| 05_nen_co_san_doi_ca_si.jpg | Ghép ca sĩ lên nền có sẵn, dời / thu nhỏ ca sĩ |
| 06_the_ca_si.png | Thẻ Ca sĩ: bảng nền có sẵn, cỡ / lật / về chỗ cũ |
| 07_chon_font.jpg | Bộ font phối sẵn + ô chọn font có xem trước |
| 08_kiem_tra_chinh_ta.jpg | Cảnh báo sai dấu theo danh mục + nút sửa |
| 09_album.jpg | Mẫu Album / Liên khúc, danh sách 2 cột |
| 10_trinh_sua_1366.jpg | Trình sửa ở màn hình 1366×768 |
| 11_tai_khoan.jpg | Trang tài khoản + nhật ký |
| 12_ket_qua_xuat.jpg | Một ảnh bìa đã xuất |

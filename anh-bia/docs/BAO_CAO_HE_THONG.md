# Báo cáo hệ thống: App "Ảnh bìa" (tạo thumbnail YouTube cho kênh Nhạc Trịnh Tân Thời)

> Phiên bản 1.1.0 · 08/12/2026 (đã làm hai đợt theo bản rà soát — xem **mục 13**) · Mã nguồn: `github.com/vhung-spec/bokin-mv-music`, nhánh `claude/epic-bohr-tjjdh4`,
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
| Quản lý | Danh sách ảnh bìa có **tìm không dấu** theo tên bài / ca sĩ, người sửa cuối; **Mẫu của kênh** (quản trị); **thùng rác** 30 ngày (lấy lại / xóa hẳn / tự dọn); tài khoản + nhật ký thao tác; phiên đăng nhập lưu máy chủ (đăng xuất mọi máy); logo kênh, danh mục tên bài |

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
  `POST|DELETE /{id}/backdrop`, `POST /{id}/suggest` (Claude, chờ kết quả), `POST /{id}/suggest-jobs` +
  `GET /{id}/suggest-jobs/{job}` (Claude chạy nền, hỏi trạng thái), `GET /{id}/versions/{n}` (phiên bản + thiết kế đã
  xuất), `POST /{id}/youtube/preview` (kênh / video / ảnh trước khi đặt), `POST /{id}/fork` (lưu bản nháp thành ảnh
  bìa riêng khi xung đột; 412 `{need}` nếu cần gửi kèm tệp ảnh đang xem).
- Mẫu của kênh: `GET|POST /thumbnails/templates`, `PATCH|DELETE /thumbnails/templates/{id}` (quản trị); `POST ""` nhận
  `template_id`.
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
| Vẽ lại khi kéo chữ | trong lúc kéo chỉ vẽ lại khung chính; kiểm tra + 2 ảnh xem trước chạy khi nhả chuột. Số đo trước / sau ở mục 13 |

## 9. Kiểm thử và phát hành

- CI GitHub Actions: pytest máy chủ; build giao diện và **so khớp `frontend/dist` đã commit** với bản build mới;
  workflow Windows: PyInstaller → smoke test (thư mục dữ liệu tên tiếng Việt, tải model, tách nền thật) → kiểm bảng Tk →
  cài im lặng vào đường dẫn có dấu → smoke test lại → đóng gói bộ cài Inno Setup.
- Nghiệm thu 49 mục bằng Playwright trên app chạy thật (tạo, tách nền, Claude giả lập, bố cục, kiểm tra chính tả, xuất,
  album, nhân bản, không tràn ngang ở 1366×768 / 1920×1080, không lỗi console).
- Chưa có kiểm thử đơn vị cho engine giao diện (render / checks) và chưa có kiểm thử so ảnh (visual regression).

## 10. Hạn chế đã biết / câu hỏi mở

> Cập nhật 1.1.0: đã xử lý **hoàn tác / làm lại** (1), **độ trễ kéo** (2), **thanh bên dài + ô font bị che** (5), **hai người
> cùng sửa** — nay giữ bản nháp và cho lưu thành bản riêng (6), **mẫu do quản trị tạo** (12, chưa có khóa bố cục / làm hàng
> loạt), **kiểm thử đơn vị** cho lịch sử / tự lưu / cảnh báo (14, chưa có so ảnh). Chi tiết ở mục 13. Phần còn lại giữ nguyên.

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

## 13. Đã làm theo bản rà soát (đợt 1 + 2, phiên bản 1.1.0)

### Đợt 1

| Việc | Đã làm | Tệp chính |
|---|---|---|
| Bố cục gọn | Thanh trên: ← Danh sách, tên, **Đã lưu / Đang lưu… / Chưa lưu được** (+ Thử lại), ↶ ↷, **Phiên bản & đăng ▾**, nút chính **Xuất JPG**. Ảnh ~2/3 trái (giữ xem trước 168×94 có ô giờ giả + điện thoại); phải 3 mục **Nội dung / Chữ & bố cục / Ảnh & ca sĩ**, mỗi mục cuộn riêng, chuyển mục không mất gì (giữ mounted, chỉ `hidden`). Bộ chữ xem trước bằng chính tên bài; sửa từng từ, giãn dòng, trang trí nằm trong **Tùy chỉnh thêm**. Danh sách font đặt `position: fixed` theo cửa sổ, tự mở lên khi gần đáy, đi theo khi cuộn, dùng được bàn phím (↑ ↓ Home End PgUp PgDn Enter Esc). 1366×768: thấy tên bài, ca sĩ, ảnh, Xuất JPG không cuộn trang | `ThumbEditor.tsx`, `PersonCard.tsx`, `PublishPanel.tsx`, `FontPicker.tsx`, `thumb.css` |
| Màu thật | Mặc định không phủ gì; **Xem vùng đã tách** hiện nhãn "lớp này không có trong ảnh xuất" + **Xem ảnh thật**; lớp trợ giúp là phần tử DOM riêng, không bao giờ vào JPG | `ThumbEditor.tsx`, `PersonCard.tsx` |
| Hoàn tác / làm lại | `History<T>`: nhóm `drag:<n>` gộp cả lần kéo; gõ / thanh trượt gộp trong 1,2 s; đổi bộ chữ, nút sửa cảnh báo, dùng gợi ý AI = 1 bước; việc mới sau hoàn tác xóa nhánh làm lại; 100 bước / ảnh bìa, nhớ 20 ảnh bìa gần nhất; lịch sử bỏ khi thiết kế trên máy chủ khác bản cuối của lịch sử. Ctrl+Z / Ctrl+Y ở cửa sổ, **trong ô nhập để trình duyệt tự hoàn tác** (không phá bộ gõ tiếng Việt). Đổi ảnh gốc / nền tải lên (không khôi phục đúng tệp được) → báo rõ và bắt đầu lịch sử mới | `engine/history.ts` |
| Xuất chính xác | Lúc bấm: chép thiết kế + tài nguyên, vẽ JPG ngay (chờ font, ảnh, logo, mặt nạ), **giữ chỗ trong hàng ghi** (`Saver.serial`) — các thay đổi trước lúc bấm lưu trước, sau lúc bấm lưu sau; cùng một thiết kế vào JPG và vào bản ghi phiên bản. Mỗi lần bấm một `export_key`; máy chủ gặp lại khóa thì trả đúng phiên bản cũ (kiểm **trước** `base_rev`) → bấm đúp, mạng đứt rồi gửi lại không ra phiên bản trùng; tự gửi lại khi lỗi mạng / 502–504. Giữ 2 cỡ và giới hạn 2 MB. **Xuất 3 tông màu**, **Đặt làm ảnh bìa YouTube** tách khỏi nút Xuất | `engine/saver.ts`, `ThumbEditor.tsx`, `thumbnails.py add_version` |
| YouTube | Hộp xác nhận: **Kiểm tra** → kênh đã cấp quyền (`channels?mine=true`, không được thì theo `channel_name` trong cấu hình), tên + kênh của video (`videos`, không được thì oEmbed), ảnh bìa hiện tại → ảnh phiên bản sẽ đặt. Video kênh khác: chặn. Không xác nhận được: phải tick "tôi đã kiểm tra". Quyền kiểm ở máy chủ như cũ (người duyệt 403) | `youtube.py`, `routes.py /youtube/preview`, `PublishPanel.tsx` |

### Đợt 2

| Việc | Đã làm | Tệp chính |
|---|---|---|
| Cảnh báo có chỗ + cách sửa | Nêu dòng nào (Tên bài, Tên ca sĩ, Dòng chữ nhỏ, Sáng tác…) và chỗ nào: *"Tên bài chạm ô thời lượng video (góc dưới phải)"* → **Dời chữ lên** (dời vừa đủ); *sát mép* → **Dời chữ vào trong** (tính cả ô thời lượng sau khi dời — một lần bấm hết cả hai); đè mặt / người → đổi bên hoặc **Đặt chữ sau ca sĩ** (nút phụ). Sai dấu → **Sửa thành "…"** hoặc **Giữ cách viết** (lưu `spellOk`, không nhắc lại). Album: *Tiêu đề album nhỏ* tách riêng khỏi *Danh sách bài … khó đọc* (thông tin, nút **Chia 2 cột**) | `engine/checks.ts` |
| Mẫu của kênh | Quản trị lưu mẫu từ thiết kế đang mở; máy chủ lọc theo danh sách trắng (`clean_preset`): loại mẫu, bên chữ (auto/trái/phải), tông, font, cỡ, giãn dòng, trang trí, logo, chữ cố định (MV OFFICIAL, "Sáng tác:"…), hiệu ứng ca sĩ — **không** giữ tên bài, danh sách bài, ca sĩ, nhạc sĩ, ảnh, mặt nạ. Lúc tạo ảnh bìa chép mẫu vào cột `preset` → đổi / xóa mẫu hay đổi mặc định chỉ ảnh hưởng ảnh bìa tạo sau. Ảnh bìa cũ (không có `preset`) giữ mặc định cũ | `thumbnails.py`, `routes.py /templates`, `ThumbList.tsx`, `design.ts applyPreset` |
| Tìm kiếm | Ô **Tìm theo tên bài hoặc ca sĩ**, bỏ dấu cả đ/Đ, mọi từ phải có; thẻ hiện tên bài – ca sĩ, **người sửa cuối** (`updated_by`, dữ liệu cũ để trống — không lấy người tạo), lúc sửa, số phiên bản; mới sửa trước | `ThumbList.tsx matches`, `thumbnails.py list_items` |
| Hai người cùng sửa | Giữ `base_rev` + 409. Khi 409: ngừng tự lưu, **giữ bản nháp trên màn hình** (và trong `sessionStorage`), dải báo ai lưu, lúc nào. **Lưu phần tôi sửa thành bản riêng** = `POST /{id}/fork` với đúng JSON đang xem + tag `?v=` của ảnh gốc / mặt nạ / nền đang xem; máy chủ thấy tệp đã đổi thì trả 412 `{need}` và trình duyệt gửi kèm chính các ảnh đang hiển thị. **Mở bản mới nhất** hỏi lại rồi mới bỏ nháp | `ThumbEditor.tsx`, `thumbnails.py fork` |
| AI | Claude chỉ chạy khi bấm; chạy nền (`suggest-jobs`, tối đa 2 việc song song), giao diện hỏi trạng thái mỗi giây: *Đang gửi… / Đang chờ lượt… / Claude đang xem ảnh…*; vẫn sửa bình thường. Kết quả ghi `basis` (tag ảnh gốc, tên bài, ca sĩ, loại mẫu lúc gửi); khác bản hiện tại → *"làm cho bản trước (ảnh gốc / nội dung đã đổi)"*, không bao giờ tự áp; bấm dùng chỉ lấy bố cục / màu / font, giữ chữ đang có. Mặt nạ tách nền về muộn của ảnh gốc cũ bị bỏ (so URL ảnh nền) | `ai.py`, `AiSuggest.tsx`, `ThumbEditor.tsx` |
| Độ trễ kéo | Đo trước bằng `tools`-style Playwright (khung hình rAF + PerformanceObserver longtask) rồi tách `performance.measure` cho `render`, `checks`, `previews`, `personMap`. Thắt cổ chai: album — dò cỡ chữ danh sách bài tạo hàng trăm `FabricText` chỉ để đo mỗi khung hình. Sửa: nhớ kết quả đo (xóa khi font nạp xong), trong lúc kéo chỉ vẽ khung chính (kiểm tra + 2 ảnh xem trước chạy khi nhả chuột), `personMap` nhớ theo mặt nạ / ảnh / phóng-dời ảnh / vị trí-cỡ-lật ca sĩ | `engine/render.ts`, `ThumbEditor.tsx` |

### Độ trễ kéo: số đo

Máy đo: máy ảo Linux, Intel Xeon 2,1 GHz, 4 lõi; Chromium 158 không giao diện (Playwright); cửa sổ 1366×768; kéo khối chữ
60 bước × 16 ms (`perf.cjs`, chạy được trên cả bản cũ và bản mới). "Tác vụ dài" = tổng thời gian các tác vụ > 50 ms trong lúc
kéo (càng gần 0 càng mượt).

| Ca | Bản cũ: khung hình p95 / tác vụ dài | Bản mới: khung hình p95 / tác vụ dài | Bản mới: vẽ mỗi lần (p50 / p95) |
|---|---|---|---|
| Thường (máy chủ không tách nền) | 33 ms / 51 ms | 33 ms / **0 ms** | 15 / 21 ms |
| Có mặt nạ ca sĩ | 33 ms / 0–53 ms | 33 ms / **0 ms** | 18 / 27 ms |
| Album 16 bài | 67–83 ms / **3 172–3 649 ms** | 33 ms / **0–58 ms** | 20–22 / 33 ms (trước: 56 / 65 ms) |
| Thường, **máy chủ đang tách nền trên cùng máy** | — | 33–50 ms / 620–800 ms | vẽ chậm lại vì ONNX dùng hết lõi CPU |
| như trên, `[segment] threads = -1` (nửa số lõi) | — | 33 ms / 180 ms | tách nền 2,0 → 2,7 s |

Bản Windows (app và trình duyệt cùng máy) từ nay tạo cấu hình với `threads = -1`. Máy đã cài trước: thêm dòng đó vào mục
`[segment]` của `config.toml`. Kiểm tra (`runChecks`) chỉ 1–3 ms nên không phải thắt cổ chai.

### Kiểm thử

- `pytest`: 92 đạt (thêm `tests/test_quy_trinh.py`: khóa xuất chống trùng, người sửa cuối, mẫu của kênh, lưu bản riêng
  có / không gửi kèm tệp, xem trước YouTube + chặn người duyệt, AI chạy nền, mở thiết kế cũ, chưa đăng nhập 401, số luồng).
- `npm run test:unit` (mới, chạy trong CI): 18 ca — lịch sử hoàn tác, tự lưu / xuất trong lúc lưu / 409 / mất mạng / gửi
  lại, tìm không dấu, AI về muộn, cảnh báo có chỗ + nút sửa, mẫu.
- Nghiệm thu Playwright `tools/nghiem_thu.js` (viết lại cho giao diện mới): 81 mục trên bản nhiều người (đăng nhập) và
  bản một máy (tắt đăng nhập, như AnhBia.exe), Claude + YouTube giả lập. Thời gian **tự động** từ lúc chọn ảnh tới khi có
  JPG: ~2 giây (máy làm hết, không có thời gian đọc / nghĩ của người) — **chưa đo với nhân viên thật**.

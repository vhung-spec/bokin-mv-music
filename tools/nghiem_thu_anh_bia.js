// Nghiệm thu GIAO DIỆN "Ảnh bìa YouTube" (Playwright, Chromium):
//
//  - Trang chủ có lối vào #/anh-bia; tạo ảnh bìa bằng cách chọn tệp ảnh nền → mở trình sửa
//  - Tìm mặt ca sĩ → gợi ý đặt chữ phía bên kia; font tiếng Việt nạp đủ; bản xem trước cỡ nhỏ
//  - Mẫu MV đơn: gõ tên bài → chia dòng xen kẽ viết tay / IN HOA; ca sĩ; kiểm tra tự động (sai dấu theo danh mục, có nút sửa)
//  - Xuất JPG 1920×1080 ≤ 2 MB, lưu phiên bản; "Xuất 3 tông màu" thêm 3 phiên bản
//  - Mẫu Album: dán mô tả YouTube có mốc giờ → danh sách bài sạch, tự chia 2 cột khi dài
//  - Mẫu MV + nhạc sĩ; nhân bản; tải lại trang vẫn giữ thiết kế (tự lưu)
//  - (khi có mã dự án) khu Bàn giao: làm ảnh bìa từ ảnh cảnh đã duyệt, danh sách ảnh bìa của dự án
//  - Không tràn ngang ở 1366×768 và 1920×1080; ghi lỗi console
//
// Cần: app chạy TẮT đăng nhập (hoặc đã đăng nhập sẵn).
// Chạy: node tools/nghiem_thu_anh_bia.js <base_url> <ảnh nền ca sĩ một bên .jpg> <thư mục ảnh> [tệp kết quả .json] [mã dự án]
const { chromium } = require('playwright');
const fs = require('fs');

const [base, bgPath, out, resPath, pid] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const res = { kiem: [], loi_console: [], anh: [] };
const ok = (what, cond, detail) => {
  res.kiem.push({ kiem: what, dat: !!cond, ...(detail !== undefined ? { chi_tiet: detail } : {}) });
  console.log((cond ? '  ĐẠT   ' : '  CHƯA  ') + what + (detail !== undefined && !cond ? `  [${JSON.stringify(detail)}]` : ''));
};

(async () => {
  const b = await chromium.launch();
  const page = async (w, h) => {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, acceptDownloads: true });
    const p = await ctx.newPage();
    p.on('console', (m) => m.type() === 'error' && res.loi_console.push(m.text()));
    p.on('pageerror', (e) => res.loi_console.push(String(e)));
    return p;
  };
  const shot = async (p, name) => {
    await p.waitForTimeout(600);
    await p.screenshot({ path: `${out}/${name}.jpg`, type: 'jpeg', quality: 85 });
    res.anh.push(`${name}.jpg`);
  };
  const noOverflow = (p) => p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  const text = (p) => p.evaluate(() => document.body.innerText);
  const ready = async (p) => {
    await p.waitForSelector('.stage canvas');
    await p.waitForFunction(() => !document.querySelector('.stage-wait'), null, { timeout: 30000 });
    await p.waitForTimeout(500);
  };
  const thumbId = (p) => p.evaluate(() => location.hash.split('/')[2]);
  const api = (p, url) => p.evaluate((u) => fetch(u).then((r) => r.json()), url);
  const card = (p, h) => p.locator('.thumb-panel .card', { has: p.locator(`h3:text-is("${h}")`) });
  const waitSaved = async (p, id, pred) => {
    for (let i = 0; i < 30; i++) {
      const r = await api(p, `/api/thumbnails/${id}`);
      if (pred(r)) return r;
      await p.waitForTimeout(300);
    }
    return api(p, `/api/thumbnails/${id}`);
  };

  const p = await page(1536, 864);

  // ---------------- lối vào
  await p.goto(base + '/');
  await p.waitForSelector('a[href="#/anh-bia"]');
  ok('Trang chủ có nút "Ảnh bìa YouTube"', /Ảnh bìa YouTube/.test(await p.textContent('a[href="#/anh-bia"]')));
  await p.click('a[href="#/anh-bia"]');
  await p.waitForSelector('text=Làm ảnh bìa mới');
  await shot(p, '01_danh_sach');

  // ---------------- tạo từ tệp
  await p.fill('.drop input:not([type=file])', 'Mưa Chiều');
  await p.setInputFiles('.drop input[type=file]', bgPath);
  await p.waitForFunction(() => /#\/anh-bia\/.+/.test(location.hash), null, { timeout: 20000 });
  await ready(p);
  const id = await thumbId(p);
  let rec = await waitSaved(p, id, (r) => r.design);
  ok('Tạo ảnh bìa từ tệp → mở trình sửa, có thiết kế mặc định', !!rec.design, { id });
  ok('Tìm thấy mặt ca sĩ trên ảnh nền', rec.faces.length >= 1, rec.faces);
  const face = rec.faces[0];
  const expectSide = face ? (face.x + face.w / 2 < 0.5 ? 'right' : 'left') : 'right';
  ok('Chữ tự đặt phía không có mặt ca sĩ', rec.design.side === expectSide, { side: rec.design.side, face });
  ok('Tên bài từ ô tên được điền sẵn vào tiêu đề', JSON.stringify(rec.design.fields.title).includes('Mưa') || rec.name === 'Mưa Chiều', rec.design.fields.title);
  const fontsOk = await p.evaluate(() => ['Great Vibes', 'Playfair Display', 'Cormorant SC'].every((f) => document.fonts.check(`60px "${f}"`, 'Mưa Chiều Ngày Xưa')));
  ok('Font viết tay / serif / caps đã nạp (có dấu tiếng Việt)', fontsOk);
  ok('Có 2 bản xem trước nhỏ (trang chủ / gợi ý)', (await p.$$('.previews figure canvas')).length >= 2);

  // ---------------- MV đơn: tiêu đề + ca sĩ + kiểm tra
  const chu = card(p, 'Chữ');
  const titleInput = chu.locator('.title-editor input').first();
  await titleInput.fill('Giọt Nước Mắt Ngà');
  await chu.locator('label:has-text("Ca sĩ") input').fill('Thúy Lan');
  await p.waitForTimeout(400);
  const chips = await chu.locator('.word-chip').evaluateAll((xs) => xs.map((x) => x.className.replace('word-chip', '').trim()));
  ok('Tiêu đề 4 từ → 4 dòng xen kẽ viết tay / IN HOA', chips.length === 4 && chips[0] !== chips[1] && chips[1] !== chips[2], chips);
  await chu.locator('.word-chip').nth(1).click();
  await p.waitForTimeout(300);
  const chips2 = await chu.locator('.word-chip').evaluateAll((xs) => xs.map((x) => x.className.replace('word-chip', '').trim()));
  ok('Bấm vào từ đổi kiểu chữ', chips2[1] !== chips[1], chips2);
  await chu.locator('.word-chip').nth(1).click();
  await p.check('text=Hiện khung mặt / vùng giờ');
  await p.waitForTimeout(500);
  const t1 = await text(p);
  ok('Kiểm tra tự động: không lỗi chặn với bố cục chuẩn', !(await p.$('.checks li.error')), t1.match(/Kiểm tra[\s\S]{0,300}/)?.[0]);
  await shot(p, '02_mv_don');

  // sai dấu theo danh mục → cảnh báo + nút sửa
  await titleInput.fill('Mua Chieu');
  await p.waitForTimeout(600);
  const warnTxt = await p.$$eval('.checks li', (xs) => xs.map((x) => x.textContent));
  const hasFix = warnTxt.some((t) => /Mưa Chiều/.test(t));
  ok('Gõ "Mua Chieu" → cảnh báo sai dấu, gợi ý "Mưa Chiều"', hasFix, warnTxt);
  if (hasFix) {
    await p.locator('.checks li', { hasText: 'Mưa Chiều' }).locator('button').first().click();
    await p.waitForTimeout(400);
    ok('Bấm nút sửa → tiêu đề thành "Mưa Chiều"', (await titleInput.inputValue()) === 'Mưa Chiều', await titleInput.inputValue());
  }
  await shot(p, '03_kiem_tra_chinh_ta');

  // ---------------- xuất
  const before = (await api(p, `/api/thumbnails/${id}`)).versions.length;
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 30000 }).catch(() => null), p.click('.thumb-panel .card:has(h3:text-is("Xuất")) button.primary')]);
  rec = await waitSaved(p, id, (r) => r.versions.length > before);
  const v = rec.versions[rec.versions.length - 1];
  ok('Xuất JPG 1920×1080, ≤ 2 MB, lưu phiên bản', v && v.width === 1920 && v.height === 1080 && v.bytes <= 2 * 1024 * 1024, v);
  ok('Trình duyệt tải tệp JPG về', !!dl && /\.jpe?g$/i.test(dl.suggestedFilename()), dl && dl.suggestedFilename());
  if (v) {
    const head = await p.evaluate((u) => fetch(u).then(async (r) => ({ type: r.headers.get('content-type'), n: (await r.arrayBuffer()).byteLength })), v.url);
    ok('Ảnh phiên bản đọc lại được (image/jpeg)', /jpeg/.test(head.type || '') && head.n === v.bytes, head);
    const pg2 = await b.newPage();
    await pg2.goto(base + v.url);
    await pg2.screenshot({ path: `${out}/04_ket_qua_mv.jpg`, type: 'jpeg', quality: 90, fullPage: false });
    await pg2.close();
    res.anh.push('04_ket_qua_mv.jpg');
  }
  await p.click('text=Xuất 3 tông màu');
  rec = await waitSaved(p, id, (r) => r.versions.length >= before + 4);
  ok('"Xuất 3 tông màu" thêm 3 phiên bản (tím / xanh / vàng)', rec.versions.length === before + 4, rec.versions.map((x) => x.n));
  const themes = await p.evaluate(async (u) => (await (await fetch(u)).json()).versions.length, `/api/thumbnails/${id}`);
  ok('Danh sách phiên bản hiện đủ', (await p.$$('.versions li')).length === themes, themes);

  // ---------------- MV + nhạc sĩ
  await p.click('.thumb-panel .card:has(h3:text-is("Mẫu")) .seg.wrap button:nth-child(2)');
  await p.waitForTimeout(400);
  await card(p, 'Chữ').locator('label:has-text("Nhạc sĩ") input').fill('Anh Bằng');
  await p.waitForTimeout(500);
  ok('Mẫu "MV + nhạc sĩ" có ô nhạc sĩ, không lỗi chặn', !(await p.$('.checks li.error')));
  await shot(p, '05_mv_nhac_si');

  // ---------------- Album: dán mô tả YouTube
  await p.click('.thumb-panel .card:has(h3:text-is("Mẫu")) .seg.wrap button:nth-child(3)');
  await p.waitForTimeout(400);
  const ta = card(p, 'Chữ').locator('textarea');
  await ta.fill('');
  const desc = [
    'Danh sách bài hát:', '00:00 Mưa Chiều', '04:12 1. Giọt Nước Mắt Ngà', '08:40 Chiều Mưa Biên Giới', '13:05 - Đắp Mộ Cuộc Tình',
    '17:30 Sầu Tím Thiệp Hồng', '21:58 Nỗi Buồn Hoa Phượng', '26:20 Duyên Phận', '30:45 Tình Lỡ', '35:10 Hai Lối Mộng',
    '39:30 Lan Và Điệp', '44:02 Người Tình Không Đến', '48:15 Chuyện Tình Không Dĩ Vãng', '52:40 Đêm Nguyện Cầu', '57:05 Ai Cho Tôi Tình Yêu',
  ].join('\n');
  await ta.focus();
  await p.evaluate((txt) => {
    const el = document.querySelector('.thumb-panel textarea');
    const dt = new DataTransfer();
    dt.setData('text/plain', txt);
    el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
  }, desc);
  await p.waitForTimeout(600);
  const tracks = (await ta.inputValue()).split('\n').filter(Boolean);
  ok('Dán mô tả có mốc giờ → 14 bài, bỏ mốc giờ / số thứ tự', tracks.length === 14 && !tracks.some((t) => /\d\d:\d\d|^\d+\.|^-/.test(t)) && tracks[1] === 'Giọt Nước Mắt Ngà', tracks);
  const colsTxt = await card(p, 'Chữ').locator('.muted.small', { hasText: ' bài' }).last().textContent();
  ok('14 bài → tự chia 2 cột', /2 cột/.test(colsTxt), colsTxt);
  await shot(p, '06_album');

  // ---------------- tự lưu + tải lại
  rec = await waitSaved(p, id, (r) => r.design && r.design.template === 'album' && r.design.fields.tracks.filter(Boolean).length === 14);
  ok('Tự lưu thiết kế (mẫu album, 14 bài)', rec.design.template === 'album', rec.design.template);
  await p.reload();
  await ready(p);
  ok('Tải lại trang vẫn giữ mẫu album', /Tiêu đề album/.test(await text(p)));

  // ---------------- nhân bản
  await p.click('text=Nhân bản');
  await p.waitForFunction((old) => location.hash.split('/')[2] !== old, id, { timeout: 15000 });
  await ready(p);
  const id2 = await thumbId(p);
  const rec2 = await api(p, `/api/thumbnails/${id2}`);
  ok('Nhân bản → ảnh bìa mới cùng thiết kế, chưa có phiên bản', rec2.design && rec2.design.template === 'album' && rec2.versions.length === 0, { id2 });

  // ---------------- khu Bàn giao của dự án (nếu có): làm ảnh bìa từ ảnh cảnh đã duyệt
  if (pid) {
    await p.goto(`${base}/#/p/${pid}/ban-giao`);
    const cardH = p.locator('section.card', { has: p.locator('h3:text-is("Ảnh bìa YouTube")') });
    await cardH.waitFor({ timeout: 20000 });
    ok('Bàn giao: có thẻ "Ảnh bìa YouTube"', await cardH.isVisible());
    await shot(p, '08_ban_giao_the_anh_bia');
    const btn = cardH.locator('button', { hasText: 'Làm ảnh bìa từ ảnh cảnh này' });
    if (await btn.count()) {
      await btn.click();
      await p.waitForFunction(() => /#\/anh-bia\/.+/.test(location.hash), null, { timeout: 20000 });
      await ready(p);
      const r = await api(p, `/api/thumbnails/${await thumbId(p)}`);
      ok('Làm ảnh bìa từ ảnh cảnh: gắn dự án, tên bài lấy từ dự án', r.project_id === pid && !!r.scene_id && !!(r.hints.title || r.name), { name: r.name, hints: r.hints });
      await shot(p, '09_tu_anh_canh');
      await p.goto(`${base}/#/p/${pid}/ban-giao`);
      await cardH.waitFor();
      await p.waitForTimeout(800);
      ok('Bàn giao: hiện ảnh bìa của dự án', (await cardH.locator('a[href^="#/anh-bia/thb_"]').count()) >= 1);
    } else ok('Bàn giao: dự án có cảnh đã duyệt ảnh để làm nền', false);
  }

  // ---------------- danh sách + kích thước màn hình
  await p.goto(base + '/#/anh-bia');
  await p.waitForSelector('.thumb-card');
  ok('Danh sách hiện các ảnh bìa đã làm', (await p.$$('.thumb-card')).length >= 2);
  for (const [w, h] of [[1366, 768], [1920, 1080]]) {
    const q = await page(w, h);
    await q.goto(`${base}/#/anh-bia/${id}`);
    await ready(q);
    ok(`Trình sửa không tràn ngang ở ${w}×${h}`, await noOverflow(q));
    await shot(q, `07_trinh_sua_${w}`);
    await q.close();
  }

  ok('Không có lỗi console', res.loi_console.length === 0, res.loi_console.slice(0, 5));
  await b.close();
  const pass = res.kiem.filter((k) => k.dat).length;
  console.log(`\n${pass}/${res.kiem.length} mục đạt`);
  if (resPath) fs.writeFileSync(resPath, JSON.stringify(res, null, 2));
  process.exit(pass === res.kiem.length ? 0 : 1);
})().catch((e) => {
  console.error(e);
  process.exit(2);
});

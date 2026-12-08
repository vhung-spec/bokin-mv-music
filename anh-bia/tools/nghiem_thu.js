// Nghiệm thu GIAO DIỆN app "Ảnh bìa YouTube" (app riêng, anh-bia/) — Playwright, Chromium:
//
//  - Lần đầu mở: tạo tài khoản quản trị (hoặc đăng nhập bằng ANHBIA_USER / ANHBIA_PASS); app tắt đăng nhập thì bỏ qua
//  - Tạo ảnh bìa bằng tệp ảnh nền + tên bài / ca sĩ / nhạc sĩ → mở trình sửa
//  - Tìm mặt ca sĩ → gợi ý đặt chữ phía bên kia; font tiếng Việt nạp đủ; bản xem trước cỡ nhỏ
//  - ✨ Claude đề xuất: 3 phương án có ảnh vẽ thử; bấm dùng → thiết kế đổi + tự lưu; hoàn tác; prompt ảnh nền
//  - Mẫu MV đơn: gõ tên bài → chia dòng xen kẽ viết tay / IN HOA; kiểm tra tự động (sai dấu theo danh mục, có nút sửa)
//  - Xuất JPG 1920×1080 ≤ 2 MB, lưu phiên bản; "Xuất 3 tông màu" thêm 3 phiên bản
//  - Mẫu Album: dán mô tả YouTube có mốc giờ → danh sách bài sạch, tự chia 2 cột khi dài
//  - Mẫu MV + nhạc sĩ; nhân bản; tải lại trang vẫn giữ thiết kế (tự lưu)
//  - Trang Tài khoản + nhật ký (quản trị); không tràn ngang ở 1366×768 và 1920×1080; ghi lỗi console
//
// Claude: chạy máy chủ app với [claude] base_url trỏ tới máy giả lập (backend/tests/mock_services.py) và
// ANTHROPIC_API_KEY bất kỳ — hoặc khóa thật (tốn ~0,04 USD mỗi lần đề xuất).
// Chạy: node anh-bia/tools/nghiem_thu.js <base_url> <ảnh nền ca sĩ một bên .jpg> <thư mục ảnh> [tệp kết quả .json]
const { chromium } = require('playwright');
const fs = require('fs');

const [base, bgPath, out, resPath] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const res = { kiem: [], loi_console: [], anh: [] };
const ok = (what, cond, detail) => {
  res.kiem.push({ kiem: what, dat: !!cond, ...(detail !== undefined ? { chi_tiet: detail } : {}) });
  console.log((cond ? '  ĐẠT   ' : '  CHƯA  ') + what + (detail !== undefined && !cond ? `  [${JSON.stringify(detail)}]` : ''));
};

(async () => {
  const b = await chromium.launch();
  let state; // phiên đăng nhập dùng lại cho các cửa sổ sau
  const page = async (w, h) => {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, acceptDownloads: true, ...(state ? { storageState: state } : {}) });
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

  // ---------------- mở app: tạo quản trị lần đầu / đăng nhập
  await p.goto(base + '/');
  await p.waitForSelector('text=/Làm ảnh bìa mới|Tạo tài khoản quản trị|Đăng nhập/');
  const t0 = await text(p);
  let authOn = false;
  if (/Tạo tài khoản quản trị/.test(t0)) {
    authOn = true;
    await shot(p, '00_tao_quan_tri');
    await p.fill('label:has-text("Tên hiển thị") input', 'Quản trị');
    await p.fill('label:has-text("Tên đăng nhập") input', 'quantri');
    await p.fill('label:has-text("Mật khẩu") >> nth=0 >> input', 'matkhau-nghiem-thu');
    await p.fill('label:has-text("Nhập lại mật khẩu") input', 'matkhau-nghiem-thu');
    await p.click('button:has-text("Tạo tài khoản và vào")');
  } else if (/Đăng nhập/.test(t0) && !/Làm ảnh bìa mới/.test(t0)) {
    authOn = true;
    await p.fill('label:has-text("Tên đăng nhập") input', process.env.ANHBIA_USER || '');
    await p.fill('label:has-text("Mật khẩu") input', process.env.ANHBIA_PASS || '');
    await p.click('button:has-text("Đăng nhập")');
  }
  await p.waitForSelector('text=Làm ảnh bìa mới', { timeout: 15000 });
  state = await p.context().storageState();
  ok('Mở app → trang danh sách ảnh bìa' + (authOn ? ' (sau khi đăng nhập)' : ''), true);
  await shot(p, '01_danh_sach');

  // ---------------- tạo từ tệp (kèm tên bài / ca sĩ / nhạc sĩ)
  const nf = p.locator('.drop .new-fields input');
  await nf.nth(0).fill('Mưa Chiều');
  await nf.nth(1).fill('Thúy Lan');
  await nf.nth(2).fill('Anh Bằng');
  await p.setInputFiles('.drop input[type=file]', bgPath);
  await p.waitForFunction(() => /#\/sua\/.+/.test(location.hash), null, { timeout: 20000 });
  await ready(p);
  const id = await thumbId(p);
  let rec = await waitSaved(p, id, (r) => r.design);
  ok('Tạo ảnh bìa từ tệp → mở trình sửa, có thiết kế mặc định', !!rec.design, { id });
  ok('Tìm thấy mặt ca sĩ trên ảnh nền', rec.faces.length >= 1, rec.faces);
  const face = rec.faces[0];
  const expectSide = face ? (face.x + face.w / 2 < 0.5 ? 'right' : 'left') : 'right';
  ok('Chữ tự đặt phía không có mặt ca sĩ', rec.design.side === expectSide, { side: rec.design.side, face });
  ok('Tên bài / ca sĩ / nhạc sĩ nhập lúc tạo được điền sẵn', JSON.stringify(rec.design.fields.title).includes('Mưa') && rec.design.fields.singer === 'Thúy Lan' && rec.design.fields.composer === 'Anh Bằng', { title: rec.design.fields.title, hints: rec.hints });
  const fontsOk = await p.evaluate(() => ['Great Vibes', 'Playfair Display', 'Cormorant SC'].every((f) => document.fonts.check(`60px "${f}"`, 'Mưa Chiều Ngày Xưa')));
  ok('Font viết tay / serif / caps đã nạp (có dấu tiếng Việt)', fontsOk);
  ok('Có 2 bản xem trước nhỏ (trang chủ / gợi ý)', (await p.$$('.previews figure canvas')).length >= 2);

  // ---------------- ✨ Claude đề xuất
  const ai = p.locator('.ai-card');
  const st = await api(p, '/api/thumbnails/ai-status');
  ok('Claude API đã cấu hình ở máy chủ', st.configured, st);
  const themeBefore = (await api(p, `/api/thumbnails/${id}`)).design.theme;
  await ai.locator('button.primary').click();
  await ai.locator('.ai-props li').nth(2).waitFor({ timeout: 120000 });
  await p.waitForFunction(() => document.querySelectorAll('.ai-props img').length === 3, null, { timeout: 15000 });
  const props = await ai.locator('.ai-props li b').allTextContents();
  ok('Claude đề xuất: 3 phương án, mỗi phương án có ảnh vẽ thử', props.length === 3, props);
  const prevOk = await p.evaluate(() => Array.from(document.querySelectorAll('.ai-props img')).every((im) => im.naturalWidth === 480 && im.naturalHeight === 270));
  ok('Ảnh vẽ thử đúng khung 16:9 (480×270)', prevOk);
  rec = await api(p, `/api/thumbnails/${id}`);
  ok('Kết quả lưu ở ảnh bìa (mục ai), không đổi thiết kế', rec.ai && rec.ai.last && rec.ai.last.result.proposals.length === 3 && rec.design.theme === themeBefore, rec.ai && rec.ai.calls);
  await shot(p, '02a_claude_de_xuat');
  const want = rec.ai.last.result.proposals[1];
  await ai.locator('.ai-props li').nth(1).locator('button:has-text("Dùng phương án này")').click();
  rec = await waitSaved(p, id, (r) => r.design.theme === want.theme && r.design.template === want.template);
  ok('Bấm "Dùng phương án này" → thiết kế đổi theo phương án, tự lưu', rec.design.theme === want.theme && rec.design.template === want.template
    && JSON.stringify(rec.design.fields.title) === JSON.stringify(want.title_lines) && rec.design.style.serif === want.serif_font, { theme: rec.design.theme, template: rec.design.template });
  await shot(p, '02b_dung_phuong_an');
  await ai.locator('button:has-text("Về thiết kế trước")').click();
  rec = await waitSaved(p, id, (r) => r.design.theme === themeBefore && r.design.template === 'mv');
  ok('"Về thiết kế trước" → trả lại thiết kế cũ', rec.design.theme === themeBefore && rec.design.template === 'mv', rec.design.theme);
  await ai.locator('summary').click();
  const promptTxt = await ai.locator('.ai-bg textarea').inputValue();
  ok('Có nhận xét ảnh nền + prompt tạo lại (không chữ, không logo)', /no text/i.test(promptTxt), promptTxt.slice(0, 80));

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
    const el = document.querySelector('.thumb-panel fieldset textarea');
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

  // ---------------- danh sách + kích thước màn hình
  await p.goto(base + '/#/');
  await p.waitForSelector('.thumb-card');
  ok('Danh sách hiện các ảnh bìa đã làm', (await p.$$('.thumb-card')).length >= 2);
  for (const [w, h] of [[1366, 768], [1920, 1080]]) {
    const q = await page(w, h);
    await q.goto(`${base}/#/sua/${id}`);
    await ready(q);
    ok(`Trình sửa không tràn ngang ở ${w}×${h}`, await noOverflow(q));
    await shot(q, `07_trinh_sua_${w}`);
    await q.close();
  }

  // ---------------- tài khoản + nhật ký (quản trị)
  await p.goto(base + '/#/tai-khoan');
  await p.waitForSelector('text=Thêm tài khoản');
  await p.waitForSelector('text=Nhật ký thao tác');
  await p.waitForTimeout(800);
  const logTxt = await text(p);
  ok('Trang Tài khoản có nhật ký: xuất ảnh bìa, Claude đề xuất', !authOn || (/Xuất ảnh bìa/.test(logTxt) && /Claude đề xuất/.test(logTxt)), logTxt.match(/Nhật ký[\s\S]{0,300}/)?.[0]);
  await shot(p, '08_tai_khoan');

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

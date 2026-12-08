// Nghiệm thu GIAO DIỆN app "Ảnh bìa YouTube" (app riêng, anh-bia/) — Playwright, Chromium:
//
//  - Lần đầu mở: tạo tài khoản quản trị (hoặc đăng nhập bằng ANHBIA_USER / ANHBIA_PASS); app tắt đăng nhập thì bỏ qua
//  - Tạo ảnh bìa bằng tệp ảnh nền + tên bài / ca sĩ / nhạc sĩ → mở trình sửa
//  - Tìm mặt ca sĩ → gợi ý đặt chữ phía bên kia; font tiếng Việt nạp đủ; bản xem trước cỡ nhỏ
//  - Tách nền ca sĩ (máy chủ, model ONNX): làm tối riêng nền giữ ca sĩ sáng, viền sáng, chữ đè người → cảnh báo +
//    "Đặt chữ sau ca sĩ", ghép ca sĩ lên nền mới, vùng ca sĩ trong khung hướng dẫn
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
  const setRange = (loc, v) => loc.evaluate((el, v) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, String(v));
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }, v);
  // độ sáng trung bình 5×5 điểm ảnh quanh (x, y) trên khung xem chính 1280×720
  const lum = (p, pts) => p.evaluate((pts) => {
    const ctx = document.querySelector('.stage canvas').getContext('2d');
    return pts.map(([x, y]) => {
      const d = ctx.getImageData(x - 2, y - 2, 5, 5).data;
      let s = 0;
      for (let i = 0; i < d.length; i += 4) s += 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
      return s / 25;
    });
  }, pts);
  const rgb = (p, x, y) => p.evaluate(([x, y]) => Array.from(document.querySelector('.stage canvas').getContext('2d').getImageData(x, y, 1, 1).data.slice(0, 3)), [x, y]);
  const waitSaved = async (p, id, pred, n = 30) => {
    for (let i = 0; i < n; i++) {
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

  // ---------------- tách nền ca sĩ
  const seg = await api(p, '/api/thumbnails/segment-status');
  ok('Tách nền ca sĩ đã bật ở máy chủ', seg.enabled && seg.ready, seg);
  rec = await waitSaved(p, id, (r) => r.cutout && ['done', 'error'].includes(r.cutout.status), 600);
  const cut = rec.cutout || {};
  ok('Máy chủ tự tách nền ca sĩ sau khi tạo (mặt nạ PNG)', cut.status === 'done' && !!cut.url, { status: cut.status, model: cut.model, seconds: cut.seconds, error: cut.error });
  const pc = card(p, 'Ca sĩ (tách nền)');
  await pc.locator('text=Đã tách ca sĩ khỏi nền').waitFor({ timeout: 15000 }).catch(() => null);
  ok('Thẻ "Ca sĩ (tách nền)" báo đã tách, các tùy chọn bật được', await pc.locator('fieldset.person-fx').evaluate((el) => !el.disabled));
  if (cut.bbox && face) {
    const pcx = cut.bbox.x + cut.bbox.w / 2, fcx = face.x + face.w / 2;
    ok('Vùng ca sĩ tách được nằm cùng phía mặt ca sĩ', (pcx < 0.5) === (fcx < 0.5), { bbox: cut.bbox, face });
  }
  // điểm chắc chắn là người / chắc chắn là nền (phía ca sĩ, ngoài khối chữ) — đọc từ mặt nạ
  const pts = cut.url ? await p.evaluate(async (url) => {
    const im = new Image();
    im.src = url;
    await im.decode();
    const c = document.createElement('canvas');
    c.width = 1280;
    c.height = 720;
    const x = c.getContext('2d');
    x.drawImage(im, 0, 0, 1280, 720);
    const a = x.getImageData(0, 0, 1280, 720).data;
    const all = (X, Y, v) => {
      for (let j = -6; j <= 6; j++) for (let i = -6; i <= 6; i++) if ((a[((Y + j) * 1280 + X + i) * 4 + 3] >= 128) !== v) return false;
      return true;
    };
    let sx = 0, sy = 0, n = 0;
    for (let Y = 0; Y < 720; Y += 4) for (let X = 0; X < 1280; X += 4) if (a[(Y * 1280 + X) * 4 + 3] >= 128) { sx += X; sy += Y; n++; }
    const cx = sx / n, cy = sy / n, left = cx < 640;
    let person = null, best = 1e9, bgp = null;
    for (let Y = 10; Y < 710; Y += 8) for (let X = 10; X < 1270; X += 8) {
      const d = (X - cx) ** 2 + (Y - cy) ** 2;
      if (d < best && all(X, Y, true)) { best = d; person = [X, Y]; }
      if (!bgp && (left ? X < 560 : X > 720) && Y < 400 && all(X, Y, false)) bgp = [X, Y];
    }
    return { person, bg: bgp, right: Math.round(Math.max(...[...Array(720).keys()].map((Y) => {
      for (let X = 1279; X >= 0; X--) if (a[(Y * 1280 + X) * 4 + 3] >= 128) return left ? X : 1280 - X;
      return 0;
    }))), left };
  }, cut.url) : null;
  if (pts && pts.person && pts.bg) {
    const [p0, b0] = await lum(p, [pts.person, pts.bg]);
    await setRange(pc.locator('.slider:has-text("Làm tối nền (trừ ca sĩ)") input'), 0.5);
    await p.waitForTimeout(500);
    const [p1, b1] = await lum(p, [pts.person, pts.bg]);
    ok('"Làm tối nền (trừ ca sĩ)": nền tối đi, ca sĩ giữ nguyên độ sáng', Math.abs(p1 - p0) <= Math.max(3, p0 * 0.04) && (b1 < b0 * 0.75 || b0 < 20),
      { ca_si: [Math.round(p0), Math.round(p1)], nen: [Math.round(b0), Math.round(b1)] });
  } else ok('Tìm được điểm người / điểm nền trên mặt nạ để đo', false, pts);
  const h0 = await p.evaluate(() => document.querySelector('.stage canvas').toDataURL().length);
  await setRange(pc.locator('.slider:has-text("Viền sáng quanh ca sĩ") input'), 0.8);
  await p.waitForTimeout(500);
  const h1 = await p.evaluate(() => document.querySelector('.stage canvas').toDataURL().length);
  rec = await waitSaved(p, id, (r) => r.design.person && r.design.person.rim === 0.8 && r.design.person.dim === 0.5);
  ok('"Viền sáng quanh ca sĩ" vẽ lại ảnh + tự lưu (dim 0,5, viền 0,8)', h0 !== h1 && rec.design.person.rim === 0.8, rec.design.person);
  await p.check('text=Hiện khung mặt / ca sĩ / vùng giờ');
  await shot(p, '02c_tach_nen_vien_sang');
  await p.uncheck('text=Hiện khung mặt / ca sĩ / vùng giờ');

  // kéo khối chữ chạm vào người → cảnh báo chính xác theo mặt nạ → "Đặt chữ sau ca sĩ"
  if (pts) {
    // kéo dần khối chữ về phía ca sĩ (mỗi lần 40 px khung) tới khi app báo đè người
    const stage = await p.locator('.stage').boundingBox();
    const k = stage.width / 1280, dir = pts.left ? -1 : 1;
    let warns = [], hit = null;
    for (let i = 0; i < 14 && !hit; i++) {
      const sx0 = stage.x + stage.width * (pts.left ? 0.8 : 0.2), sy0 = stage.y + stage.height * 0.5;
      await p.mouse.move(sx0, sy0);
      await p.mouse.down();
      await p.mouse.move(sx0 + dir * 40 * k, sy0, { steps: 4 });
      await p.mouse.up();
      await p.waitForTimeout(250);
      warns = await p.$$eval('.checks li', (xs) => xs.map((x) => x.textContent));
      hit = warns.find((t) => /Chữ đè lên (người|mặt) ca sĩ/.test(t));
    }
    const offX = (await api(p, `/api/thumbnails/${id}`)).design.offset.x;
    ok('Kéo chữ chạm ca sĩ → cảnh báo chữ đè người / mặt ca sĩ, nút sửa không đẩy chữ sang phía ca sĩ', !!hit
      && !/Đưa chữ sang (trái|phải)/.test(hit), { warns, offX });
    const fixBtn = p.locator('.checks li', { hasText: 'đè lên người ca sĩ' }).locator('button:has-text("Đặt chữ sau ca sĩ")');
    if (await fixBtn.count()) await fixBtn.click();
    else await pc.locator('label:has-text("Chữ nằm sau ca sĩ") input').check();
    rec = await waitSaved(p, id, (r) => r.design.person.behind === true);
    await p.waitForTimeout(400);
    const warns2 = await p.$$eval('.checks li', (xs) => xs.map((x) => x.textContent));
    ok('"Chữ nằm sau ca sĩ" → tóc / vai che chữ, hết cảnh báo đè người', rec.design.person.behind === true
      && !warns2.some((t) => /đè lên (người|mặt) ca sĩ/.test(t)), warns2);
    await shot(p, '02d_chu_sau_ca_si');
    await p.click('text=Khối chữ về chỗ chuẩn');
    await pc.locator('label:has-text("Chữ nằm sau ca sĩ") input').uncheck();
  }

  // ghép ca sĩ lên nền mới (ảnh nền khác tải lên)
  const b64 = await p.evaluate(() => {
    const c = document.createElement('canvas');
    c.width = 1600;
    c.height = 900;
    const x = c.getContext('2d');
    const g = x.createLinearGradient(0, 0, 1600, 900);
    g.addColorStop(0, '#0d3b4f');
    g.addColorStop(1, '#071a33');
    x.fillStyle = g;
    x.fillRect(0, 0, 1600, 900);
    for (let i = 0; i < 40; i++) {
      x.fillStyle = `rgba(120, 220, 255, ${0.05 + (i % 5) * 0.03})`;
      x.beginPath();
      x.arc((i * 397) % 1600, (i * 211) % 900, 20 + (i % 7) * 12, 0, 7);
      x.fill();
    }
    return c.toDataURL('image/jpeg', 0.9).split(',')[1];
  });
  const beforeSwap = pts && pts.bg ? await rgb(p, ...pts.bg) : null;
  await pc.locator('input[type=file]').setInputFiles({ name: 'nen-moi.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(b64, 'base64') });
  rec = await waitSaved(p, id, (r) => r.backdrop && r.design.person.swap === true);
  await p.waitForTimeout(800);
  const afterSwap = pts && pts.bg ? await rgb(p, ...pts.bg) : null;
  const moved = beforeSwap && afterSwap ? beforeSwap.reduce((s, v, i) => s + Math.abs(v - afterSwap[i]), 0) : 0;
  ok('Ghép ca sĩ lên nền mới: tải nền mới → nền đổi, ca sĩ giữ nguyên chỗ', !!rec.backdrop && rec.design.person.swap === true && moved > 30,
    { backdrop: rec.backdrop && rec.backdrop.width, truoc: beforeSwap, sau: afterSwap });
  await shot(p, '02e_ghep_nen_moi');
  // nền có sẵn + dời / phóng ca sĩ
  await pc.locator('.scene button[title="Sân khấu đèn rọi"]').click();
  rec = await waitSaved(p, id, (r) => r.design.person.scene === 'san-khau');
  await p.click('button:has-text("👤 Dời ca sĩ")');
  {
    const bb = await p.locator('.stage').boundingBox();
    await p.mouse.move(bb.x + bb.width * 0.5, bb.y + bb.height * 0.5);
    await p.mouse.down();
    await p.mouse.move(bb.x + bb.width * 0.4, bb.y + bb.height * 0.55, { steps: 5 });
    await p.mouse.up();
    await p.keyboard.press('-');
  }
  rec = await waitSaved(p, id, (r) => r.design.person.x < -60 && r.design.person.scale < 1);
  ok('Nền có sẵn "Sân khấu đèn rọi" + kéo / thu nhỏ ca sĩ trên ảnh', rec.design.person.swap && rec.design.person.x < -60 && rec.design.person.y > 20 && rec.design.person.scale < 1, rec.design.person);
  await shot(p, '02f_nen_co_san_doi_ca_si');
  ok('Thu nhỏ / dời ca sĩ làm lộ đường cắt mép ảnh gốc → cảnh báo', /cắt ngang ca sĩ ở mép/.test(await text(p)), rec.cutout && rec.cutout.bbox);
  await pc.locator('button:has-text("Về chỗ cũ")').click();
  rec = await waitSaved(p, id, (r) => r.design.person.x === 0 && r.design.person.scale === 1);
  await pc.locator('label:has-text("Ghép ca sĩ lên nền mới") input').uncheck();
  await setRange(pc.locator('.slider:has-text("Làm tối nền (trừ ca sĩ)") input'), 0.3);
  await setRange(pc.locator('.slider:has-text("Viền sáng quanh ca sĩ") input'), 0.5);
  rec = await waitSaved(p, id, (r) => r.design.person.swap === false && r.design.person.dim === 0.3);
  ok('Bỏ ghép nền mới → về ảnh nền gốc (giữ viền sáng 0,5, tối nền 0,3)', rec.design.person.swap === false && rec.design.person.rim === 0.5, rec.design.person);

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
  ok('Claude biết vùng ca sĩ: phương án có hiệu ứng ca sĩ (chữ sau ca sĩ / viền sáng / tối nền) được áp dụng',
    rec.design.person.behind === !!want.person_behind && rec.design.person.rim === (want.rim_light ?? rec.design.person.rim)
    && (cut.status !== 'done' || rec.ai.last.result.proposals.some((x) => x.person_behind || x.rim_light > 0 || x.background_dim > 0)),
    { person: rec.design.person, want: { behind: want.person_behind, rim: want.rim_light, dim: want.background_dim } });
  await shot(p, '02b_dung_phuong_an');
  await ai.locator('button:has-text("Về thiết kế trước")').click();
  rec = await waitSaved(p, id, (r) => r.design.theme === themeBefore && r.design.template === 'mv' && r.design.person.behind === false);
  ok('"Về thiết kế trước" → trả lại thiết kế cũ', rec.design.theme === themeBefore && rec.design.template === 'mv' && rec.design.person.rim === 0.5, rec.design.theme);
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
  await p.check('text=Hiện khung mặt / ca sĩ / vùng giờ');
  await p.waitForTimeout(500);
  const t1 = await text(p);
  ok('Kiểm tra tự động: không lỗi chặn với bố cục chuẩn', !(await p.$('.checks li.error')), t1.match(/Kiểm tra[\s\S]{0,300}/)?.[0]);
  await shot(p, '02_mv_don');
  // các dòng chữ không chồng lên nhau, kể cả khi đổi bộ font phối sẵn
  {
    const over = [];
    for (const pair of ['Kênh (mặc định)', 'Phòng trà', 'Hiện đại']) {
      await p.click(`.font-pairs button:has-text("${pair}")`);
      await p.waitForTimeout(1200);
      if ((await text(p)).includes('chồng lên nhau')) over.push(pair);
    }
    ok('Các dòng chữ không chồng lên nhau (3 bộ font phối sẵn)', over.length === 0, over);
    await p.click('.font-pairs button:has-text("Kênh (mặc định)")');
    await p.waitForTimeout(800);
  }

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
    // lưu nguyên tệp JPG đã xuất (đúng bản tải về, 1920×1080)
    const jpg = await p.evaluate((u) => fetch(u).then((r) => r.blob()).then((bl) => new Promise((ok) => {
      const fr = new FileReader();
      fr.onload = () => ok(String(fr.result).split(',')[1]);
      fr.readAsDataURL(bl);
    })), v.url);
    fs.writeFileSync(`${out}/04_ket_qua_mv.jpg`, Buffer.from(jpg, 'base64'));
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

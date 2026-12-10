// Nghiệm thu GIAO DIỆN app "Ảnh bìa YouTube" (app riêng, anh-bia/) — Playwright, Chromium.
//
// Quy trình chính (nhân viên): chọn ảnh → nhập tên bài, ca sĩ → xem kết quả cuối → Xuất JPG. Kịch bản đi đúng các bước đó
// và các ca hồi quy của đợt 1 + 2 (BOKIN_Anh_Bia_Lenh_Claude):
//  - Bố cục: thanh trên (Danh sách, tên, trạng thái lưu, Hoàn tác / Làm lại, Xuất JPG), 3 mục Nội dung / Chữ & bố cục /
//    Ảnh & ca sĩ; ở 1366×768 thấy tên bài, ca sĩ, ảnh và nút Xuất JPG mà không cuộn trang; không tràn ngang 1366 / 1920
//  - Màu thật mặc định; "Xem vùng đã tách" có nhãn + "Xem ảnh thật"; xuất lúc đang bật lớp trợ giúp → JPG khớp khung vẽ
//  - Hoàn tác / làm lại: kéo, gõ, đổi bộ chữ, sửa theo cảnh báo, dùng gợi ý AI — mỗi việc một bước; lịch sử riêng từng ảnh bìa
//  - Xuất chính xác: xuất trong lúc đang tự lưu (sửa "Thuy Lan" rồi bấm xuất ngay), bấm đúp, mạng chậm, mạng đứt rồi gửi lại
//  - Đặt ảnh bìa YouTube: xem trước kênh / video / ảnh phiên bản; video kênh khác bị chặn (dịch vụ YouTube giả lập)
//  - Cảnh báo có chỗ + cách sửa, "Giữ cách viết"; album 2 cột; mở thiết kế kiểu cũ
//  - Mẫu của kênh (quản trị); tìm "mua chieu"; hai người cùng sửa (409 → lưu thành bản riêng); quyền người duyệt;
//    đổi ảnh gốc khi gợi ý AI đang chạy (đề xuất đánh dấu "bản trước")
//
// Claude / YouTube: chạy máy chủ app với [claude] base_url và [youtube] *_url trỏ tới máy giả lập
// (backend/tests/mock_services.py), ANTHROPIC_API_KEY và YOUTUBE_CLIENT_ID / _SECRET / _REFRESH_TOKEN bất kỳ.
// Chạy: node anh-bia/tools/nghiem_thu.js <base_url> <ảnh nền ca sĩ một bên .jpg> <thư mục ảnh> [tệp kết quả .json]
//   biến môi trường: ANHBIA_USER / ANHBIA_PASS (app đã có quản trị), MOCK_URL (máy giả lập, để chỉnh độ trễ Claude)
const { chromium } = require('playwright');
const fs = require('fs');

const [base, bgPath, out, resPath] = process.argv.slice(2);
const MOCK = process.env.MOCK_URL || '';
fs.mkdirSync(out, { recursive: true });
const res = { kiem: [], loi_console: [], anh: [], thoi_gian: {} };
const ok = (what, cond, detail) => {
  res.kiem.push({ kiem: what, dat: !!cond, ...(detail !== undefined ? { chi_tiet: detail } : {}) });
  console.log((cond ? '  ĐẠT   ' : '  CHƯA  ') + what + (detail !== undefined && !cond ? `  [${JSON.stringify(detail).slice(0, 400)}]` : ''));
};
// lỗi console "được chờ đợi" (ca cố ý làm đứt mạng / 409 / 403) không tính là lỗi
const EXPECTED = [/409/, /Conflict/i, /net::ERR_FAILED/, /Failed to load resource.*(403|409)/, /ERR_INTERNET_DISCONNECTED/];

(async () => {
  const b = await chromium.launch();
  let state; // phiên đăng nhập dùng lại cho các cửa sổ sau
  const page = async (w, h, st = state) => {
    const ctx = await b.newContext({ viewport: { width: w, height: h }, acceptDownloads: true, ...(st ? { storageState: st } : {}) });
    const p = await ctx.newPage();
    p.on('console', (m) => m.type() === 'error' && !EXPECTED.some((r) => r.test(m.text())) && res.loi_console.push(m.text()));
    p.on('pageerror', (e) => res.loi_console.push(String(e)));
    p.on('dialog', (d) => (d.type() === 'prompt' ? d.accept(p._prompt ?? '') : d.accept()));
    return p;
  };
  const shot = async (p, name) => {
    await p.waitForTimeout(500);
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
  const api = (p, url, method = 'GET', body) => p.evaluate(([u, m, bd]) => fetch(u, {
    method: m, headers: bd ? { 'Content-Type': 'application/json' } : undefined, body: bd ? JSON.stringify(bd) : undefined,
  }).then(async (r) => ({ status: r.status, ...(await r.json().catch(() => ({}))) })), [url, method, body]);
  const rec0 = (p, id) => api(p, `/api/thumbnails/${id}`);
  const ver = (p, id, n) => api(p, `/api/thumbnails/${id}/versions/${n}`);
  const tab = (p, name) => p.click(`role=tab[name="${name}"]`);
  const sec = (p, h) => p.locator('.tab-body:not([hidden]) .card', { has: p.locator(`h3:text-is("${h}")`) });
  const titleIn = (p) => p.locator('#panel-content .title-editor input').first();
  const singerIn = (p) => p.locator('#panel-content label:has-text("Ca sĩ") input');
  const checks = (p) => p.$$eval('.checks li', (xs) => xs.map((x) => x.textContent));
  const undoBtn = (p) => p.locator('button[aria-label="Hoàn tác"]');
  const redoBtn = (p) => p.locator('button[aria-label="Làm lại"]');
  const saveState = (p) => p.locator('.save-state').textContent();
  const setRange = (loc, v) => loc.evaluate((el, v) => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, String(v));
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }, v);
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
  const waitRec = async (p, id, pred, n = 30) => {
    for (let i = 0; i < n; i++) {
      const r = await rec0(p, id);
      if (pred(r)) return r;
      await p.waitForTimeout(300);
    }
    return rec0(p, id);
  };
  const waitSaved = async (p) => p.waitForFunction(() => /Đã lưu/.test(document.querySelector('.save-state')?.textContent || ''), null, { timeout: 15000 }).catch(() => null);
  // kéo trên khung xem (tỉ lệ khung 0..1)
  const drag = async (p, [x0, y0], [x1, y1], steps = 8) => {
    const bb = await p.locator('.stage').boundingBox();
    await p.mouse.move(bb.x + bb.width * x0, bb.y + bb.height * y0);
    await p.mouse.down();
    await p.mouse.move(bb.x + bb.width * x1, bb.y + bb.height * y1, { steps });
    await p.mouse.up();
  };
  const exportNow = async (p, id) => {
    const before = (await rec0(p, id)).versions.length;
    const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 30000 }).catch(() => null), p.click('.export-btn')]);
    const r = await waitRec(p, id, (x) => x.versions.length > before, 60);
    const last = r.versions[r.versions.length - 1];
    const v = last ? await api(p, `/api/thumbnails/${id}/versions/${last.n}`) : null; // kèm thiết kế đã dùng để xuất
    return { rec: r, v, dl, added: r.versions.length - before };
  };
  // so JPG phiên bản với khung vẽ chính (cùng 1280×720): sai lệch trung bình mỗi kênh màu
  const diffJpgCanvas = (p, url) => p.evaluate(async (u) => {
    const im = new Image();
    im.src = u;
    await im.decode();
    const c = document.createElement('canvas');
    c.width = 1280;
    c.height = 720;
    const x = c.getContext('2d');
    x.drawImage(im, 0, 0, 1280, 720);
    const a = x.getImageData(0, 0, 1280, 720).data;
    const bb = document.querySelector('.stage canvas').getContext('2d').getImageData(0, 0, 1280, 720).data;
    let s = 0, n = 0;
    for (let i = 0; i < a.length; i += 16) { s += Math.abs(a[i] - bb[i]) + Math.abs(a[i + 1] - bb[i + 1]) + Math.abs(a[i + 2] - bb[i + 2]); n += 3; }
    return s / n;
  }, url);
  const saveJpg = async (p, url, name) => {
    const b64 = await p.evaluate((u) => fetch(u).then((r) => r.blob()).then((bl) => new Promise((ok) => {
      const fr = new FileReader();
      fr.onload = () => ok(String(fr.result).split(',')[1]);
      fr.readAsDataURL(bl);
    })), url);
    fs.writeFileSync(`${out}/${name}`, Buffer.from(b64, 'base64'));
    res.anh.push(name);
  };
  const mock = async (st) => MOCK && fetch(`${MOCK}/_mock/state`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(st) }).catch(() => null);

  const p = await page(1366, 768);

  // ================================================================ mở app
  await p.goto(base + '/');
  await p.waitForSelector('text=/Làm ảnh bìa mới|Tạo tài khoản quản trị|Đăng nhập/');
  const t0 = await text(p);
  let authOn = false;
  if (/Tạo tài khoản quản trị/.test(t0)) {
    authOn = true;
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
  const me = await api(p, '/api/auth/me');
  const isAdmin = !authOn || me.user?.role === 'admin';
  ok('Mở app → trang danh sách ảnh bìa' + (authOn ? ' (sau khi đăng nhập)' : ''), true);
  await shot(p, '01_danh_sach');

  // ================================================================ "Mưa Chiều" – Thúy Lan: từ ảnh tới JPG
  const T = Date.now();
  const nf = p.locator('.drop .new-fields input');
  await nf.nth(0).fill('Mưa Chiều');
  await nf.nth(1).fill('Thúy Lan');
  await p.setInputFiles('.drop input[type=file]', bgPath);
  await p.waitForFunction(() => /#\/sua\/.+/.test(location.hash), null, { timeout: 20000 });
  await ready(p);
  const tOpen = Date.now() - T;
  const id = await thumbId(p);
  let rec = await waitRec(p, id, (r) => r.design);
  ok('Tạo ảnh bìa từ tệp + tên bài + ca sĩ → mở trình sửa, có thiết kế', !!rec.design && rec.design.fields.singer === 'Thúy Lan', { id });
  const face = rec.faces[0];
  const expectSide = face ? (face.x + face.w / 2 < 0.5 ? 'right' : 'left') : 'right';
  ok('Chữ tự đặt phía không có mặt ca sĩ', rec.design.side === expectSide, { side: rec.design.side, face });
  // bố cục 1366×768: thấy tên bài, ca sĩ, ảnh, Xuất JPG không cần cuộn trang
  const vis = await p.evaluate(() => {
    const inView = (el) => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth; };
    return {
      ten_bai: inView(document.querySelector('#panel-content .title-editor input')),
      ca_si: inView([...document.querySelectorAll('#panel-content label')].find((l) => /^Ca sĩ/.test(l.textContent))?.querySelector('input')),
      anh: inView(document.querySelector('.stage')),
      xuat: inView(document.querySelector('.export-btn')),
      cuon_trang: document.scrollingElement.scrollHeight > innerHeight + 1,
      muc: [...document.querySelectorAll('[role=tab]')].map((t) => t.textContent),
      mo_san: document.querySelector('[role=tab][aria-selected=true]')?.textContent,
    };
  });
  ok('1366×768: thấy Tên bài, Ca sĩ, ảnh, nút Xuất JPG mà không cuộn trang', vis.ten_bai && vis.ca_si && vis.anh && vis.xuat && !vis.cuon_trang, vis);
  ok('Bên phải 3 mục Nội dung / Chữ & bố cục / Ảnh & ca sĩ, mở sẵn "Nội dung"', vis.muc.join('|') === 'Nội dung|Chữ & bố cục|Ảnh & ca sĩ' && vis.mo_san === 'Nội dung', vis.muc);
  const top = await p.evaluate(() => document.querySelector('.editor-bar').innerText);
  ok('Thanh trên: Danh sách, tên ảnh bìa, trạng thái lưu, Hoàn tác, Làm lại, Xuất JPG', /Danh sách/.test(top) && /(Đã lưu|Đang lưu|Chưa lưu được)/.test(top) && /Xuất JPG/.test(top)
    && (await undoBtn(p).count()) === 1 && (await redoBtn(p).count()) === 1 && (await p.inputValue('.thumb-name')) === 'Mưa Chiều', top);
  ok('Màu thật mặc định: không phủ lớp vùng tách / khung mặt', (await p.$$('.guides, .guide-label')).length === 0);
  ok('Giữ bản xem trước 168×94 (có ô thời lượng) và bản điện thoại', (await p.$$eval('.previews canvas', (cs) => cs.map((c) => `${c.width}x${c.height}`))).join() === '360x202,168x94');
  await waitSaved(p);
  const ex1 = await exportNow(p, id);
  const tJpg = Date.now() - T;
  res.thoi_gian = { mo_trinh_sua_ms: tOpen, tu_chon_anh_toi_jpg_ms: tJpg };
  ok(`Xuất JPG 1920×1080 ≤ 2 MB, trình duyệt tải về (tự động: ${(tJpg / 1000).toFixed(1)} giây từ chọn ảnh)`, ex1.v && ex1.v.width === 1920 && ex1.v.height === 1080
    && ex1.v.bytes <= 2 * 1024 * 1024 && !!ex1.dl && /\.jpe?g$/i.test(ex1.dl.suggestedFilename()), ex1.v);
  ok('Phiên bản lưu đúng thiết kế lúc bấm xuất (= thiết kế trên máy chủ)', JSON.stringify(ex1.v.design) === JSON.stringify((await rec0(p, id)).design), ex1.v && Object.keys(ex1.v));
  const d1 = await diffJpgCanvas(p, ex1.v.url);
  ok('JPG khớp khung vẽ (sai lệch màu trung bình < 6/255)', d1 < 6, d1.toFixed(2));
  await saveJpg(p, ex1.v.url, 'xuat_thu_mua_chieu.jpg');
  await shot(p, '02_trinh_sua_1366');

  // ================================================================ Ảnh & ca sĩ: tách nền, lớp trợ giúp
  await tab(p, 'Ảnh & ca sĩ');
  const seg = await api(p, '/api/thumbnails/segment-status');
  ok('Tách nền ca sĩ đã bật ở máy chủ', seg.enabled && seg.ready, seg);
  rec = await waitRec(p, id, (r) => r.cutout && ['done', 'error'].includes(r.cutout.status), 600);
  const cut = rec.cutout || {};
  ok('Máy chủ tự tách nền ca sĩ sau khi tạo (mặt nạ PNG)', cut.status === 'done' && !!cut.url, { status: cut.status, error: cut.error });
  const pc = sec(p, '2. Tách nền ca sĩ');
  await pc.locator('text=Đã tách ca sĩ khỏi nền').waitFor({ timeout: 15000 }).catch(() => null);
  const secs = await p.$$eval('#panel-image h3', (hs) => hs.map((h) => h.textContent));
  ok('Mục Ảnh & ca sĩ tách rõ: Ảnh gốc (Thay ảnh gốc) / Tách nền / Đổi nền phía sau ca sĩ / Chỉnh vị trí ca sĩ',
    secs.join('|') === '1. Ảnh gốc|2. Tách nền ca sĩ|3. Đổi nền phía sau ca sĩ|4. Chỉnh vị trí ca sĩ' && (await p.$$('button:has-text("Thay ảnh gốc…")')).length === 1, secs);
  // điểm chắc chắn là người / nền — đọc từ mặt nạ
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
    return { person, bg: bgp, left };
  }, cut.url) : null;
  // lớp "Xem vùng đã tách": có nhãn + "Xem ảnh thật"; khung vẽ (ảnh xuất) không đổi
  const real0 = await p.evaluate(() => document.querySelector('.stage canvas').toDataURL('image/png').length);
  await pc.locator('label:has-text("Xem vùng đã tách") input').check();
  await p.waitForTimeout(500);
  const lbl = await p.locator('.guide-label').textContent().catch(() => '');
  const real1 = await p.evaluate(() => document.querySelector('.stage canvas').toDataURL('image/png').length);
  ok('"Xem vùng đã tách": hiện nhãn "không có trong ảnh xuất" + nút "Xem ảnh thật", khung vẽ không đổi', /không có trong ảnh xuất/.test(lbl) && /Xem ảnh thật/.test(lbl) && real0 === real1, lbl);
  await shot(p, '03_xem_vung_da_tach');
  // xuất lúc lớp trợ giúp đang bật: JPG không có lớp xanh, khớp khung vẽ
  const exG = await exportNow(p, id);
  const dG = await diffJpgCanvas(p, exG.v.url);
  ok('Xuất lúc đang bật lớp trợ giúp: JPG không có lớp xanh (khớp khung vẽ màu thật)', dG < 6, dG.toFixed(2));
  await p.click('.guide-label button:has-text("Xem ảnh thật")');
  ok('Bấm "Xem ảnh thật" → tắt lớp trợ giúp', (await p.$$('.guides, .guide-label')).length === 0);

  if (pts && pts.person && pts.bg) {
    const [p0, b0] = await lum(p, [pts.person, pts.bg]);
    await setRange(pc.locator('.slider:has-text("Làm tối nền (trừ ca sĩ)") input'), 0.5);
    await p.waitForTimeout(500);
    const [p1, b1] = await lum(p, [pts.person, pts.bg]);
    ok('"Làm tối nền (trừ ca sĩ)": nền tối đi, ca sĩ giữ nguyên độ sáng', Math.abs(p1 - p0) <= Math.max(3, p0 * 0.04) && (b1 < b0 * 0.75 || b0 < 20),
      { ca_si: [Math.round(p0), Math.round(p1)], nen: [Math.round(b0), Math.round(b1)] });
  } else ok('Tìm được điểm người / điểm nền trên mặt nạ để đo', false, pts);
  await setRange(pc.locator('.slider:has-text("Viền sáng quanh ca sĩ") input'), 0.8);
  rec = await waitRec(p, id, (r) => r.design.person && r.design.person.rim === 0.8 && r.design.person.dim === 0.5);
  ok('Viền sáng / tối nền tự lưu (dim 0,5, viền 0,8)', rec.design.person.rim === 0.8, rec.design.person);

  // kéo khối chữ chạm người → cảnh báo có chỗ + cách sửa → "Đặt chữ sau ca sĩ"
  if (pts) {
    await p.click('.stage-tools button:has-text("Cả khối")');
    let warns = [], hit = null;
    const k = pts.left ? -1 : 1;
    for (let i = 0; i < 14 && !hit; i++) {
      const x0 = pts.left ? 0.8 : 0.2;
      await drag(p, [x0, 0.5], [x0 + k * 0.032, 0.5], 4);
      await p.waitForTimeout(250);
      warns = await checks(p);
      hit = warns.find((t) => /đè lên (người|mặt) ca sĩ/.test(t));
    }
    ok('Kéo chữ chạm ca sĩ → "Tên bài đè lên người/mặt ca sĩ" + nút sửa', !!hit && /^(⚠️ )?(Tên bài|Ca sĩ|Dòng)/.test(hit.replace(/^\W+/, '')), warns);
    const fixBtn = p.locator('.checks li', { hasText: 'đè lên người ca sĩ' }).locator('button:has-text("Đặt chữ sau ca sĩ")');
    if (await fixBtn.count()) await fixBtn.click();
    else await pc.locator('label:has-text("Chữ nằm sau ca sĩ") input').check();
    rec = await waitRec(p, id, (r) => r.design.person.behind === true);
    await p.waitForTimeout(400);
    const warns2 = await checks(p);
    ok('"Chữ nằm sau ca sĩ" → hết cảnh báo đè người', rec.design.person.behind === true && !warns2.some((t) => /đè lên (người|mặt) ca sĩ/.test(t)), warns2);
    await shot(p, '04_chu_sau_ca_si');
    await p.click('.stage-tools button:has-text("Chữ về chỗ chuẩn")');
    await pc.locator('label:has-text("Chữ nằm sau ca sĩ") input').uncheck();
  }

  // đổi nền phía sau ca sĩ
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
  const nen = sec(p, '3. Đổi nền phía sau ca sĩ');
  const beforeSwap = pts && pts.bg ? await rgb(p, ...pts.bg) : null;
  await nen.locator('input[type=file]').setInputFiles({ name: 'nen-moi.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(b64, 'base64') });
  rec = await waitRec(p, id, (r) => r.backdrop && r.design.person.swap === true);
  await p.waitForTimeout(800);
  const afterSwap = pts && pts.bg ? await rgb(p, ...pts.bg) : null;
  const moved = beforeSwap && afterSwap ? beforeSwap.reduce((s, v, i) => s + Math.abs(v - afterSwap[i]), 0) : 0;
  ok('Đổi nền phía sau ca sĩ: tải nền mới → nền đổi, ca sĩ giữ nguyên chỗ', !!rec.backdrop && rec.design.person.swap === true && moved > 30, { truoc: beforeSwap, sau: afterSwap });
  await nen.locator('.scene button[title="Sân khấu đèn rọi"]').click();
  rec = await waitRec(p, id, (r) => r.design.person.scene === 'san-khau');
  await sec(p, '4. Chỉnh vị trí ca sĩ').locator('button:has-text("Kéo ca sĩ trên ảnh")').click();
  await drag(p, [0.5, 0.5], [0.4, 0.55], 5);
  await p.keyboard.press('-');
  rec = await waitRec(p, id, (r) => r.design.person.x < -60 && r.design.person.scale < 1);
  ok('Chỉnh vị trí ca sĩ: kéo + thu nhỏ trên ảnh', rec.design.person.swap && rec.design.person.x < -60 && rec.design.person.scale < 1, rec.design.person);
  await shot(p, '05_doi_nen_ca_si');
  await sec(p, '4. Chỉnh vị trí ca sĩ').locator('button:has-text("Về chỗ cũ")').click();
  await nen.locator('label:has-text("Ghép ca sĩ lên nền mới") input').uncheck();
  rec = await waitRec(p, id, (r) => r.design.person.swap === false && r.design.person.x === 0);
  ok('Bỏ ghép nền → về ảnh gốc', rec.design.person.swap === false, rec.design.person);

  // ================================================================ hoàn tác / làm lại
  await tab(p, 'Nội dung');
  await waitSaved(p);
  {
    // kéo = 1 bước
    const off0 = (await rec0(p, id)).design.offset;
    await p.click('.stage-tools button:has-text("Dời chữ")');
    await p.click('.stage-tools button:has-text("Cả khối")');
    await drag(p, [expectSide === 'right' ? 0.75 : 0.25, 0.5], [expectSide === 'right' ? 0.72 : 0.28, 0.42], 20);
    await waitSaved(p);
    const off1 = (await rec0(p, id)).design.offset;
    await undoBtn(p).click();
    const r1 = await waitRec(p, id, (r) => r.design.offset.x === off0.x && r.design.offset.y === off0.y);
    ok('Kéo chữ (20 lần dời) → 1 lần Hoàn tác về đúng chỗ cũ', (off1.x !== off0.x || off1.y !== off0.y) && r1.design.offset.x === off0.x && r1.design.offset.y === off0.y, { off0, off1, sau: r1.design.offset });
    await redoBtn(p).click();
    const r2 = await waitRec(p, id, (r) => r.design.offset.x === off1.x && r.design.offset.y === off1.y);
    ok('Làm lại → về chỗ vừa kéo', r2.design.offset.x === off1.x && r2.design.offset.y === off1.y, r2.design.offset);
    await undoBtn(p).click();
    await waitSaved(p);
  }
  {
    // kéo riêng một dòng: bấm trúng dòng = chỉ dòng đó dời (d.moves), khối chữ giữ nguyên; Hoàn tác / Chữ về chỗ chuẩn
    await p.click('.stage-tools button:has-text("Từng dòng")');
    await p.waitForTimeout(300);
    const before = await rec0(p, id);
    const parts = await p.$$eval('.stage .g-part', (els) => els.map((e) => { const r = e.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width } }));
    const t = parts.find((q) => q.w > 40 && q.w < 400) || parts[1];
    await p.mouse.move(t.x, t.y); await p.mouse.down();
    await p.mouse.move(t.x - 60, t.y + 12, { steps: 10 }); await p.mouse.up();
    const lab = (await p.locator('.sel-tools b').textContent().catch(() => '')) || '';
    await p.locator('.stage').press('ArrowLeft');
    const r1 = await waitRec(p, id, (r) => Object.keys(r.design.moves || {}).length === 1 && Object.values(r.design.moves)[0].x < -40);
    const mv = Object.entries(r1.design.moves || {});
    ok('Kéo riêng một dòng chữ → chỉ dòng đó dời, khối chữ giữ nguyên', parts.length >= 4 && /^Đang chọn: /.test(lab) && mv.length === 1 &&
      r1.design.offset.x === before.design.offset.x && r1.design.offset.y === before.design.offset.y, { parts: parts.length, lab, moves: r1.design.moves, offset: r1.design.offset });
    await shot(p, '05b_keo_rieng_dong');
    await undoBtn(p).click(); await undoBtn(p).click();
    const r2 = await waitRec(p, id, (r) => !Object.values(r.design.moves || {}).some((m) => m.x || m.y));
    ok('Hoàn tác → dòng về chỗ cũ', !Object.values(r2.design.moves || {}).some((m) => m.x || m.y), r2.design.moves);
    await redoBtn(p).click();
    await p.waitForTimeout(400);
    await p.locator('.stage').press('Escape');
    await p.click('.stage-tools button:has-text("Chữ về chỗ chuẩn")');
    const r3 = await waitRec(p, id, (r) => !Object.keys(r.design.moves || {}).length);
    ok('"Chữ về chỗ chuẩn" → mọi dòng về chỗ chuẩn', !Object.keys(r3.design.moves || {}).length && !r3.design.offset.x && !r3.design.offset.y, r3.design);
    await waitSaved(p);
  }
  {
    // gõ tiếng Việt một mạch = 1 bước; Ctrl+Z trong ô nhập là hoàn tác của ô (không đụng lịch sử thiết kế)
    const ti = titleIn(p);
    await ti.click();
    await ti.press('End');
    await p.keyboard.type(' Ngày Xưa', { delay: 40 });
    await p.waitForTimeout(300);
    const v1 = await ti.inputValue();
    ok('Gõ tiếng Việt có dấu vào Tên bài giữ đúng chữ', v1 === 'Mưa Chiều Ngày Xưa', v1);
    await p.locator('.stage').focus();
    await p.keyboard.press('Control+z');
    await p.waitForTimeout(300);
    const v2 = await ti.inputValue();
    ok('Ctrl+Z (ngoài ô nhập) → bỏ cả cụm vừa gõ trong một bước', v2 === 'Mưa Chiều', v2);
    await p.keyboard.press('Control+y');
    await p.waitForTimeout(300);
    ok('Ctrl+Y → gõ lại cả cụm', (await ti.inputValue()) === 'Mưa Chiều Ngày Xưa', await ti.inputValue());
    await p.keyboard.press('Control+z');
    await p.waitForTimeout(200);
  }
  {
    // đổi bộ chữ = 1 bước; làm việc mới sau hoàn tác thì mất "làm lại"
    await tab(p, 'Chữ & bố cục');
    const s0 = (await rec0(p, id)).design.style.serif;
    await p.click('.pair-grid button:has-text("Phòng trà")');
    await p.waitForTimeout(300);
    await undoBtn(p).click();
    await p.waitForTimeout(300);
    const canRedo = await redoBtn(p).isEnabled();
    await p.click('.pair-grid button:has-text("Hiện đại")');
    await p.waitForTimeout(300);
    ok('Đổi bộ chữ = 1 bước; làm việc mới sau Hoàn tác thì xóa "Làm lại"', canRedo && !(await redoBtn(p).isEnabled()), { s0 });
    await undoBtn(p).click();
    rec = await waitRec(p, id, (r) => r.design.style.serif === s0);
    ok('Hoàn tác về bộ chữ cũ', rec.design.style.serif === s0, rec.design.style.serif);
  }

  // ================================================================ Chữ & bố cục: font, vị trí chữ
  {
    const sideBtns = await p.$$eval('#panel-layout [aria-label="Vị trí chữ"] button', (bs) => bs.map((x) => x.textContent));
    ok('Vị trí chữ: Trái / Tự động / Phải', sideBtns.join('|') === 'Chữ bên trái|Tự động|Chữ bên phải', sideBtns);
    const pairs = await p.$$eval('.pair-grid .pair-sample', (xs) => xs.map((x) => x.textContent));
    ok('Bộ chữ xem trước bằng chính tên bài đang có', pairs.length >= 4 && pairs.every((t) => /Mưa|MƯA|CHIỀU/.test(t)), pairs.slice(0, 3));
    await p.click('#panel-layout summary:has-text("Tùy chỉnh thêm")');
    const fp = p.locator('#panel-layout .font-pick > button').first();
    await fp.scrollIntoViewIfNeeded();
    const f0 = (await rec0(p, id)).design.style.serif;
    await fp.focus();
    await p.keyboard.press('ArrowDown'); // mở bằng phím
    await p.waitForSelector('.font-pop');
    const r = await p.evaluate(() => { const e = document.querySelector('.font-pop').getBoundingClientRect(); return { top: e.top, bottom: e.bottom, h: e.height, vh: innerHeight }; });
    ok('Danh sách font không bị cắt (nằm trọn trong cửa sổ, cao ≥ 150 px)', r.top >= 0 && r.bottom <= r.vh && r.h >= 150, r);
    await shot(p, '06_danh_sach_font');
    await p.keyboard.press('ArrowDown');
    await p.keyboard.press('Enter');
    rec = await waitRec(p, id, (x) => x.design.style.serif !== f0);
    ok('Chọn font bằng bàn phím (↓ Enter)', rec.design.style.serif !== f0 && !(await p.$('.font-pop')), { f0, f1: rec.design.style.serif });
    await undoBtn(p).click();
    await p.click('#panel-layout summary:has-text("Tùy chỉnh thêm")');
  }
  {
    // trang trí kiểu sân khấu xuân: tông Vàng kim / Hồng xuân, họa tiết giữa gạch, dòng nhỏ dưới tên ca sĩ
    const sw = await p.$$eval('#panel-layout .swatch', (xs) => xs.map((x) => x.textContent.trim()));
    ok('Tông màu có Vàng kim và Hồng xuân', sw.includes('Vàng kim') && sw.includes('Hồng xuân'), sw);
    const tpl = (await rec0(p, id)).design.template;
    const n0 = await p.locator('.stage .g-part').count();
    await p.click('#panel-layout .swatch:has-text("Vàng kim")');
    await p.click('#panel-layout button:has-text("✦ Sao")');
    const below = tpl === 'mv' && (await p.locator('#panel-layout button:has-text("Dưới tên ca sĩ")').count()) > 0;
    if (below) await p.click('#panel-layout button:has-text("Dưới tên ca sĩ")');
    rec = await waitRec(p, id, (x) => x.design.theme === 'kim' && x.design.style.ornament === 'star' && (!below || x.design.style.kickerBelow === true));
    await p.waitForTimeout(400);
    const n1 = await p.locator('.stage .g-part').count();
    ok('Trang trí: Vàng kim + họa tiết ✦ (+ dòng nhỏ dưới tên ca sĩ) lưu vào thiết kế, họa tiết kéo riêng được',
      rec.design.theme === 'kim' && rec.design.style.ornament === 'star' && (!below || rec.design.style.kickerBelow === true) && n1 === n0 + 1,
      { tpl, theme: rec.design.theme, style: rec.design.style, parts: [n0, n1] });
    await shot(p, '06b_trang_tri');
    for (let i = 0; i < (below ? 3 : 2); i++) await undoBtn(p).click();
    rec = await waitRec(p, id, (x) => x.design.theme !== 'kim' && (x.design.style.ornament ?? 'none') === 'none');
    ok('Hoàn tác trang trí → về như cũ', rec.design.theme !== 'kim' && (rec.design.style.ornament ?? 'none') === 'none' && !rec.design.style.kickerBelow, rec.design.style);
    // tông mới (học từ ~420 bìa) + dòng nhấn màu: một dòng tên bài tô tông khác
    ok('Có 9 tông, gồm Bạc / Đỏ son / Trắng tinh / Vàng rực', sw.length >= 9 && ['Bạc', 'Đỏ son', 'Trắng tinh', 'Vàng rực'].every((x) => sw.includes(x)), sw);
    const acc = p.locator('#panel-layout select[aria-label="Dòng nhấn màu"]');
    if (await acc.count()) {
      const th = rec.design.theme;
      await acc.selectOption('0');
      rec = await waitRec(p, id, (x) => x.design.style.accentLine === 0 && !!x.design.style.accentTheme);
      // bấm một tông KHÁC tông đang nhấn (để đúng 2 bước hoàn tác)
      const want = [['do', 'Đỏ son'], ['vangdam', 'Vàng rực'], ['bac', 'Bạc']].find(([t]) => t !== th && t !== rec.design.style.accentTheme);
      await p.click(`#panel-layout .swatch.mini[aria-label="${want[1]}"]`);
      rec = await waitRec(p, id, (x) => x.design.style.accentTheme === want[0]);
      ok('Dòng nhấn màu: chọn dòng 1 + tông nhấn khác tông chung', rec.design.style.accentLine === 0
        && rec.design.style.accentTheme === want[0] && rec.design.style.accentTheme !== th, rec.design.style);
      await shot(p, '06c_dong_nhan');
      await undoBtn(p).click(); await undoBtn(p).click();
      rec = await waitRec(p, id, (x) => x.design.style.accentLine === undefined || x.design.style.accentLine === null);
    }
  }

  // ================================================================ AI: chỉ chạy khi bấm, vẫn sửa trong lúc chờ, 1 bước hoàn tác
  {
    const ai = p.locator('.ai-card');
    const st = await api(p, '/api/thumbnails/ai-status');
    ok('Claude API đã cấu hình ở máy chủ', st.configured, st);
    const calls0 = (await rec0(p, id)).ai?.calls || 0;
    await p.waitForTimeout(1500);
    ok('Không tự gọi Claude khi mở / sửa (chỉ chạy khi bấm)', ((await rec0(p, id)).ai?.calls || 0) === calls0, calls0);
    await mock({ anthropic_delay: 2.5 });
    await ai.locator('button.primary').click();
    await p.waitForSelector('.ai-phase', { timeout: 5000 }).catch(() => null);
    const phase = await p.locator('.ai-phase').textContent().catch(() => '');
    // vẫn sửa được trong lúc chờ
    await tab(p, 'Nội dung');
    await singerIn(p).fill('Thúy Lan');
    const editable = await singerIn(p).isEditable();
    await tab(p, 'Chữ & bố cục');
    await ai.locator('.ai-props li').nth(2).waitFor({ timeout: 120000 });
    await p.waitForFunction(() => document.querySelectorAll('.ai-props img').length === 3, null, { timeout: 15000 });
    ok('Gợi ý bố cục: báo đang chờ / đang xử lý, vẫn sửa được, xong có 3 phương án + "Dùng phương án này"', /Đang|Claude đang/.test(phase) && editable
      && (await ai.locator('.ai-props li button:has-text("Dùng phương án này")').count()) === 3, phase);
    await shot(p, '07_goi_y_bo_cuc');
    const before = (await rec0(p, id)).design;
    await ai.locator('.ai-props li').nth(1).locator('button:has-text("Dùng phương án này")').click();
    await waitSaved(p);
    const after = (await rec0(p, id)).design;
    await undoBtn(p).click();
    rec = await waitRec(p, id, (r) => JSON.stringify(r.design) === JSON.stringify(before));
    ok('Dùng phương án AI → 1 lần Hoàn tác về đúng thiết kế trước', JSON.stringify(after) !== JSON.stringify(before) && JSON.stringify(rec.design) === JSON.stringify(before),
      { theme: [before.theme, after.theme] });
    // Claude được xem mô tả vài ảnh bìa nhiều lượt xem của kênh tương tự, hợp bài này — ghi lại, mở được video gốc
    const refLinks = await ai.locator('.ai-refs a').evaluateAll((as) => as.map((a) => a.href));
    ok('AI đề xuất có tham khảo ảnh bìa nhiều lượt xem của kênh tương tự (danh sách mở được video gốc)',
      refLinks.length >= 3 && refLinks.every((h) => h.startsWith('https://www.youtube.com/watch?v=')), refLinks.length);
    // mỗi phương án đã tự kiểm tra (đè mặt, chồng dòng…) và tự sửa trước khi hiện
    const chk = await ai.locator('.ai-check').allTextContents();
    ok('Mỗi phương án AI có kết quả tự kiểm tra (✓ đạt / ⚠ cảnh báo còn lại)', chk.length === 3 && chk.every((t) => /^(✓|⚠)/.test(t)), chk);
    // Claude xem 3 bản vẽ thử rồi chỉnh lại
    const reqs0 = MOCK ? (await (await fetch(`${MOCK}/_mock/requests`)).json()).filter((r) => r.kind === 'anthropic').length : 0;
    await ai.locator('button:has-text("Nhờ Claude xem bản vẽ thử")').click();
    await ai.locator('.ai-reviewed').waitFor({ timeout: 120000 }).catch(() => null);
    await p.waitForFunction(() => document.querySelectorAll('.ai-card .ai-check').length === 3, null, { timeout: 15000 }).catch(() => null);
    const last = MOCK ? (await (await fetch(`${MOCK}/_mock/requests`)).json()).filter((r) => r.kind === 'anthropic') : [];
    const rq = last[last.length - 1]?.body || {};
    ok('"Nhờ Claude xem bản vẽ thử và chỉnh đẹp hơn" → gửi ảnh nền + 3 bản vẽ thử, nhận 3 phương án đã chỉnh',
      (await ai.locator('.ai-reviewed').count()) === 1 && (!MOCK || (last.length === reqs0 + 1 && rq.n_images === 4 && (rq.context?.phuong_an_truoc || []).length === 3)),
      { n_images: rq.n_images, nhan: await ai.locator('.ai-props b').allTextContents() });
    await shot(p, '07b_claude_xem_lai');
    await mock({ anthropic_delay: 0.2 });
  }

  // ================================================================ cảnh báo có chỗ + cách sửa; sửa "Thuy Lan" rồi xuất ngay (đang tự lưu)
  await tab(p, 'Nội dung');
  {
    await singerIn(p).fill('Thuy Lan');
    await p.waitForTimeout(500);
    const w = await checks(p);
    const sp = w.find((t) => /Ca sĩ "Thuy Lan" khác danh mục/.test(t));
    ok('Ca sĩ "Thuy Lan" → cảnh báo tiếng Việt, nút "Sửa thành "Thúy Lan"" và "Giữ cách viết"', !!sp && /Sửa thành "Thúy Lan"/.test(sp) && /Giữ cách viết/.test(sp), w);
    await p.waitForTimeout(1500);
    await waitSaved(p);
    await p.locator('.checks li', { hasText: 'Thuy Lan' }).locator('button:has-text("Sửa thành")').click();
    // bấm Xuất JPG ngay (thay đổi còn đang chờ tự lưu)
    const st0 = await saveState(p);
    const ex = await exportNow(p, id);
    ok('Sửa "Thuy Lan" → bấm Xuất ngay khi đang tự lưu: phiên bản có "Thúy Lan", máy chủ cũng là "Thúy Lan"', ex.v.design.fields.singer === 'Thúy Lan'
      && ex.rec.design.fields.singer === 'Thúy Lan' && ex.added === 1, { trang_thai_luc_bam: st0, v: ex.v.design.fields.singer });
    await undoBtn(p).click(); // hoàn tác sửa cảnh báo = 1 bước
    await p.waitForTimeout(300);
    ok('Hoàn tác "Sửa thành" = 1 bước (về "Thuy Lan")', (await singerIn(p).inputValue()) === 'Thuy Lan', await singerIn(p).inputValue());
    await p.locator('.checks li', { hasText: 'Thuy Lan' }).locator('button:has-text("Giữ cách viết")').click();
    await p.waitForTimeout(400);
    ok('"Giữ cách viết" → không nhắc lại tên đó', !(await checks(p)).some((t) => /Thuy Lan/.test(t)));
    await singerIn(p).fill('Thúy Lan');
    // tên bài dài, nhiều dấu
    await titleIn(p).fill('Chuyện Tình Không Dĩ Vãng Nữa Đâu Người Ơi');
    await p.waitForTimeout(700);
    const w2 = await checks(p);
    ok('Tên bài dài nhiều dấu: không lỗi chặn; nếu chữ nhỏ thì cảnh báo nói rõ cỡ 168×94', !(await p.$('.checks li.error')) && w2.every((t) => !/nhỏ/.test(t) || /168×94/.test(t)), w2);
    await shot(p, '08_ten_bai_dai');
    // chữ chạm ô thời lượng → "Dời chữ lên"
    await p.click('.stage-tools button:has-text("Dời chữ")');
    await p.click('.stage-tools button:has-text("Cả khối")');
    await p.locator('.stage').focus();
    for (let i = 0; i < 12; i++) await p.keyboard.press('Shift+ArrowDown');
    await p.waitForTimeout(500);
    const w3 = await checks(p);
    const tm = w3.find((t) => /chạm ô thời lượng video \(góc dưới phải\)|sát mép dưới/.test(t));
    ok('Dời chữ xuống đáy → cảnh báo nói rõ chỗ (ô thời lượng / mép dưới) + nút dời', !!tm && /Dời chữ (lên|vào trong)/.test(tm), w3);
    if (tm) {
      await p.locator('.checks li', { hasText: /thời lượng|mép dưới/ }).first().locator('button').first().click();
      await p.waitForTimeout(500);
      ok('Bấm nút → hết cảnh báo đó', !(await checks(p)).some((t) => /thời lượng video|sát mép dưới/.test(t)), await checks(p));
    }
    await titleIn(p).fill('Mưa Chiều');
    await p.click('.stage-tools button:has-text("Chữ về chỗ chuẩn")').catch(() => null);
    await waitSaved(p);
  }

  // ================================================================ xuất: bấm đúp, mạng chậm, mạng đứt rồi gửi lại
  {
    let r0 = await rec0(p, id);
    const n0 = r0.versions.length;
    // bấm đúp + bấm thêm ngay (trong lúc lần đầu còn đang xuất)
    const idle = () => p.waitForFunction(() => !/Đang xuất/.test(document.querySelector('.export-btn')?.textContent || ''), null, { timeout: 30000 });
    await p.dblclick('.export-btn');
    await waitRec(p, id, (r) => r.versions.length > n0, 60);
    await idle();
    await p.waitForTimeout(1500);
    r0 = await rec0(p, id);
    const dbl = r0.versions.length - n0;
    // 3 lần bấm liền nhau trong cùng một khung hình (trước khi nút kịp chuyển "Đang xuất…")
    await p.locator('.export-btn').evaluate((el) => { el.click(); el.click(); el.click(); });
    await waitRec(p, id, (r) => r.versions.length > n0 + dbl, 60);
    await idle();
    await p.waitForTimeout(1500);
    r0 = await rec0(p, id);
    ok('Bấm đúp / bấm 3 lần liền "Xuất JPG" → mỗi lần chỉ 1 phiên bản', dbl === 1 && r0.versions.length === n0 + 2, { bam_dup: dbl, bam_3: r0.versions.length - n0 - dbl });

    // mạng chậm: trong lúc gửi vẫn sửa; phiên bản giữ đúng thiết kế lúc bấm, thay đổi sau đó lưu sau
    const exportUrl = `**/api/thumbnails/${id}/export`;
    await p.route(exportUrl, async (route) => { await new Promise((r) => setTimeout(r, 3000)); await route.continue(); });
    const n1 = r0.versions.length;
    await p.click('.export-btn');
    await p.waitForTimeout(300);
    await singerIn(p).fill('Thúy Lan & Hoàng Oanh');
    r0 = await waitRec(p, id, (r) => r.versions.length > n1 && r.design.fields.singer === 'Thúy Lan & Hoàng Oanh', 60);
    const vs = await ver(p, id, r0.versions[r0.versions.length - 1].n);
    ok('Mạng chậm 3 giây: phiên bản = thiết kế lúc bấm ("Thúy Lan"), sửa trong lúc chờ vẫn được lưu sau', vs.design.fields.singer === 'Thúy Lan'
      && r0.design.fields.singer === 'Thúy Lan & Hoàng Oanh' && r0.versions.length === n1 + 1, { v: vs.design.fields.singer, now: r0.design.fields.singer });
    await p.unroute(exportUrl);
    await singerIn(p).fill('Thúy Lan');
    await waitSaved(p);

    // mạng đứt SAU khi máy chủ đã nhận: trình duyệt không thấy trả lời → gửi lại cùng mã → không trùng phiên bản
    let cut1 = 0;
    await p.route(exportUrl, async (route) => {
      if (cut1++ === 0) {
        await route.fetch(); // máy chủ nhận + lưu
        return route.abort('internetdisconnected'); // nhưng trình duyệt mất trả lời
      }
      return route.continue();
    });
    r0 = await rec0(p, id);
    const n2 = r0.versions.length;
    await p.click('.export-btn');
    r0 = await waitRec(p, id, (r) => r.versions.length > n2, 60);
    await p.waitForFunction(() => !/Đang xuất/.test(document.querySelector('.export-btn')?.textContent || ''), null, { timeout: 30000 });
    await p.waitForTimeout(800);
    r0 = await rec0(p, id);
    ok('Mạng đứt sau khi máy chủ đã nhận → tự gửi lại, không tạo phiên bản trùng', r0.versions.length === n2 + 1 && cut1 >= 2, { them: r0.versions.length - n2, lan_gui: cut1 });
    await p.unroute(exportUrl);
  }

  // ================================================================ Phiên bản & đăng: 3 tông, YouTube (xem trước kênh / video / ảnh)
  {
    await p.click('.publish-toggle');
    await p.waitForSelector('.publish-pop');
    const n0 = (await rec0(p, id)).versions.length;
    await p.click('.publish-pop button:has-text("Xuất 3 tông màu")');
    rec = await waitRec(p, id, (r) => r.versions.length >= n0 + 3, 60);
    ok('"Xuất 3 tông màu" (tách khỏi nút Xuất JPG) thêm 3 phiên bản, thiết kế giữ tông', rec.versions.length === n0 + 3, rec.versions.length - n0);
    await shot(p, '09_phien_ban_dang');
    const yt = await api(p, '/api/thumbnails/youtube-status');
    if (yt.configured) {
      await p.locator('.publish-pop .versions li').first().locator('button:has-text("YouTube…")').click();
      await p.fill('.yt-confirm input', 'https://www.youtube.com/watch?v=OTHERCHAN01');
      await p.click('.yt-confirm button:has-text("Kiểm tra")');
      await p.waitForSelector('.yt-preview', { timeout: 15000 });
      const blk = await p.locator('.yt-preview').textContent();
      ok('Video của kênh khác → báo rõ, không cho đăng', /thuộc kênh khác/.test(blk) && await p.locator('.yt-preview button.primary').isDisabled(), blk.slice(0, 200));
      await p.fill('.yt-confirm input', 'dQw4w9WgXcQ');
      await p.click('.yt-confirm button:has-text("Kiểm tra")');
      await p.waitForSelector('.yt-preview', { timeout: 15000 });
      const pv = await p.locator('.yt-preview').textContent();
      const nImg = await p.$$eval('.yt-imgs img', (xs) => xs.length);
      ok('Trước khi đăng: hiện kênh, video, ảnh bìa hiện tại → ảnh phiên bản sẽ đặt', /Kênh đăng/.test(pv) && /Video/.test(pv) && /Sẽ đặt: v\d+/.test(pv) && nImg === 2, pv.slice(0, 240));
      await shot(p, '10_youtube_xac_nhan');
      await p.click('.yt-preview button.primary');
      rec = await waitRec(p, id, (r) => (r.youtube || []).length > 0);
      ok('Xác nhận → đặt ảnh bìa (dịch vụ YouTube giả lập), ghi lại video + phiên bản', (rec.youtube || []).some((y) => y.video_id === 'dQw4w9WgXcQ'), rec.youtube);
      await p.click('.modal-head button').catch(() => null);
    } else ok('YouTube giả lập đã cấu hình (bỏ qua ca đặt ảnh bìa)', false, yt);
    await p.keyboard.press('Escape');
  }

  // ================================================================ Album 2 cột
  {
    await tab(p, 'Nội dung');
    await p.click('#panel-content .seg.wrap button:has-text("Album")');
    await p.waitForTimeout(400);
    const ta = p.locator('#panel-content textarea');
    await ta.fill('');
    const desc = ['Danh sách bài hát:', '00:00 Mưa Chiều', '04:12 1. Giọt Nước Mắt Ngà', '08:40 Chiều Mưa Biên Giới', '13:05 - Đắp Mộ Cuộc Tình',
      '17:30 Sầu Tím Thiệp Hồng', '21:58 Nỗi Buồn Hoa Phượng', '26:20 Duyên Phận', '30:45 Tình Lỡ', '35:10 Hai Lối Mộng',
      '39:30 Lan Và Điệp', '44:02 Người Tình Không Đến', '48:15 Chuyện Tình Không Dĩ Vãng', '52:40 Đêm Nguyện Cầu', '57:05 Ai Cho Tôi Tình Yêu'].join('\n');
    await ta.focus();
    await p.evaluate((txt) => {
      const el = document.querySelector('#panel-content textarea');
      const dt = new DataTransfer();
      dt.setData('text/plain', txt);
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
    }, desc);
    await p.waitForTimeout(600);
    const tracks = (await ta.inputValue()).split('\n').filter(Boolean);
    ok('Album: dán mô tả có mốc giờ → 14 bài sạch', tracks.length === 14 && !tracks.some((t) => /\d\d:\d\d|^\d+\.|^-/.test(t)) && tracks[1] === 'Giọt Nước Mắt Ngà', tracks.slice(0, 3));
    await p.click('#panel-content button:has-text("2 cột")');
    await p.waitForTimeout(500);
    const cols = await p.locator('#panel-content .muted.small', { hasText: ' bài' }).last().textContent();
    ok('Album chọn 2 cột', /2 cột/.test(cols), cols);
    await waitSaved(p);
    const exA = await exportNow(p, id);
    ok('Xuất album 2 cột', exA.v && exA.v.design.template === 'album' && exA.v.design.fields.columns === 2, exA.v && exA.v.design.fields.columns);
    await saveJpg(p, exA.v.url, 'xuat_thu_album_2_cot.jpg');
    await shot(p, '11_album_2_cot');
    await p.reload();
    await ready(p);
    ok('Tải lại trang vẫn giữ mẫu album', /Tiêu đề album/.test(await text(p)));
    await p.click('#panel-content .seg.wrap button:has-text("MV một bài")');
    await titleIn(p).fill('Mưa Chiều');
    await waitSaved(p);
  }

  // ================================================================ thiết kế kiểu cũ (chưa có sideMode / spellOk / person) vẫn mở + xuất
  {
    const r = await rec0(p, id);
    const old = JSON.parse(JSON.stringify(r.design));
    delete old.sideMode;
    delete old.spellOk;
    delete old.person;
    delete old.style.lineGap;
    const put = await api(p, `/api/thumbnails/${id}`, 'PUT', { design: old, base_rev: r.rev });
    ok('Ghi thiết kế kiểu cũ qua API', put.status === 200 || put.rev > r.rev, put.status);
    await p.reload();
    await ready(p);
    const e0 = res.loi_console.length;
    const ex = await exportNow(p, id);
    ok('Mở thiết kế kiểu cũ: vẽ được, xuất được, không lỗi', ex.added === 1 && res.loi_console.length === e0, ex.v && ex.v.n);
  }

  // ================================================================ lịch sử riêng từng ảnh bìa
  {
    await titleIn(p).fill('Mưa Chiều Tím');
    await waitSaved(p);
    await p.click('.publish-toggle');
    await p.click('.publish-pop button:has-text("Nhân bản ảnh bìa")');
    await p.waitForFunction((old) => location.hash.split('/')[2] !== old, id, { timeout: 15000 });
    await ready(p);
    const id2 = await thumbId(p);
    ok('Nhân bản → ảnh bìa mới, chưa có hoàn tác', !(await undoBtn(p).isEnabled()), { id2 });
    await p.goto(`${base}/#/sua/${id}`);
    await ready(p);
    await undoBtn(p).click();
    await p.waitForTimeout(300);
    ok('Quay lại ảnh bìa cũ → vẫn hoàn tác được bước trước đó', (await titleIn(p).inputValue()) === 'Mưa Chiều', await titleIn(p).inputValue());
    await waitSaved(p);
  }

  // ================================================================ hai người cùng sửa → 409 → lưu thành bản riêng
  {
    const a = await page(1366, 768);
    await a.goto(`${base}/#/sua/${id}`);
    await ready(a);
    const bb = await page(1366, 768);
    await bb.goto(`${base}/#/sua/${id}`);
    await ready(bb);
    await singerIn(bb).fill('Hoàng Oanh');
    await waitSaved(bb);
    await titleIn(a).fill('Mưa Chiều Bản Của Tôi');
    await a.waitForSelector('.conflict-bar', { timeout: 15000 }).catch(() => null);
    const bar = await a.locator('.conflict-bar').textContent().catch(() => '');
    ok('Người thứ hai lưu sau → dải báo xung đột, giữ phần mình sửa trên màn hình', /chưa được lưu/.test(bar) && (await titleIn(a).inputValue()) === 'Mưa Chiều Bản Của Tôi'
      && /Xung đột|người khác|Chưa lưu/.test(await saveState(a)), { bar, save: await saveState(a) });
    await shot(a, '12_xung_dot');
    const srv = await rec0(a, id);
    ok('Máy chủ giữ bản của người lưu trước (Hoàng Oanh), không bị ghi đè', srv.design.fields.singer === 'Hoàng Oanh' && !JSON.stringify(srv.design.fields.title).includes('Của'), srv.design.fields.singer);
    await a.click('.conflict-bar button:has-text("Lưu phần tôi sửa thành bản riêng")');
    await a.waitForFunction((old) => location.hash.split('/')[2] !== old, id, { timeout: 20000 });
    await ready(a);
    const fid = await thumbId(a);
    const fr = await rec0(a, fid);
    ok('"Lưu phần tôi sửa thành bản riêng" → ảnh bìa mới có đúng thiết kế đang sửa + cùng ảnh gốc', JSON.stringify(fr.design.fields.title).includes('Của')
      && fr.design.fields.singer === 'Thúy Lan' && !!fr.background && (await a.$$('.conflict-bar')).length === 0, { fid, name: fr.name });
    // vòng 2: "Mở bản mới nhất"
    await singerIn(bb).fill('Hoàng Oanh 2');
    await waitSaved(bb);
    await p.goto(`${base}/#/`);
    const c = await page(1366, 768);
    await c.goto(`${base}/#/sua/${id}`);
    await ready(c);
    await singerIn(bb).fill('Hoàng Oanh 3');
    await waitSaved(bb);
    await singerIn(c).fill('Sửa của C');
    await c.waitForSelector('.conflict-bar', { timeout: 15000 }).catch(() => null);
    await c.click('.conflict-bar button:has-text("Mở bản mới nhất")');
    await c.waitForFunction(() => !document.querySelector('.conflict-bar'), null, { timeout: 15000 }).catch(() => null);
    await ready(c);
    ok('"Mở bản mới nhất" → bỏ bản nháp (đã xác nhận), hiện bản trên máy chủ', (await singerIn(c).inputValue()) === 'Hoàng Oanh 3', await singerIn(c).inputValue());
    for (const x of [a, bb, c]) await x.context().close();
  }

  // ================================================================ đổi ảnh gốc khi gợi ý AI đang chạy → đề xuất đánh dấu "bản trước"
  {
    const q = await page(1366, 768);
    await q.goto(`${base}/#/sua/${id}`);
    await ready(q);
    await tab(q, 'Chữ & bố cục');
    await mock({ anthropic_delay: 4 });
    await q.locator('.ai-card button.primary').click();
    await q.waitForTimeout(600);
    await tab(q, 'Ảnh & ca sĩ');
    const flipped = await q.evaluate(async (src) => {
      const im = new Image();
      im.src = src;
      await im.decode();
      const c = document.createElement('canvas');
      c.width = im.naturalWidth;
      c.height = im.naturalHeight;
      const x = c.getContext('2d');
      x.translate(c.width, 0);
      x.scale(-1, 1);
      x.drawImage(im, 0, 0);
      return c.toDataURL('image/jpeg', 0.9).split(',')[1];
    }, (await rec0(q, id)).background.url);
    await q.locator('#panel-image input[type=file]').first().setInputFiles({ name: 'anh-goc-moi.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(flipped, 'base64') });
    await waitRec(q, id, (r) => r.background && !r.background.url.includes(rec.background.url.split('?v=')[1] || '§'), 40);
    const d0 = JSON.stringify((await rec0(q, id)).design);
    const calls0 = (await rec0(q, id)).ai?.calls || 0;
    await tab(q, 'Chữ & bố cục');
    // đợi đúng lượt gợi ý đang chạy xong (nút hết "Đang đề xuất…"), không lấy kết quả cũ đang hiện
    await q.waitForFunction(() => !/Đang đề xuất/.test(document.querySelector('.ai-card button.primary')?.textContent || ''), null, { timeout: 90000 }).catch(() => null);
    await q.waitForTimeout(800);
    const after = await rec0(q, id);
    const stale = await q.locator('.ai-stale').textContent().catch(() => '');
    ok('Đổi ảnh gốc khi gợi ý AI đang chạy → kết quả mới về ghi "làm cho bản trước", không tự áp dụng', (after.ai?.calls || 0) === calls0 + 1
      && /bản trước/.test(stale) && /ảnh gốc/.test(stale) && JSON.stringify(after.design) === d0, { stale, calls: [calls0, after.ai?.calls] });
    await shot(q, '13_ai_ve_muon');
    const rr = await waitRec(q, id, (r) => r.cutout && r.cutout.status === 'done', 600);
    ok('Tách nền chạy lại cho ảnh gốc mới (kết quả cũ về muộn bị bỏ)', rr.cutout.status === 'done', rr.cutout.status);
    await mock({ anthropic_delay: 0.2 });
    await q.context().close();
  }

  // ================================================================ mẫu của kênh (quản trị)
  if (isAdmin) {
    const q = await page(1366, 768);
    await q.goto(`${base}/#/sua/${id}`);
    await ready(q);
    await tab(q, 'Chữ & bố cục');
    await q.click('.swatch:has-text("Vàng phòng trà")');
    await q.click('#panel-layout summary:has-text("Tùy chỉnh thêm")');
    const TPL = `Mẫu phòng trà nghiệm thu ${Date.now() % 100000}`;
    q._prompt = TPL;
    await q.click('button:has-text("Lưu làm mẫu của kênh…")');
    await q.waitForTimeout(1200);
    const tl = await api(q, '/api/thumbnails/templates');
    const tpl = (tl.templates || []).find((t) => t.name === TPL);
    ok('Quản trị lưu "Mẫu của kênh" (chỉ phong cách, không có tên bài / ca sĩ / ảnh)', !!tpl && tpl.preset.theme === 'vang'
      && !/"(title|singer|composer|tracks)"/.test(JSON.stringify(tpl.preset)) && tl.default === tpl.id, tpl && tpl.preset);
    await q.goto(`${base}/#/`);
    await q.waitForSelector('text=Làm ảnh bìa mới');
    // danh sách mẫu tải không đồng bộ: đợi đủ các lựa chọn rồi mới đọc
    await q.waitForFunction(() => document.querySelectorAll('.drop select option').length >= 2, null, { timeout: 10000 }).catch(() => null);
    const opts = await q.$$eval('.drop select option', (xs) => xs.map((x) => x.textContent));
    ok('Tạo ảnh bìa: chọn mẫu, mẫu mặc định chọn sẵn', opts[0] && opts[0].includes(TPL) && opts.some((o) => /Mẫu chuẩn/.test(o)), opts);
    const nf2 = q.locator('.drop .new-fields input');
    await nf2.nth(0).fill('Đêm Đông');
    await nf2.nth(1).fill('Lệ Thu');
    await q.setInputFiles('.drop input[type=file]', bgPath);
    await q.waitForFunction(() => /#\/sua\/.+/.test(location.hash), null, { timeout: 20000 });
    await ready(q);
    const nid = await thumbId(q);
    const nr = await waitRec(q, nid, (r) => r.design);
    ok('Ảnh bìa tạo từ mẫu: lấy tông của mẫu, tên bài / ca sĩ là của ảnh bìa mới', nr.design.theme === 'vang' && nr.design.fields.singer === 'Lệ Thu'
      && JSON.stringify(nr.design.fields.title).includes('Đêm') && nr.preset && nr.preset.template_name === TPL, { theme: nr.design.theme, preset: nr.preset && nr.preset.template_name });
    // đổi mẫu mặc định chỉ ảnh hưởng ảnh bìa tạo sau
    await api(q, `/api/thumbnails/templates/${tpl.id}`, 'PATCH', { default: false });
    const nr2 = await rec0(q, nid);
    ok('Bỏ mẫu mặc định không đổi ảnh bìa đã tạo', nr2.design.theme === 'vang', nr2.design.theme);
    await q.click('a:has-text("Danh sách")');
    await q.click('button:has-text("Mẫu của kênh")');
    await q.waitForSelector('.tpl-list li');
    await shot(q, '14_mau_cua_kenh');
    await q.click('.modal-head button').catch(() => null);
    await q.context().close();
  }

  // ================================================================ danh sách: tìm "mua chieu", người sửa cuối
  {
    await p.goto(`${base}/#/`);
    await p.reload();
    await p.waitForSelector('.thumb-card');
    const all = (await p.$$('.thumb-card')).length;
    await p.fill('.list-search', 'mua chieu');
    await p.waitForTimeout(300);
    const names = await p.$$eval('.thumb-card .tc-body', (xs) => xs.map((x) => x.innerText));
    ok('Tìm "mua chieu" (không dấu) → chỉ ảnh bìa "Mưa Chiều…"', names.length >= 1 && names.length < all && names.every((n) => /Mưa Chiều/.test(n)), { all, names: names.slice(0, 4) });
    await p.fill('.list-search', 'DEM DONG');
    await p.waitForTimeout(300);
    const n2 = await p.$$eval('.thumb-card .tc-body b', (xs) => xs.map((x) => x.textContent));
    ok('Tìm "DEM DONG" thấy "Đêm Đông" (đ/Đ)', !isAdmin || n2.some((n) => /Đêm Đông/.test(n)), n2);
    await p.fill('.list-search', 'thuy lan');
    await p.waitForTimeout(300);
    const n3 = await p.$$eval('.thumb-card .tc-body', (xs) => xs.map((x) => x.innerText));
    ok('Tìm theo ca sĩ "thuy lan"; thẻ hiện tên bài – ca sĩ, người sửa cuối, thời gian, số phiên bản', n3.length >= 1 && n3.some((t) => /Thúy Lan/.test(t) && /phiên bản|chưa xuất/.test(t) && /sửa /.test(t)), n3.slice(0, 2));
    const lst = await api(p, '/api/thumbnails');
    const items = lst.items || lst;
    const sorted = items.every((x, i) => i === 0 || items[i - 1].updated_at >= x.updated_at);
    // bản một máy (tắt đăng nhập): không có tên người sửa -> để trống
    ok('Danh sách mới sửa trước; ghi người sửa cuối' + (authOn ? '' : ' (tắt đăng nhập: để trống)'), sorted && (authOn ? items.some((x) => x.updated_by) : items.every((x) => !x.updated_by)), items.slice(0, 2).map((x) => [x.name, x.updated_by]));
    await shot(p, '15_tim_kiem');
    await p.fill('.list-search', '');
  }

  // ================================================================ quyền: người duyệt chỉ xem
  if (authOn && isAdmin) {
    const u = await api(p, '/api/users', 'POST', { username: `duyet${Date.now() % 100000}`, password: 'matkhau-duyet-1', role: 'reviewer', display_name: 'Người duyệt' });
    const r = await page(1366, 768, null);
    await r.goto(base + '/');
    await r.fill('label:has-text("Tên đăng nhập") input', u.username);
    await r.fill('label:has-text("Mật khẩu") input', 'matkhau-duyet-1');
    await r.click('button:has-text("Đăng nhập")');
    await r.waitForSelector('.thumb-card', { timeout: 15000 });
    await r.goto(`${base}/#/sua/${id}`);
    await ready(r);
    const roTxt = await r.locator('.save-state').textContent();
    const put = await api(r, `/api/thumbnails/${id}`, 'PUT', { design: (await rec0(r, id)).design, base_rev: (await rec0(r, id)).rev });
    const ytp = await api(r, `/api/thumbnails/${id}/youtube/preview`, 'POST', { video: 'dQw4w9WgXcQ' });
    ok('Người duyệt: trình sửa chỉ xem, không có Xuất JPG; máy chủ chặn lưu / xem trước YouTube (403)', /Chỉ xem/.test(roTxt) && (await r.$$('.export-btn')).length === 0
      && put.status === 403 && ytp.status === 403, { roTxt, put: put.status, ytp: ytp.status });
    await r.context().close();
  }

  // ================================================================ cỡ màn hình
  for (const [w, h] of [[1366, 768], [1920, 1080]]) {
    const q = await page(w, h);
    await q.goto(`${base}/#/sua/${id}`);
    await ready(q);
    const of = [];
    for (const t of ['Nội dung', 'Chữ & bố cục', 'Ảnh & ca sĩ']) {
      await tab(q, t);
      await q.waitForTimeout(200);
      if (!(await noOverflow(q))) of.push(t);
    }
    ok(`Trình sửa không tràn ngang ở ${w}×${h} (cả 3 mục)`, of.length === 0, of);
    await tab(q, 'Nội dung');
    await shot(q, `16_trinh_sua_${w}`);
    await q.goto(`${base}/#/`);
    await q.waitForSelector('.thumb-card');
    ok(`Danh sách không tràn ngang ở ${w}×${h}`, await noOverflow(q));
    await q.context().close();
  }

  ok('Không có lỗi console', res.loi_console.length === 0, res.loi_console.slice(0, 5));
  await b.close();
  const pass = res.kiem.filter((k) => k.dat).length;
  console.log(`\n${pass}/${res.kiem.length} mục đạt · tự động từ chọn ảnh tới JPG: ${(res.thoi_gian.tu_chon_anh_toi_jpg_ms / 1000).toFixed(1)} giây`);
  if (resPath) fs.writeFileSync(resPath, JSON.stringify(res, null, 2));
  process.exit(pass === res.kiem.length ? 0 : 1);
})().catch((e) => {
  console.error(e);
  process.exit(2);
});

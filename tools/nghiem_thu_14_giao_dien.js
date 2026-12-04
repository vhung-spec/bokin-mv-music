// Nghiệm thu GIAO DIỆN 1.4 (Playwright, Chromium) trên bản sao dự án — chạy SAU tools/nghiem_thu_14.py.
//
//  - Đăng nhập bằng form (người duyệt), bấm "⚑ Cần sửa" lúc đang nghe, chọn nhóm lỗi + ghi chú
//  - Người dựng mở danh sách Cần sửa, bấm "Sửa cảnh này" -> trình phát về ĐÚNG mốc ghi chú
//  - Giao clip: clip hát ngắn -> vạch phần thiếu; nghe lặp 1x; xem các lượt của một cảnh
//  - Chụp các khu vực ở cỡ màn hình Windows hay gặp: 1366x768, 1536x864, 1920x1080; ghi lỗi console
//
// Cần: app chạy BẬT đăng nhập; tài khoản duyet1 + quản trị (mật khẩu trong BOKIN_NT_PW / BOKIN_NT_ADMIN_PW);
//      tệp JSON do `nghiem_thu_14.py --chuan-bi-giao-dien <tệp>` tạo.
// Chạy: node tools/nghiem_thu_14_giao_dien.js <base_url> <tệp chuẩn bị .json> <thư mục ảnh> <tài khoản quản trị>
const { chromium } = require('playwright');
const fs = require('fs');

const [base, prepPath, out, adminUser] = process.argv.slice(2);
const prep = JSON.parse(fs.readFileSync(prepPath, 'utf8'));
const pid = prep.pid;
const res = { kiem: [], loi_console: [], anh: [] };
const ok = (what, cond, detail) => {
  res.kiem.push({ kiem: what, dat: !!cond, ...(detail !== undefined ? { chi_tiet: detail } : {}) });
  console.log((cond ? '  ĐẠT   ' : '  CHƯA  ') + what + (detail !== undefined && !cond ? `  [${JSON.stringify(detail)}]` : ''));
};

(async () => {
  const b = await chromium.launch();
  const page = async (w, h) => {
    const ctx = await b.newContext({ viewport: { width: w, height: h } });
    const p = await ctx.newPage();
    p.on('console', (m) => m.type() === 'error' && !/401|Unauthorized/.test(m.text()) && res.loi_console.push(m.text()));
    p.on('pageerror', (e) => res.loi_console.push(String(e)));
    return p;
  };
  const shot = async (p, name, el) => {
    await p.waitForTimeout(500);
    await (el || p).screenshot({ path: `${out}/${name}.jpg`, type: 'jpeg', quality: 82 });
    res.anh.push(`${name}.jpg`);
  };
  const audioT = (p) => p.evaluate(() => document.querySelector('audio').currentTime);
  const login = async (p, user, pw) => {
    await p.goto(base + '/');
    await p.waitForSelector('form.login');
    await p.fill('form.login input[autocomplete="username"]', user);
    await p.fill('form.login input[type="password"]', pw);
    await p.click('form.login button.primary');
    await p.waitForSelector('form.login', { state: 'detached', timeout: 15000 });
  };

  // ---- 1. người duyệt: đăng nhập, nghe, bấm Cần sửa
  const rv = await page(1366, 768);
  await rv.goto(base + '/');
  await rv.waitForSelector('form.login');
  await shot(rv, 'dang_nhap');
  await login(rv, 'duyet1', process.env.BOKIN_NT_PW);
  ok('Đăng nhập bằng form (người duyệt)', true);
  await rv.goto(`${base}/#/p/${pid}/duyet`);
  await rv.waitForSelector('.fix-btn', { timeout: 20000 });
  // chọn một cảnh có lời trên dải cảnh (lời của cảnh đang chọn hiện ở khung bên phải)
  const st0 = await (await rv.request.get(`${base}/api/projects/${pid}`)).json();
  const sungIdx = st0.scenes.findIndex((s, i) => i >= 8 && s.lyrics && s.lyrics.some((l) => l.start !== null));
  await rv.locator('.strip .card-scene').nth(sungIdx).click();
  await rv.waitForSelector('.lyric-box .lyric');
  const lyr = await rv.$$('.lyric-box .lyric');
  ok('Chọn cảnh trên dải cảnh: hiện lời của cảnh để nhảy mốc', lyr.length >= 1, lyr.length);
  await lyr[0].click();
  await rv.waitForTimeout(400);
  const tSeek = await audioT(rv);
  await rv.locator('.fix-btn').first().click();
  await rv.waitForSelector('.fix-pop');
  const text = 'Nghiệm thu giao diện: lặp góc với cảnh trước';
  await rv.fill('.fix-pop textarea', text);
  await rv.click('.fix-pop .chips button:has-text("Lặp góc")');
  await shot(rv, 'duyet_can_sua_ghi');
  await rv.click('.fix-pop button:has-text("Lưu & phát tiếp")');
  await rv.waitForSelector('.fix-pop', { state: 'detached' });
  await rv.evaluate(() => document.querySelector('audio').pause());
  const st = await (await rv.request.get(`${base}/api/projects/${pid}`)).json();
  const note = st.comments.find((c) => c.text === text);
  ok('Ghi chú Cần sửa lưu đúng mốc đang nghe + đúng cảnh + nhóm lỗi',
    note && Math.abs(note.t - tSeek) < 0.35 && note.tag === 'lap_goc' && !!note.scene_id, note && { t: note.t, nghe: tSeek, tag: note.tag });

  // ---- 2. người dựng: danh sách Cần sửa -> Sửa cảnh này -> về đúng mốc
  const ad = await page(1366, 768);
  await login(ad, adminUser, process.env.BOKIN_NT_ADMIN_PW);
  await ad.goto(`${base}/#/p/${pid}/duyet`);
  await ad.waitForSelector('.fix-btn', { timeout: 20000 });
  await ad.click('button:has-text("Cần sửa (")');
  await ad.waitForSelector('.fix-list');
  const item = ad.locator('.comment.fix', { hasText: text });
  ok('Người dựng thấy ghi chú trong danh sách Cần sửa', (await item.count()) === 1);
  await shot(ad, 'duyet_danh_sach_can_sua');
  await item.locator('button:has-text("Sửa cảnh này")').click();
  await ad.waitForTimeout(700);
  const tBack = await audioT(ad);
  ok('Bấm "Sửa cảnh này": trình phát về đúng mốc ghi chú (±0,1 s)', note && Math.abs(tBack - note.t) < 0.1, { moc: note && note.t, trinh_phat: tBack });
  await shot(ad, 'duyet_sua_tu_ghi_chu');
  if (note) await ad.request.patch(`${base}/api/comments/${note.id}`, { data: { status: 'resolved', resolved_note: 'Đã đổi góc máy' } });

  // ---- 3. giao clip: clip hát ngắn, nghe lặp 1x, các lượt
  const bd = await (await ad.request.get(`${base}/api/projects/${pid}/assignments`)).json();
  const rowD = bd.rows.find((r) => r.scene_id === prep.scene_thieu);
  await ad.goto(`${base}/#/p/${pid}/giao-viec/cho-duyet`);
  await ad.waitForSelector('.assign-table');
  await ad.click(`.assign-table tr:has-text("${rowD.code}")`);
  await ad.waitForSelector('.round-panel');
  const miss = await ad.$('.round-panel .missing');
  ok('Clip hát ngắn: bảng duyệt hiện vạch phần thiếu + cảnh báo đang hát', !!miss && /thiếu/.test(await miss.innerText()), miss && await miss.innerText());
  const inView = async (sel) => { const bb = await ad.locator(sel).first().boundingBox(); return !!bb && bb.y >= 0 && bb.y + bb.height <= 768; };
  ok('1366x768: cảnh báo phần thiếu + nút Duyệt / Trả sửa nằm trong màn hình, không phải cuộn',
    (await inView('.round-panel .missing')) && (await inView('.rp-actions button.primary')) && (await inView('.rp-actions button.danger')));
  await shot(ad, 'gv_thieu_doan');
  await ad.click('.round-panel .lip-loops button:has-text("Cả cảnh")');
  await ad.waitForTimeout(1500);
  const lp = await ad.evaluate(() => { const a = document.querySelector('audio'); return { t: a.currentTime, rate: a.playbackRate, paused: a.paused }; });
  ok('Nghe lặp cả cảnh ở tốc độ 1x, trong khoảng của cảnh', lp.rate === 1 && !lp.paused && lp.t >= rowD.start - 0.05 && lp.t <= rowD.end + 0.05, lp);
  await shot(ad, 'gv_nghe_lap_1x');
  await ad.evaluate(() => document.querySelector('audio').pause());
  if (prep.scene_hai_luot) {
    const rowB = bd.rows.find((r) => r.scene_id === prep.scene_hai_luot);
    await ad.goto(`${base}/#/p/${pid}/giao-viec/tat-ca`);
    await ad.waitForSelector('.assign-table');
    await ad.click(`.assign-table tr:has-text("${rowB.code}")`);
    await ad.waitForSelector('.round-panel');
    await ad.click('.round-panel button:has-text("Các lượt")');
    await ad.waitForTimeout(400);
    const txt = await ad.locator('.round-panel').innerText();
    ok('Xem các lượt: lượt 1 trả sửa (lý do, mốc), lượt 2 duyệt', /Đã trả sửa/.test(txt) && /Đã duyệt/.test(txt));
    await shot(ad, 'gv_cac_luot');
  }

  // ---- 4. các cỡ màn hình Windows
  for (const [w, h] of [[1366, 768], [1536, 864], [1920, 1080]]) {
    const p = await page(w, h);
    await login(p, adminUser, process.env.BOKIN_NT_ADMIN_PW);
    for (const [area, sel, name] of [['duyet', '.fix-btn', 'duyet'], ['kich-ban/canh', '.editor', 'kich_ban'],
      ['giao-viec/tat-ca', '.assign-table', 'giao_clip'], ['xuat', '.ops-card .ops-buckets', 'xuat']]) {
      await p.goto(`${base}/#/p/${pid}/${area}`);
      await p.waitForSelector(sel, { timeout: 20000 });
      if (area === 'xuat') await (await p.$('.ops-card')).scrollIntoViewIfNeeded();
      const over = await p.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      ok(`${w}x${h} ${name}: không tràn ngang`, !over);
      await shot(p, `kich_thuoc_${w}_${name}`);
    }
    await p.context().close();
  }
  ok('Không có lỗi JavaScript trên các trang đã mở', res.loi_console.length === 0, res.loi_console.slice(0, 5));
  fs.writeFileSync(`${out}/ket_qua_giao_dien.json`, JSON.stringify(res, null, 1));
  console.log(`\n${res.kiem.filter((k) => k.dat).length}/${res.kiem.length} đạt -> ${out}/ket_qua_giao_dien.json`);
  await b.close();
})().catch((e) => { console.error(e); process.exit(1); });

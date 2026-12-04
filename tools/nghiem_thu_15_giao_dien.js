// Nghiệm thu GIAO DIỆN 1.5 (Playwright, Chromium): app chỉ lên ý tưởng + tạo ảnh ([app] clip_workflow = false, mặc định).
//
//  - Thanh khu vực còn 4 khu: Bài hát / Kịch bản / Duyệt ảnh / Bàn giao; đường dẫn cũ (giao-viec, xuat, chuyen-dong) mở Bàn giao
//  - Bàn giao: tải gói bàn giao (.zip, không còn giọng tách / cột hát nhép), bảng từng cảnh, xuất bộ Premiere + bản xem thử ảnh tĩnh
//  - Không còn công cụ hát nhép (stem giọng, "Cảnh hát nhép", nhập / duyệt clip, nút "Clip đã chọn", nhóm lỗi "Khẩu hình")
//  - Máy chủ chặn API giao / nhận clip và xuất MV hoàn chỉnh; dự án 1.4 đã có clip vẫn mở được
//  - Không tràn ngang ở 1366x768, 1536x864, 1920x1080; ghi lỗi console
//
// Cần: app chạy TẮT đăng nhập (hoặc đã đăng nhập sẵn) trên bản sao dữ liệu có một dự án 1.4.
// Chạy: node tools/nghiem_thu_15_giao_dien.js <base_url> <project_id> <thư mục ảnh> [tệp kết quả .json]
const { chromium } = require('playwright');
const fs = require('fs');

const [base, pid, out, resPath] = process.argv.slice(2);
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
    await p.waitForTimeout(500);
    await p.screenshot({ path: `${out}/${name}.jpg`, type: 'jpeg', quality: 82 });
    res.anh.push(`${name}.jpg`);
  };
  const go = async (p, hash) => {
    await p.goto(`${base}/#/p/${pid}/${hash}`);
    await p.waitForSelector('nav.steps.areas a.step');
    await p.waitForTimeout(700);
  };
  const noOverflow = (p) => p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)
  const text = (p) => p.evaluate(() => document.body.innerText)

  const p = await page(1536, 864);

  // ---------------- trang chủ + cài đặt
  await p.goto(base + '/');
  await p.waitForSelector('.project-grid');
  const mvOpts = await p.$$eval('.new-project select', (ss) => {
    const s = ss.find((x) => [...x.options].some((o) => o.text === 'Kể chuyện'))
    return s ? { value: s.value, opts: [...s.options].map((o) => o.text) } : null
  });
  ok('Trang chủ: loại MV mặc định "Một ca sĩ", không còn "hát nhép"', mvOpts && mvOpts.value === 'Một ca sĩ' && !mvOpts.opts.some((o) => /hát nhép/.test(o)), mvOpts);
  await p.goto(base + '/#/cai-dat');
  await p.waitForSelector('text=Phạm vi app', { timeout: 15000 });
  ok('Cài đặt: thẻ "Phạm vi app" báo chỉ lên ý tưởng + tạo ảnh', /chỉ lên ý tưởng và tạo ảnh/.test(await text(p)));
  await shot(p, '01_cai_dat_pham_vi');

  // ---------------- 4 khu vực + đường dẫn cũ
  await go(p, 'bai-hat');
  const areas = await p.$$eval('nav.steps.areas a.step .lbl', (xs) => xs.map((x) => x.textContent));
  ok('Thanh khu vực còn 4 khu, khu cuối là Bàn giao', areas.length === 4 && /Bàn giao/.test(areas[3]) && !areas.some((a) => /clip|Xuất MV/.test(a)), areas);
  for (const old of ['giao-viec', 'xuat', 'chuyen-dong']) {
    await go(p, old);
    const active = await p.$eval('nav.steps.areas a.step.active .lbl', (x) => x.textContent);
    ok(`Đường dẫn cũ #/…/${old} mở khu Bàn giao`, /Bàn giao/.test(active), active);
  }

  // ---------------- khu 1: không còn công cụ stem giọng / điều khiển môi
  await go(p, 'bai-hat');
  const t1 = await text(p);
  ok('Bài hát: không còn "Căn stem giọng" / "Giọng hát điều khiển môi"', !/Căn stem giọng|điều khiển môi/.test(t1));
  ok('Bài hát: chế độ "Một ca sĩ (mặc định)"', /Một ca sĩ \(mặc định\)/.test(t1) && !/Một ca sĩ hát nhép \(mặc định\)/.test(t1));
  const mv1 = await p.$$eval('select', (ss) => ss.map((x) => x.value).find((v) => /Một ca sĩ|Kể chuyện|Phong cảnh/.test(v)));
  ok('Bài hát: loại MV của dự án cũ hiện "Một ca sĩ"', mv1 === 'Một ca sĩ', mv1);
  await shot(p, '02_bai_hat');

  // ---------------- khu 2: tab chỉ dẫn chuyển động, không nhập clip / hát nhép
  await go(p, 'kich-ban/canh');
  await p.waitForSelector('.card-scene');
  await p.click('.card-scene >> nth=1');
  const tabBtn = p.locator('.tabs button', { hasText: 'Chỉ dẫn chuyển động' });
  ok('Kịch bản: tab "Chỉ dẫn chuyển động" (không đếm clip)', (await tabBtn.count()) === 1);
  if (await tabBtn.count()) await tabBtn.click();
  await p.waitForTimeout(400);
  const t2 = await text(p);
  ok('Tab chuyển động: còn chỉ dẫn cho người làm, không còn "Nhập clip" / "Cảnh hát nhép" / phiên bản clip',
    /Chỉ dẫn chuyển động cho người làm/iu.test(t2) && !/Nhập clip đã làm|Cảnh hát nhép|Các phiên bản clip|Tải clip có sẵn/iu.test(t2));
  ok('Dự án 1.4 có clip: thẻ cảnh hiện theo ảnh, không "Đã chọn clip"', !/Đã chọn clip/.test(t2));
  ok('Dải cảnh: không còn nhãn hát nhép / clip', (await p.locator('.lip-badge, .cs-clip').count()) === 0);
  await shot(p, '03_kich_ban_chi_dan_chuyen_dong');

  // ---------------- khu 3: duyệt ảnh — không có nút "Clip đã chọn", nhóm lỗi không còn "Khẩu hình"
  await go(p, 'duyet');
  const t3 = await text(p);
  ok('Duyệt ảnh: không có nút "Clip đã chọn"', !/Clip đã chọn/.test(t3));
  const fixBtn = p.locator('button.fix-btn').first();
  if (await fixBtn.count()) {
    await fixBtn.click();
    await p.waitForSelector('.fix-pop');
    const chips = await p.$$eval('.fix-pop .chips button', (xs) => xs.map((x) => x.textContent));
    ok('Ghi chú cần sửa: không còn nhóm lỗi "Khẩu hình"', chips.length > 0 && !chips.some((c) => /Khẩu hình/.test(c)), chips);
    await shot(p, '04_duyet_can_sua');
    await p.click('.fix-pop button.ghost');
  } else ok('Duyệt ảnh: có nút Cần sửa', false);

  // ---------------- khu 4: Bàn giao
  await go(p, 'ban-giao');
  await p.waitForSelector('.handoff-table tbody tr', { timeout: 20000 });
  const rows = await p.locator('.handoff-table tbody tr').count();
  ok('Bàn giao: bảng từng cảnh có dòng', rows > 0, rows);
  const t4 = await text(p);
  ok('Bàn giao: không còn "Xuất bản chính" / "Giao clip"', !/Xuất bản chính|Giao clip|Nhập clip/.test(t4));
  ok('Bàn giao: có nút bộ Premiere ảnh tĩnh + bản xem thử', /Xuất bộ dựng Premiere \(ảnh tĩnh\)/.test(t4) && /Xuất bản xem thử/.test(t4));
  const packHref = await p.getAttribute('a.btn.primary.big', 'href');
  const pack = await p.request.get(base + packHref);
  const cd = pack.headers()['content-disposition'] || '';
  ok('Gói bàn giao tải được (.zip, tên _ban_giao)', pack.status() === 200 && /_ban_giao\.zip/.test(cd), { status: pack.status(), cd });
  const zipBuf = await pack.body();
  const zipTxt = zipBuf.toString('latin1');
  ok('Gói bàn giao: không có giọng tách (_giong.wav)', !/_giong\.wav/.test(zipTxt));
  const promptCell = await p.locator('.handoff-table .ho-prompt-text').first().innerText();
  ok('Prompt tiếng Anh không đòi khớp môi', promptCell.length > 0 && !/lip[ -]?sync|mouth movements match/i.test(promptCell), promptCell.slice(0, 120));
  for (const [w, h] of [[1366, 768], [1536, 864], [1920, 1080]]) {
    const q = w === 1536 ? p : await page(w, h);
    if (q !== p) { await q.goto(`${base}/#/p/${pid}/ban-giao`); await q.waitForSelector('.handoff-table tbody tr', { timeout: 20000 }) }
    ok(`Bàn giao ${w}x${h}: không tràn ngang`, await noOverflow(q));
    await shot(q, `05_ban_giao_${w}`);
    if (q !== p) await q.context().close();
  }

  // xuất bộ Premiere ảnh tĩnh qua nút
  const before = await p.locator('.export-card').count();
  await p.click('button:has-text("Xuất bộ dựng Premiere (ảnh tĩnh)")');
  await p.waitForFunction((n) => document.querySelectorAll('.export-card').length > n, before, { timeout: 240000 });
  const card = await p.locator('.export-card').first().innerText();
  ok('Bấm xuất bộ Premiere -> có bản "Bộ dựng Premiere (ảnh tĩnh)"', /Bộ dựng Premiere \(ảnh tĩnh\)/.test(card), card.slice(0, 120));
  const dl = await p.locator('.export-card').first().locator('a.btn', { hasText: 'Tải về' }).getAttribute('href');
  const prem = await (await p.request.get(base + dl)).body();
  const premTxt = prem.toString('latin1');
  ok('Bộ Premiere dựng bằng ảnh đã duyệt (không lấy clip cũ .mp4 của dự án 1.4)', prem.length > 0 && !/\/\d{2}_sc_[a-z0-9]+\.mp4/.test(premTxt) && /\/\d{2}_sc_[a-z0-9]+\.png/.test(premTxt) && /anh_goc\//.test(premTxt));
  ok('Khu Bàn giao đánh dấu xong (✓) khi có bộ Premiere',
    /✓/.test(await p.$eval('nav.steps.areas a.step:last-child .n', (x) => x.textContent)));
  await p.locator('.ops-card').scrollIntoViewIfNeeded();
  const ops = await p.locator('.ops-card').innerText();
  ok('Đo lường: chỉ giờ làm / giờ máy / lượt ảnh / tiền API (không còn clip trả sửa, ghi lô)',
    /giờ máy/.test(ops) && !/clip trả sửa|Ghi chi phí lô|chờ duyệt clip/.test(ops));
  await shot(p, '06_ban_giao_da_xuat_premiere');

  // ---------------- máy chủ chặn luồng clip
  const r1 = await p.request.post(`${base}/api/projects/${pid}/assignments`, { data: { scene_ids: [] } });
  const r2 = await p.request.post(`${base}/api/projects/${pid}/export`, { data: { kind: 'final', idempotency_key: 'nt15-' + Date.now() } });
  const j1 = await r1.json().catch(() => ({}));
  ok('API giao clip bị chặn (400, báo app chỉ ý tưởng + ảnh)', r1.status() === 400 && /ý tưởng và tạo ảnh/.test(j1.detail || ''), { s: r1.status(), j1 });
  ok('API xuất MV hoàn chỉnh bị chặn (400)', r2.status() === 400, r2.status());

  ok('Không có lỗi console', res.loi_console.length === 0, res.loi_console.slice(0, 5));
  await b.close();
  const pass = res.kiem.filter((k) => k.dat).length;
  console.log(`\n${pass}/${res.kiem.length} điểm kiểm đạt`);
  if (resPath) fs.writeFileSync(resPath, JSON.stringify(res, null, 2));
  process.exit(pass === res.kiem.length ? 0 : 1);
})();

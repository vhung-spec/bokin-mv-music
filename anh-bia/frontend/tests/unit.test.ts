/** Kiểm thử đơn vị phần thuần TypeScript của trình sửa (không cần trình duyệt): npm run test:unit */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { History, historyFor, noteTip, MAX_THUMBS } from '../src/thumbnail/engine/history'
import { Saver, withRetry, exportKey } from '../src/thumbnail/engine/saver'
import { applyPreset, defaultDesign, plain, splitTitle } from '../src/thumbnail/engine/design'
import type { Design } from '../src/thumbnail/engine/design'
import { runChecks } from '../src/thumbnail/engine/checks'
import { withAlpha } from '../src/thumbnail/engine/render'
import type { LayoutInfo } from '../src/thumbnail/engine/render'
import { matches } from '../src/thumbnail/ThumbList'
import { proposalToDesign, staleReason } from '../src/thumbnail/AiSuggest'
import { autoFix } from '../src/thumbnail/engine/aifix'
import type { Issue } from '../src/thumbnail/engine/checks'
import { hitPart, partLabel } from '../src/thumbnail/ThumbEditor'

const tick = (ms = 0) => new Promise((r) => setTimeout(r, ms))

// ------------------------------------------------------------------ hoàn tác / làm lại
test('một lần kéo = một bước, dù kéo lâu', () => {
  const h = new History<number>()
  h.record(0, 'drag:1', 0)
  h.record(1, 'drag:1', 5000)
  h.record(2, 'drag:1', 9000)
  assert.equal(h.size.undo, 1)
  assert.equal(h.undo(3), 0)
})

test('gõ một mạch = một bước; ngừng > 1,2 s thì bước mới; không nhóm = luôn bước riêng', () => {
  const h = new History<string>()
  h.record('', 'field:title', 0)
  h.record('M', 'field:title', 300)
  h.record('Mư', 'field:title', 600)
  assert.equal(h.size.undo, 1)
  h.record('Mưa', 'field:title', 3000)
  assert.equal(h.size.undo, 2)
  h.record('Mưa C', undefined, 3100) // đổi bộ chữ / sửa theo cảnh báo / dùng gợi ý AI
  h.record('Mưa Ch', undefined, 3150)
  assert.equal(h.size.undo, 4)
})

test('seal() cắt nhóm; hoàn tác rồi làm việc mới thì mất "làm lại"', () => {
  const h = new History<number>()
  h.record(0, 'slider:glow', 0)
  h.seal()
  h.record(1, 'slider:glow', 10)
  assert.equal(h.size.undo, 2)
  assert.equal(h.undo(2), 1)
  assert.equal(h.redo(1), 2)
  assert.equal(h.undo(2), 1)
  assert.ok(h.canRedo)
  h.record(1, undefined)
  assert.ok(!h.canRedo)
})

test('giới hạn số bước', () => {
  const h = new History<number>(5)
  for (let i = 0; i < 12; i++) h.record(i)
  assert.equal(h.size.undo, 5)
  let cur = 12, last = -1
  for (let v = h.undo(cur); v !== null; v = h.undo(cur)) { last = v; cur = v }
  assert.equal(last, 7)
})

test('lịch sử riêng từng ảnh bìa; thiết kế trên máy chủ đổi thì bỏ lịch sử cũ; giữ tối đa MAX_THUMBS', () => {
  const a = historyFor('a', { v: 1 })
  a.record({ v: 0 })
  noteTip('a', { v: 1 })
  const b = historyFor('b', { v: 9 })
  assert.notEqual(a, b)
  assert.equal(historyFor('a', { v: 1 }), a) // quay lại ảnh bìa a: còn hoàn tác được
  assert.ok(historyFor('a', { v: 1 }).canUndo)
  assert.notEqual(historyFor('a', { v: 2 }), a) // người khác sửa -> lịch sử mới
  for (let i = 0; i < MAX_THUMBS + 3; i++) historyFor(`x${i}`, i)
  assert.ok(!historyFor('b', { v: 9 }).canUndo)
})

// ------------------------------------------------------------------ tự lưu + xuất
type R = { rev: number }
function fakeServer() {
  const s = { rev: 1, saved: [] as unknown[], fail: 0 as number, conflictOnce: false }
  const save = async (d: unknown, base: number): Promise<R> => {
    await tick(5)
    if (s.fail) { s.fail--; throw Object.assign(new TypeError('Failed to fetch'), { status: 0 }) }
    if (s.conflictOnce || base !== s.rev) { s.conflictOnce = false; throw Object.assign(new Error('409'), { status: 409 }) }
    s.rev++
    s.saved.push(d)
    return { rev: s.rev }
  }
  return { s, save }
}

test('tự lưu gộp các lần sửa liên tiếp, lưu bản cuối', async () => {
  const { s, save } = fakeServer()
  const states: string[] = []
  const sv = new Saver<string, R>({ rev: 1, delay: 20, save, onState: (x) => states.push(x) })
  sv.queue('a'); sv.queue('ab'); sv.queue('abc')
  assert.equal(sv.status, 'pending')
  await tick(40)
  await sv.idle()
  assert.deepEqual(s.saved, ['abc'])
  assert.equal(sv.status, 'saved')
  assert.ok(states.includes('saving'))
})

test('xuất trong lúc đang tự lưu: chạy sau lần lưu, dùng rev mới, thay đổi sau lúc bấm lưu sau', async () => {
  const { s, save } = fakeServer()
  const sv = new Saver<string, R>({ rev: 1, delay: 1000, save })
  sv.queue('sửa trước khi bấm')
  const order: string[] = []
  const exp = sv.serialRec(async (rev) => {
    order.push(`xuất@rev${rev}`)
    await tick(5)
    s.rev++
    return { rev: s.rev }
  })
  sv.queue('sửa sau khi bấm')
  await exp
  await sv.idle()
  assert.deepEqual(s.saved, ['sửa trước khi bấm', 'sửa sau khi bấm'])
  assert.deepEqual(order, ['xuất@rev2'])
  assert.equal(sv.rev, 4)
})

test('409: giữ thiết kế đang sửa, ngừng tự lưu', async () => {
  const { s, save } = fakeServer()
  let kept: unknown = null
  const sv = new Saver<string, R>({ rev: 1, delay: 5, save, onConflict: (d) => { kept = d } })
  s.conflictOnce = true
  sv.queue('bản của tôi')
  await tick(20); await sv.idle()
  assert.equal(sv.status, 'conflict')
  assert.equal(kept, 'bản của tôi')
  sv.queue('sửa tiếp')
  await tick(20)
  assert.equal(s.saved.length, 0)
  await assert.rejects(sv.serialRec(async () => ({ rev: 9 })), /người khác/)
})

test('mất mạng: "Chưa lưu được", Thử lại thì lưu đúng bản đó', async () => {
  const { s, save } = fakeServer()
  const sv = new Saver<string, R>({ rev: 1, delay: 5, save })
  s.fail = 1
  sv.queue('x')
  await tick(20); await sv.idle()
  assert.equal(sv.status, 'error')
  assert.equal(sv.pendingDesign(), 'x')
  sv.retry(); await sv.idle()
  assert.equal(sv.status, 'saved')
  assert.deepEqual(s.saved, ['x'])
})

test('gửi bản xuất: thử lại khi mạng lỗi, không thử lại khi 409 / 413', async () => {
  let n = 0
  const r = await withRetry(async () => { if (n++ < 2) throw Object.assign(new TypeError('net'), { status: 0 }); return 'ok' }, 3, async () => {})
  assert.equal(r, 'ok'); assert.equal(n, 3)
  let m = 0
  await assert.rejects(withRetry(async () => { m++; throw Object.assign(new Error('x'), { status: 409 }) }, 3, async () => {}))
  assert.equal(m, 1)
  assert.match(exportKey(), /^[A-Za-z0-9_-]{8,64}$/)
  assert.notEqual(exportKey(), exportKey())
})

// ------------------------------------------------------------------ tìm kiếm không dấu
test('tìm "mua chieu" thấy "Mưa Chiều"; đ/Đ; nhiều từ', () => {
  const t = { name: 'Mưa Chiều', title: 'Mưa Chiều', singer: 'Thúy Lan' }
  assert.ok(matches(t, 'mua chieu'))
  assert.ok(matches(t, 'MƯA'))
  assert.ok(matches(t, 'thuy lan'))
  assert.ok(matches(t, 'chieu thuy'))
  assert.ok(!matches(t, 'mua dong'))
  assert.ok(matches({ name: 'Đêm Đông', title: '', singer: 'Đàm' }, 'dem dong dam'))
  assert.ok(matches({ name: 'x', title: null as unknown as string, singer: undefined as unknown as string }, ''))
  assert.equal(plain('Đường Xưa'), 'duong xua')
})

// ------------------------------------------------------------------ AI về muộn
test('đề xuất AI cho bản cũ: báo đổi ảnh gốc / nội dung', () => {
  const now = { bg: 'a1', title: 'Mưa Chiều', singer: 'Thúy Lan', template: 'mv' }
  assert.equal(staleReason({ ...now }, now), '')
  assert.equal(staleReason({ ...now, bg: 'a0' }, now), 'ảnh gốc')
  assert.equal(staleReason({ ...now, title: 'Mưa Hồng' }, now), 'nội dung')
  assert.equal(staleReason({ ...now, bg: 'a0', singer: 'Lệ Thu' }, now), 'ảnh gốc và nội dung')
  assert.equal(staleReason({ ...now, title: 'mưa chiều ' }, now), '')
  // bấm dùng phương án mẫu "Sáng tác" không làm các phương án khác thành "của bản trước"; đổi sang album thì có
  assert.equal(staleReason({ ...now, template: 'mv-credit' }, now), '')
  assert.equal(staleReason({ ...now, template: 'album' }, now), 'nội dung')
})

// ------------------------------------------------------------------ cảnh báo có chỗ + cách sửa
const box = (x: number, y: number, w: number, h: number) => ({ x, y, w, h })
function info(over: Partial<LayoutInfo> = {}): LayoutInfo {
  return { placed: [{ role: 'title', box: box(760, 200, 400, 200), size: 120 }, { role: 'singer', box: box(800, 450, 300, 40), size: 30 }],
    parts: [], block: null, faces: [], titleMin: 120, trackSize: null, trackCols: 1, personCut: [], ...over }
}
const design = (): Design => ({ ...defaultDesign({ title: 'Mưa Chiều', singer: 'Thuy Lan', side: 'right' }) })

test('sai dấu ca sĩ: "Sửa thành" và "Giữ cách viết" (không nhắc lại)', () => {
  const cat = { songs: [{ title: 'Mưa Chiều' }], singers: ['Thúy Lan'], composers: [] }
  const d = design()
  const iss = runChecks(d, info(), cat, null).find((i) => i.text.startsWith('Ca sĩ'))!
  assert.match(iss.text, /Ca sĩ "Thuy Lan" khác danh mục \("Thúy Lan"\)/)
  assert.equal(iss.fix!.label, 'Sửa thành "Thúy Lan"')
  assert.equal(iss.fix!.apply(d).fields.singer, 'Thúy Lan')
  assert.equal(iss.alt!.label, 'Giữ cách viết')
  const kept = iss.alt!.apply(d)
  assert.ok(!runChecks(kept, info(), cat, null).some((i) => i.text.startsWith('Ca sĩ')))
})

test('chữ chạm ô thời lượng: nói rõ chỗ, "Dời chữ lên" vừa đủ', () => {
  const d = design()
  const inf = info({ placed: [{ role: 'title', box: box(900, 500, 300, 170), size: 100 }] })
  const iss = runChecks(d, inf, null, null).find((i) => /thời lượng/.test(i.text))!
  assert.equal(iss.text, 'Tên bài chạm ô thời lượng video (góc dưới phải)')
  assert.equal(iss.fix!.label, 'Dời chữ lên')
  const moved = iss.fix!.apply(d)
  assert.equal(moved.offset.y, -(670 - 650 + 8))
})

test('album: tiêu đề nhỏ khác cảnh báo danh sách bài khó đọc', () => {
  const d = { ...defaultDesign({ title: 'Tình Ca Xưa', template: 'album' }) }
  d.fields = { ...d.fields, tracks: Array.from({ length: 12 }, (_, i) => `Bài ${i + 1}`) }
  const iss = runChecks(d, info({ titleMin: 30, trackSize: 11, trackCols: 1 }), null, null)
  assert.ok(iss.some((i) => i.text.startsWith('Tiêu đề album nhỏ')))
  const tr = iss.find((i) => i.text.startsWith('Danh sách bài (12 bài)'))!
  assert.equal(tr.fix!.label, 'Chia 2 cột')
})

// ------------------------------------------------------------------ mẫu của kênh
test('tạo từ mẫu: lấy phong cách, giữ tên bài / ca sĩ của ảnh bìa mới', () => {
  const base = defaultDesign({ title: 'Mưa Chiều', singer: 'Thúy Lan', side: 'left' })
  const d = applyPreset(base, { side: 'auto', theme: 'vang', style: { textScale: 1.2 }, fields: { kicker: 'NHẠC XƯA' } }, { side: 'right', theme: 'tim' })
  assert.equal(d.side, 'right'); assert.equal(d.sideMode, 'auto')
  assert.equal(d.theme, 'vang')
  assert.equal(d.style.textScale, 1.2)
  assert.equal(d.fields.kicker, 'NHẠC XƯA')
  assert.deepEqual(d.fields.title, splitTitle('Mưa Chiều'))
  assert.equal(d.fields.singer, 'Thúy Lan')
  assert.equal(applyPreset(base, null, { side: 'right', theme: 'tim' }), base)
})

test('chữ vừa sát mép dưới vừa chạm ô thời lượng: bấm nút nào cũng hết cả hai', () => {
  const d = design()
  const inf = info({ placed: [{ role: 'title', box: box(980, 600, 280, 116), size: 100 }] })
  const iss = runChecks(d, inf, null, null)
  const edge = iss.find((i) => /sát mép dưới/.test(i.text))!
  const time = iss.find((i) => /thời lượng/.test(i.text))!
  for (const fx of [edge.fix!, time.fix!]) {
    const dy = fx.apply(d).offset.y
    const moved = info({ placed: [{ role: 'title', box: box(980, 600 + dy, 280, 116), size: 100 }] })
    assert.ok(!runChecks(d, moved, null, null).some((i) => /thời lượng|sát mép/.test(i.text)), `${fx.label} ${dy}`)
  }
})

test('"Dời chữ vào trong" không đẩy dòng dưới cùng vào ô thời lượng', () => {
  const d = design()
  // dòng ca sĩ đang nằm hẳn dưới khung (chưa chạm ô thời lượng), dòng chữ nhỏ tràn mép dưới
  const at = (dy: number) => info({ placed: [{ role: 'title', box: box(900, 560 + dy, 300, 120), size: 100 },
    { role: 'kicker', box: box(950, 690 + dy, 200, 24), size: 20 }, { role: 'singer', box: box(1000, 730 + dy, 200, 40), size: 30 }] })
  const fx = runChecks(d, at(0), null, null).find((i) => /sát mép dưới/.test(i.text))!.fix!
  const dy = fx.apply(d).offset.y
  assert.deepEqual(runChecks(d, at(dy), null, null).filter((i) => /thời lượng|sát mép/.test(i.text)).map((i) => i.text), [])
})

test('withAlpha: độ trong nằm trong màu (không dùng opacity của Fabric — opacity + bóng tạo khung mờ quanh chữ)', () => {
  assert.equal(withAlpha('rgba(175,125,255,0.95)', 0.5), 'rgba(175,125,255,0.475)')
  assert.equal(withAlpha('#d9ccff', 0.9), 'rgba(217,204,255,0.9)')
  assert.equal(withAlpha('rgb(1, 2, 3)', 0.5), 'rgba(1,2,3,0.5)')
})

// ------------------------------------------------------------------ kéo riêng từng dòng chữ
test('bấm vào ảnh: chọn phần chữ nhỏ nhất dưới con trỏ, chỗ trống = cả khối', () => {
  const parts = [
    { key: 'title-0', box: { x: 600, y: 100, w: 300, h: 120 } },
    { key: 'swash', box: { x: 560, y: 200, w: 380, h: 20 } },
    { key: 'singer', box: { x: 580, y: 240, w: 340, h: 40 } },
  ]
  assert.equal(hitPart(parts, 700, 150), 'title-0')
  assert.equal(hitPart(parts, 700, 210), 'swash') // khung gạch hoa nhỏ hơn, nằm trong khung dòng tên bài
  assert.equal(hitPart(parts, 700, 284), 'singer') // nới 8 px cho dễ bấm
  assert.equal(hitPart(parts, 100, 100), null)
  assert.equal(partLabel('title-1', 'mv'), 'Tên bài – dòng 2')
  assert.equal(partLabel('title-0', 'album'), 'Tên album – dòng 1')
  assert.equal(partLabel('kicker', 'mv'), 'Dòng nhỏ phía trên')
  assert.equal(partLabel('kicker', 'mv-credit'), 'Dòng nhỏ phía dưới')
})

test('thiết kế cũ chưa có moves vẫn dùng được', () => {
  const d = defaultDesign({ title: 'Một cõi đi về' })
  assert.equal(d.moves, undefined)
  const old = JSON.parse(JSON.stringify(d)) as Design
  assert.deepEqual(applyPreset(old, null, { side: 'right', theme: 'tim' }), old)
})

// ------------------------------------------------------------------ gợi ý bố cục: tự kiểm tra + tự sửa phương án
test('tự sửa phương án: áp dụng cách sửa đến khi hết cảnh báo, bỏ bước làm tệ hơn, không sửa chữ đã gõ', () => {
  const d0 = defaultDesign({ title: 'Một cõi đi về' })
  // giả lập bộ kiểm tra: chồng dòng khi giãn dòng < 1.5; "Giữ cách viết" không bao giờ tự áp dụng
  const ev = (d: Design): Issue[] => {
    const out: Issue[] = [{ level: 'warn', text: 'Tên ca sĩ gần giống danh mục', fix: { label: 'Giữ cách viết', apply: (x) => ({ ...x, spellOk: ['x'] }) } }]
    if ((d.style.lineGap ?? 1) < 1.5) out.push({ level: 'warn', text: 'Hai dòng tên bài chồng lên nhau',
      fix: { label: 'Giãn dòng thêm', apply: (x) => ({ ...x, style: { ...x.style, lineGap: (x.style.lineGap ?? 1) + 0.3 } }) } })
    return out
  }
  const r = autoFix(d0, ev)
  assert.equal(r.design.style.lineGap, 1.6)
  assert.deepEqual(r.fixed, ['Giãn dòng thêm', 'Giãn dòng thêm'])
  assert.equal(r.issues.length, 1)
  assert.equal(r.design.spellOk, undefined)
  // bước sửa sinh thêm cảnh báo: bị bỏ, giữ thiết kế cũ
  const worse = (d: Design): Issue[] => d.side === 'left'
    ? [{ level: 'warn', text: 'a' }, { level: 'warn', text: 'b' }]
    : [{ level: 'warn', text: 'Tên bài đè lên mặt ca sĩ', fix: { label: 'Đưa chữ sang trái', apply: (x) => ({ ...x, side: 'left' }) } }]
  const r2 = autoFix(d0, worse)
  assert.equal(r2.design.side, d0.side)
  assert.deepEqual(r2.fixed, [])
})

test('phương án Claude → thiết kế: họa tiết, dòng nhỏ dưới ca sĩ, giãn dòng, nền vẽ sẵn; đề xuất cũ giữ như đang có', () => {
  const cur = { ...defaultDesign({ title: 'Mưa chiều' }), moves: { 'title-0': { x: 10, y: 0 } } }
  const base = { label: 'A', why: '', template: 'mv' as const, side: 'right' as const, theme: 'kim' as const,
    title_lines: splitTitle('Một cõi đi về'), kicker: 'MV OFFICIAL', singer: 'Ngọc Miên', credit_label: '', composer: '',
    album_label: '', subtitle: '', serif_font: 'playfair', script_font: 'great-vibes', text_scale: 1, glow: 1, shade: 0.3,
    sparkle: true, swash: true }
  const d = proposalToDesign({ ...base, ornament: 'star', kicker_below: true, line_gap: 1.2, caps_font: 'eb-garamond', background_scene: 'hoa-dao' }, cur)
  assert.equal(d.style.ornament, 'star')
  assert.equal(d.style.kickerBelow, true)
  assert.equal(d.style.lineGap, 1.2)
  assert.equal(d.style.caps, 'eb-garamond')
  assert.equal(d.person.swap, true)
  assert.equal(d.person.scene, 'hoa-dao')
  assert.deepEqual(d.moves, {})
  const old = proposalToDesign(base, cur)
  assert.equal(old.style.ornament, cur.style.ornament)
  assert.equal(old.style.lineGap, cur.style.lineGap)
  assert.equal(old.person.swap, cur.person.swap)
  // '' = Claude thấy ảnh gốc đẹp: bỏ nền vẽ sẵn đang ghép; nền nhân viên tự tải lên thì giữ
  const swapped = { ...cur, person: { ...cur.person, swap: true, scene: 'tet-do' } }
  assert.equal(proposalToDesign({ ...base, background_scene: '' }, swapped).person.swap, false)
  assert.equal(proposalToDesign(base, swapped).person.swap, true)
  const up = { ...cur, person: { ...cur.person, swap: true, scene: 'upload' } }
  assert.equal(proposalToDesign({ ...base, background_scene: '' }, up).person.swap, true)
})

test('phương án Claude → thiết kế: bóng đổ, viền, dòng nhấn màu, khẩu hiệu', () => {
  const cur = { ...defaultDesign({ title: 'Mưa chiều' }) }
  const base = { label: 'A', why: '', template: 'mv' as const, side: 'right' as const, theme: 'kim' as const,
    title_lines: splitTitle('Xuân này con không về'), kicker: '', singer: 'Ngọc Miên', credit_label: '', composer: '',
    album_label: '', subtitle: '', serif_font: 'spectral-sc', script_font: 'pacifico', text_scale: 1, glow: 1, shade: 0.3,
    sparkle: true, swash: true }
  const d = proposalToDesign({ ...base, drop_shadow: 0.5, outline: 0.3, accent_line: 1, accent_theme: 'do', tagline: 'BOLERO XƯA' }, cur)
  assert.equal(d.style.dropShadow, 0.5)
  assert.equal(d.style.outline, 0.3)
  assert.equal(d.style.accentLine, 1)
  assert.equal(d.style.accentTheme, 'do')
  assert.equal(d.fields.tagline, 'BOLERO XƯA')
  // -1 hoặc tông nhấn trùng tông chung: bỏ nhấn đang có
  const off = proposalToDesign({ ...base, accent_line: -1, accent_theme: 'kim' }, d)
  assert.equal(off.style.accentLine, undefined)
  assert.equal(off.style.accentTheme, undefined)
  // đề xuất cũ (không có trường mới): giữ như đang có
  const old = proposalToDesign(base, d)
  assert.equal(old.style.accentTheme, 'do')
  assert.equal(old.style.dropShadow, 0.5)
  assert.equal(old.fields.tagline, 'BOLERO XƯA')
})

test('phương án Claude → thiết kế: đổi nền kèm dời / phóng / lật ca sĩ; giữ ảnh gốc thì không đụng', () => {
  const cur = defaultDesign({ title: 'Mưa chiều' })
  const base = { label: 'A', why: '', template: 'mv' as const, side: 'right' as const, theme: 'kim' as const,
    title_lines: splitTitle('Mưa chiều'), kicker: '', singer: 'Ngọc Miên', credit_label: '', composer: '',
    album_label: '', subtitle: '', serif_font: 'playfair', script_font: 'great-vibes', text_scale: 1, glow: 1, shade: 0.3,
    sparkle: true, swash: true }
  const d = proposalToDesign({ ...base, background_scene: 'phong-tra', person_x: -0.1, person_y: 0.05, person_scale: 1.2, person_flip: true }, cur)
  assert.equal(d.person.swap, true)
  assert.equal(d.person.scene, 'phong-tra')
  assert.equal(d.person.x, -128)
  assert.equal(d.person.y, 36)
  assert.equal(d.person.scale, 1.2)
  assert.equal(d.person.flip, true)
  // giữ ảnh gốc (''): không dời ca sĩ (trên ảnh gốc chỗ cũ vẫn còn ca sĩ)
  const keep = proposalToDesign({ ...base, background_scene: '', person_x: 0.2, person_scale: 1.3 }, cur)
  assert.equal(keep.person.swap, false)
  assert.equal(keep.person.x, 0)
  assert.equal(keep.person.scale, 1)
})

test('lộ đường cắt của ảnh gốc: "Kéo ca sĩ che đường cắt" dời vừa đủ; cắt hai cạnh đối nhau thì phóng to', () => {
  const d = { ...design(), person: { ...design().person, swap: true, scene: 'phong-tra', x: -60, y: 30, scale: 1 } }
  const iss = runChecks(d, info({ personCut: ['trên'], personCutFix: { dx: 0, dy: -30, grow: false } }), null, null).find((i) => /đường cắt/.test(i.text))!
  assert.equal(iss.fix!.label, 'Kéo ca sĩ che đường cắt')
  const f = iss.fix!.apply(d)
  assert.equal(f.person.y, -1)
  assert.equal(f.person.x, -60)
  assert.equal(f.person.scale, 1)
  const both = runChecks(d, info({ personCut: ['trên', 'dưới'], personCutFix: { dx: 0, dy: 0, grow: true } }), null, null).find((i) => /đường cắt/.test(i.text))!
  assert.equal(both.fix!.apply(d).person.scale, 1.08)
  // không có số liệu dời (bản cũ): về chỗ cũ
  const old = runChecks(d, info({ personCut: ['trái'] }), null, null).find((i) => /đường cắt/.test(i.text))!
  assert.equal(old.fix!.label, 'Ca sĩ về chỗ cũ')
})

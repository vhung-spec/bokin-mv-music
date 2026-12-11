/** Kiểm tra trước khi xuất (kế hoạch mục 2.3). Chỉ cảnh báo, không chặn xuất — trừ khi thiếu tên bài. */
import { H, W, plain, titleText } from './design'
import type { Design } from './design'
import { TIMESTAMP_ZONE } from './render'
import type { Box, LayoutInfo, PersonMap, Placed } from './render'

export interface Fix {
  label: string
  apply: (d: Design) => Design
}
export interface Issue {
  level: 'error' | 'warn' | 'info'
  /** nói rõ CHỖ nào và cách sửa, vd. "Tên bài chạm ô thời lượng video (góc dưới phải)" */
  text: string
  /** sửa một chạm (vd. "Dời chữ lên") */
  fix?: Fix
  /** cách thứ hai (vd. "Giữ cách viết" khi danh mục gợi ý sửa dấu) */
  alt?: Fix
}
export interface Catalog {
  songs: { title: string; composer?: string }[]
  singers: string[]
  composers: string[]
}

const area = (b: Box) => Math.max(0, b.w) * Math.max(0, b.h)
function inter(a: Box, b: Box): number {
  const x = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x))
  const y = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y))
  return x * y
}

/** Phần khung chữ bị người che (alpha ≥ 50 %), 0–1. */
export function personCover(m: PersonMap, b: Box): number {
  const x0 = Math.max(0, Math.floor(b.x / 4)), y0 = Math.max(0, Math.floor(b.y / 4))
  const x1 = Math.min(m.w, Math.ceil((b.x + b.w) / 4)), y1 = Math.min(m.h, Math.ceil((b.y + b.h) / 4))
  if (x1 <= x0 || y1 <= y0) return 0
  let hit = 0
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) if (m.a[y * m.w + x] >= 128) hit++
  return hit / ((x1 - x0) * (y1 - y0))
}

const ROLE_LABEL: Record<Placed['role'], string> = {
  title: 'Tên bài', kicker: 'Dòng chữ nhỏ', tagline: 'Khẩu hiệu', singer: 'Tên ca sĩ', credit: 'Dòng sáng tác', 'album-label': 'Chữ "Album"',
  subtitle: 'Dòng phụ', track: 'Danh sách bài', logo: 'Logo',
}
/** Tên phần chữ, viết hoa đầu câu ("Tên bài", "Tiêu đề album"…); lower: giữa câu. */
const roleName = (d: Design, r: Placed['role'], lower = false) => {
  const n = r === 'title' && d.template === 'album' ? 'Tiêu đề album' : ROLE_LABEL[r]
  return lower ? n.charAt(0).toLowerCase() + n.slice(1) : n
}

/** Tìm tên chuẩn trong danh mục khi chỉ khác dấu / hoa thường: "Mua chieu" → "Mưa Chiều". */
function canonical(name: string, list: string[]): { exact: boolean; match: string | null } {
  const n = name.normalize('NFC').trim()
  const p = plain(n)
  if (!p) return { exact: true, match: null }
  for (const x of list) if (x.normalize('NFC').toLocaleLowerCase('vi') === n.toLocaleLowerCase('vi')) return { exact: true, match: x }
  const hit = list.find((x) => plain(x) === p)
  return { exact: false, match: hit ?? null }
}

/** Độ sáng trung bình của ảnh đã vẽ trong một vùng (0–1). */
export function regionLuma(canvasEl: HTMLCanvasElement, b: Box): number {
  const ctx = canvasEl.getContext('2d', { willReadFrequently: true })
  if (!ctx) return 0
  const sx = canvasEl.width / W
  const x = Math.max(0, Math.floor(b.x * sx)), y = Math.max(0, Math.floor(b.y * sx))
  const w = Math.min(canvasEl.width - x, Math.ceil(b.w * sx)), h = Math.min(canvasEl.height - y, Math.ceil(b.h * sx))
  if (w <= 0 || h <= 0) return 0
  const data = ctx.getImageData(x, y, w, h).data
  let sum = 0, n = 0
  for (let i = 0; i < data.length; i += 16) {
    sum += 0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2]
    n++
  }
  return n ? sum / n / 255 : 0
}

/** số thứ tự bài như trên ảnh (dòng trống không được đánh số) */
const trackNo = (d: Design, i: number) => d.fields.tracks.slice(0, i + 1).filter((t) => t.trim()).length

export function runChecks(d: Design, info: LayoutInfo, catalog: Catalog | null, bgLuma: number | null,
  person: PersonMap | null = null): Issue[] {
  const out: Issue[] = []
  const texts = info.placed.filter((p) => p.role !== 'logo')
  const title = titleText(d.fields.title).trim()
  const pm = person && person.cx !== null ? person : null
  const behind = !!(pm && d.person?.behind)
  const otherLabel = d.side === 'right' ? 'trái' : 'phải'
  const otherSide = (x: Design): Design => ({ ...x, side: x.side === 'right' ? 'left' : 'right', sideMode: 'manual', offset: { x: 0, y: 0 } })
  const shift = (dx: number, dy: number) => (x: Design): Design => ({ ...x, offset: { x: Math.round(x.offset.x + dx), y: Math.round(x.offset.y + dy) } })
  const R = (r: Placed['role'], lower = false) => roleName(d, r, lower)

  if (!title) out.push({ level: 'error', text: `Chưa có ${d.template === 'album' ? 'tiêu đề album' : 'tên bài'} — nhập ở mục "Nội dung"` })

  // các dòng chữ chồng lên nhau (nét mực thật, kể cả dấu tiếng Việt và nét hoa viết tay)
  const lines = texts.filter((t) => t.role !== 'track')
  let pair: [Placed, Placed] | null = null
  for (let i = 0; i < lines.length && !pair; i++) for (let j = i + 1; j < lines.length; j++) {
    const a = lines[i].box, b = lines[j].box
    if (inter(a, b) > Math.min(area(a), area(b)) * 0.04) {
      pair = a.y <= b.y ? [lines[i], lines[j]] : [lines[j], lines[i]]
      break
    }
  }
  if (pair) out.push({ level: 'warn', text: pair[0].role === pair[1].role
    ? `Hai dòng ${R(pair[0].role, true)} chồng lên nhau`
    : `${R(pair[0].role)} chồng lên ${R(pair[1].role, true)}`,
  fix: { label: 'Giãn dòng thêm', apply: (x) => ({ ...x, style: { ...x.style, lineGap: Math.min(3, (x.style.lineGap ?? 1) + 0.6) } }) } })
  if (info.personCut?.length)
    out.push({ level: 'warn', text: `Mép ${info.personCut.join(', ')} của ảnh gốc cắt ngang ca sĩ — đường cắt đang lộ ra (kéo ca sĩ sát mép đó hoặc phóng to)`,
      fix: info.personCutFix
        ? { label: 'Kéo ca sĩ che đường cắt', apply: (x) => {
          // dời vừa đủ cho đường cắt ra khỏi khung (+1 px cho chắc); cắt cả hai cạnh đối nhau thì phóng to thêm
          const f = info.personCutFix!
          const sg = (v: number) => (v ? v + Math.sign(v) : 0)
          return { ...x, person: { ...x.person, x: Math.round((x.person.x || 0) + sg(f.dx)), y: Math.round((x.person.y || 0) + sg(f.dy)),
            scale: f.grow ? Math.min(2, +((x.person.scale || 1) * 1.08).toFixed(3)) : x.person.scale } }
        } }
        : { label: 'Ca sĩ về chỗ cũ', apply: (x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1 } }) } })
  // dời ca sĩ ra hẳn ngoài khung
  if (person && person.cx === null && d.person?.swap)
    out.push({ level: 'warn', text: 'Ca sĩ đã ra ngoài khung ảnh',
      fix: { label: 'Ca sĩ về chỗ cũ', apply: (x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1 } }) } })

  // chữ đè mặt ca sĩ (chữ nằm sau ca sĩ thì xét phần bị che ở dưới)
  let faceHit = false
  for (const f0 of behind ? [] : info.faces) {
    // khung mặt từ máy chủ khá sát (trán → cằm): nới thêm tóc và hai bên má
    const f = { x: f0.x - f0.w * 0.15, y: f0.y - f0.h * 0.25, w: f0.w * 1.3, h: f0.h * 1.35 }
    const hits = texts.map((t) => ({ t, a: inter(t.box, f) })).sort((a, b) => b.a - a.a)
    const hit = hits.reduce((a, h) => a + h.a, 0)
    if (hit > area(f) * 0.08) {
      // mặt ở phía chữ -> đổi bên; chữ bị kéo sang phía ca sĩ -> đưa khối chữ về chỗ chuẩn
      const faceOnTextSide = (f0.x + f0.w / 2 > W / 2) === (d.side === 'right')
      out.push({ level: 'warn', text: `${R(hits[0].t.role)} đè lên mặt ca sĩ`,
        fix: faceOnTextSide || (!d.offset.x && !d.offset.y) ? { label: `Đưa chữ sang ${otherLabel}`, apply: otherSide }
          : { label: 'Khối chữ về chỗ chuẩn', apply: (x) => ({ ...x, offset: { x: 0, y: 0 } }) } })
      faceHit = true
      break
    }
  }
  // chữ đè người (tóc, vai, tay, micro) — theo mặt nạ tách nền, chính xác từng điểm ảnh
  if (pm) {
    const worst = texts.map((t) => ({ t, c: personCover(pm, t.box) })).sort((a, b) => b.c - a.c)[0]
    const pc = (v: number) => `${Math.round(v * 100)} %`
    const toBehind: Fix = { label: 'Đặt chữ sau ca sĩ', apply: (x) => ({ ...x, person: { ...x.person, behind: true } }) }
    if (!behind && worst && worst.c > 0.12 && !faceHit) {
      const sameSide = (pm.cx! > W / 2) === (d.side === 'right')
      out.push({ level: 'warn', text: `${R(worst.t.role)} đè lên người ca sĩ (${pc(worst.c)} chữ bị che)`,
        fix: sameSide ? { label: `Đưa chữ sang ${otherLabel}`, apply: otherSide } : toBehind,
        alt: sameSide ? toBehind : undefined })
    } else if (behind && worst && worst.c > 0.3) {
      out.push({ level: 'warn', text: `Ca sĩ che mất ~${pc(worst.c)} ${R(worst.t.role, true)}`,
        fix: { label: 'Đặt chữ trước ca sĩ', apply: (x) => ({ ...x, person: { ...x.person, behind: false } }) } })
    } else if (behind && (!worst || worst.c < 0.01)) {
      out.push({ level: 'info', text: 'Chữ chưa chạm ca sĩ nên "chữ sau ca sĩ" chưa thấy tác dụng — kéo khối chữ lại gần ca sĩ hoặc tăng cỡ chữ' })
    }
  }
  // ô thời lượng video (YouTube đè "4:32" lên góc dưới phải)
  const inTime = texts.filter((t) => inter(t.box, TIMESTAMP_ZONE) > 0)
  // dời lên vừa đủ để cả khối chữ ra khỏi ô thời lượng
  const timeDy = inTime.length ? Math.max(...inTime.map((t) => t.box.y + t.box.h)) - TIMESTAMP_ZONE.y + 8 : 0
  if (inTime.length)
    out.push({ level: 'warn', text: `${R(inTime[0].role)} chạm ô thời lượng video (góc dưới phải)`,
      fix: { label: 'Dời chữ lên', apply: shift(0, -timeDy) } })
  // sát mép / tràn khung: dời khối chữ vào trong vừa đủ
  const m = 16
  const edge = texts.map((t) => {
    const b = t.box
    const l = m - b.x, r = b.x + b.w - (W - m), tp = m * 0.5 - b.y, bt = b.y + b.h - (H - m * 0.5)
    return { t, l, r, tp, bt }
  }).filter((e) => e.l > 0 || e.r > 0 || e.tp > 0 || e.bt > 0)
  if (edge.length) {
    const e0 = edge[0]
    const where = e0.l > 0 ? 'trái' : e0.r > 0 ? 'phải' : e0.tp > 0 ? 'trên' : 'dưới'
    const dx = Math.max(0, ...edge.map((e) => e.l)) - Math.max(0, ...edge.map((e) => e.r))
    const dy = Math.max(0, ...edge.map((e) => e.tp)) - Math.max(0, ...edge.map((e) => e.bt))
    const ddx = dx + Math.sign(dx) * 4
    let ddy = dy + Math.sign(dy) * 4
    // dời vào xong mà (dòng nào đó) chạm ô thời lượng: dời lên thêm cho ra khỏi ô đó — một lần bấm hết cả hai cảnh báo
    const after = texts.map((t) => ({ ...t.box, x: t.box.x + ddx, y: t.box.y + ddy })).filter((b) => inter(b, TIMESTAMP_ZONE) > 0)
    if (after.length && ddy <= 0) ddy -= Math.max(...after.map((b) => b.y + b.h)) - TIMESTAMP_ZONE.y + 8
    out.push({ level: 'warn', text: `${R(e0.t.role)} sát mép ${where} hoặc tràn ra ngoài khung`,
      fix: { label: 'Dời chữ vào trong', apply: shift(ddx, ddy) } })
  }
  const logo = info.placed.find((p) => p.role === 'logo')
  const onLogo = logo ? texts.find((t) => inter(t.box, logo.box) > area(logo.box) * 0.02) : undefined
  if (logo && onLogo)
    out.push({ level: 'warn', text: `${R(onLogo.role)} chạm vào logo kênh`,
      fix: { label: `Đưa logo sang ${otherLabel}`, apply: (x) => ({ ...x, style: { ...x.style, logo: x.side === 'right' ? 'left' : 'right' } }) } })

  // đọc được ở cỡ nhỏ: cỡ 168×94 ("Video tiếp theo") — chữ hoa cao ~0,7 cỡ chữ
  const bigger: Fix | undefined = d.style.textScale < 1.29
    ? { label: 'Tăng cỡ chữ', apply: (x) => ({ ...x, style: { ...x.style, textScale: Math.min(1.3, Math.round((x.style.textScale + 0.1) * 100) / 100) } }) }
    : undefined
  if (title && info.titleMin > 0) {
    const px = info.titleMin * 0.7 * (168 / W)
    if (px < 5.5) out.push({ level: 'warn', text: d.template === 'album'
      ? `Tiêu đề album nhỏ khi xem ở cỡ 168×94 (chữ cao ~${px.toFixed(1)} px) — bớt chữ hoặc tăng cỡ`
      : `Tên bài nhỏ khi xem ở cỡ 168×94 (chữ cao ~${px.toFixed(1)} px) — bớt chữ hoặc tăng cỡ`, fix: bigger })
  }
  if (info.trackSize !== null && info.trackSize < 13) {
    const n = d.fields.tracks.filter((t) => t.trim()).length
    out.push({ level: 'info', text: `Danh sách bài (${n} bài) cỡ ${Math.round(info.trackSize)} px — khó đọc trên điện thoại, chỉ rõ khi phóng to (bình thường với album dài)`,
      fix: info.trackCols < 2 && n > 6 ? { label: 'Chia 2 cột', apply: (x) => ({ ...x, fields: { ...x.fields, columns: 2 } }) } : undefined })
  }

  // nền sáng sau chữ
  if (bgLuma !== null && bgLuma > 0.55)
    out.push({ level: 'warn', text: `Nền sau ${d.template === 'album' ? 'tiêu đề album' : 'tên bài'} khá sáng — chữ ánh bạc khó đọc`,
      fix: { label: 'Làm tối nền sau chữ', apply: (x) => ({ ...x, style: { ...x.style, shade: Math.min(0.8, x.style.shade + 0.25) } }) } })

  // tên bài lặp trong danh sách
  if (d.template === 'album') {
    const seen = new Map<string, number>()
    d.fields.tracks.forEach((t, i) => {
      const k = plain(t)
      if (!k) return
      if (seen.has(k)) out.push({ level: 'warn', text: `Danh sách bài: "${t.toLocaleUpperCase('vi')}" lặp ở số ${trackNo(d, seen.get(k)!)} và ${trackNo(d, i)}`,
        fix: { label: `Bỏ số ${trackNo(d, i)}`, apply: (x) => ({ ...x, fields: { ...x.fields, tracks: x.fields.tracks.filter((_, j) => j !== i) } }) } })
      else seen.set(k, i)
    })
  }

  // chính tả theo danh mục (người dùng bấm "Giữ cách viết" thì không nhắc lại tên đó)
  if (catalog) {
    const ok = new Set((d.spellOk ?? []).map((x) => x.normalize('NFC')))
    const keep = (name: string): Fix => ({ label: 'Giữ cách viết', apply: (x) => ({ ...x, spellOk: [...(x.spellOk ?? []).filter((y) => y !== name), name].slice(-50) }) })
    const songs = catalog.songs.map((s) => s.title)
    const checkName = (name: string, list: string[], what: string, apply: (x: Design, v: string) => Design) => {
      const n = name.normalize('NFC').trim()
      if (!n || ok.has(n)) return
      const r = canonical(n, list)
      if (!r.exact && r.match) out.push({ level: 'warn', text: `${what} "${n}" khác danh mục ("${r.match}") — có thể sai dấu`,
        fix: { label: `Sửa thành "${r.match}"`, apply: (x) => apply(x, r.match!) }, alt: keep(n) })
    }
    if (d.template !== 'album') {
      if (!ok.has(title)) {
        const r = canonical(title, songs)
        if (!r.exact && r.match) {
          const fixed = r.match
          out.push({ level: 'warn', text: `Tên bài "${title}" khác danh mục ("${fixed}") — có thể sai dấu`,
            fix: { label: `Sửa thành "${fixed}"`, apply: (x) => ({ ...x, fields: { ...x.fields, title: respell(x.fields.title, fixed) } }) },
            alt: keep(title) })
        } else if (!r.match && title && catalog.songs.length)
          out.push({ level: 'info', text: `Tên bài "${title}" chưa có trong danh mục bài hát — kiểm tra lại chính tả`, fix: keep(title) })
      }
      checkName(d.fields.singer, catalog.singers, 'Ca sĩ', (x, v) => ({ ...x, fields: { ...x.fields, singer: v } }))
      if (d.template === 'mv-credit') checkName(d.fields.composer, catalog.composers, 'Nhạc sĩ', (x, v) => ({ ...x, fields: { ...x.fields, composer: v } }))
    } else {
      d.fields.tracks.forEach((t, i) => t.trim() && checkName(t, songs, `Danh sách bài, số ${trackNo(d, i)}:`, (x, v) => ({ ...x, fields: { ...x.fields,
        tracks: x.fields.tracks.map((y, j) => (j === i ? v : y)) } })))
    }
  }
  return out
}

/** Giữ nguyên cách chia dòng và kiểu chữ, chỉ thay chữ theo tên chuẩn (cùng số từ). */
function respell(lines: Design['fields']['title'], fixed: string): Design['fields']['title'] {
  const words = fixed.split(/\s+/)
  let i = 0
  const total = lines.reduce((a, l) => a + l.length, 0)
  if (total !== words.length) return lines
  return lines.map((l) => l.map((w) => ({ ...w, text: words[i++] })))
}

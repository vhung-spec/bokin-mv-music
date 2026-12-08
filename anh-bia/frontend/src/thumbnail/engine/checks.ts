/** Kiểm tra trước khi xuất (kế hoạch mục 2.3). Chỉ cảnh báo, không chặn xuất — trừ khi thiếu tên bài. */
import { H, W, plain, titleText } from './design'
import type { Design } from './design'
import { TIMESTAMP_ZONE } from './render'
import type { Box, LayoutInfo, PersonMap, Placed } from './render'

export interface Issue {
  level: 'error' | 'warn' | 'info'
  text: string
  /** gợi ý sửa một chạm (vd. sửa dấu theo danh mục) */
  fix?: { label: string; apply: (d: Design) => Design }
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
  title: 'tên bài', kicker: 'dòng chữ nhỏ', singer: 'tên ca sĩ', credit: 'dòng sáng tác', 'album-label': 'chữ "Album"',
  subtitle: 'dòng phụ', track: 'danh sách bài', logo: 'logo',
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
  const otherSide = (x: Design): Design => ({ ...x, side: x.side === 'right' ? 'left' : 'right', offset: { x: 0, y: 0 } })

  if (!title) out.push({ level: 'error', text: 'Chưa có tên bài / tiêu đề' })

  // các dòng chữ chồng lên nhau (nét mực thật, kể cả dấu tiếng Việt và nét hoa viết tay)
  const lines = texts.filter((t) => t.role !== 'track')
  let overlap = false
  for (let i = 0; i < lines.length && !overlap; i++) for (let j = i + 1; j < lines.length; j++) {
    const a = lines[i].box, b = lines[j].box
    if (inter(a, b) > Math.min(area(a), area(b)) * 0.04) {
      overlap = true
      break
    }
  }
  if (overlap) out.push({ level: 'warn', text: 'Có hai dòng chữ chồng lên nhau',
    fix: { label: 'Giãn dòng thêm', apply: (x) => ({ ...x, style: { ...x.style, lineGap: Math.min(3, (x.style.lineGap ?? 1) + 0.6) } }) } })
  if (info.personCut?.length)
    out.push({ level: 'warn', text: `Ảnh gốc cắt ngang ca sĩ ở mép ${info.personCut.join(', ')} — đường cắt đang lộ ra: kéo ca sĩ sát mép đó, phóng to, hoặc về chỗ cũ`,
      fix: { label: 'Ca sĩ về chỗ cũ', apply: (x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1 } }) } })
  // dời ca sĩ ra hẳn ngoài khung
  if (person && person.cx === null && d.person?.swap)
    out.push({ level: 'warn', text: 'Ca sĩ đã ra ngoài khung ảnh',
      fix: { label: 'Ca sĩ về chỗ cũ', apply: (x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1 } }) } })

  // chữ đè mặt ca sĩ (chữ nằm sau ca sĩ thì xét phần bị che ở dưới)
  let faceHit = false
  for (const f0 of behind ? [] : info.faces) {
    // khung mặt từ máy chủ khá sát (trán → cằm): nới thêm tóc và hai bên má
    const f = { x: f0.x - f0.w * 0.15, y: f0.y - f0.h * 0.25, w: f0.w * 1.3, h: f0.h * 1.35 }
    const hit = texts.reduce((a, t) => a + inter(t.box, f), 0)
    if (hit > area(f) * 0.08) {
      // mặt ở phía chữ -> đổi bên; chữ bị kéo sang phía ca sĩ -> đưa khối chữ về chỗ chuẩn
      const faceOnTextSide = (f0.x + f0.w / 2 > W / 2) === (d.side === 'right')
      out.push({ level: 'warn', text: 'Chữ đè lên mặt ca sĩ — đổi bên chữ hoặc kéo khối chữ ra xa',
        fix: faceOnTextSide || (!d.offset.x && !d.offset.y) ? { label: `Đưa chữ sang ${d.side === 'right' ? 'trái' : 'phải'}`, apply: otherSide }
          : { label: 'Khối chữ về chỗ chuẩn', apply: (x) => ({ ...x, offset: { x: 0, y: 0 } }) } })
      faceHit = true
      break
    }
  }
  // chữ đè người (tóc, vai, tay, micro) — theo mặt nạ tách nền, chính xác từng điểm ảnh
  if (pm) {
    const worst = texts.map((t) => ({ t, c: personCover(pm, t.box) })).sort((a, b) => b.c - a.c)[0]
    const pc = (v: number) => `${Math.round(v * 100)} %`
    if (!behind && worst && worst.c > 0.12 && !faceHit) {
      const sameSide = (pm.cx! > W / 2) === (d.side === 'right')
      out.push({ level: 'warn', text: `Chữ đè lên người ca sĩ (${pc(worst.c)} ${ROLE_LABEL[worst.t.role]}) — đổi bên chữ, kéo khối chữ ra xa, hoặc đặt chữ sau ca sĩ`,
        fix: sameSide ? { label: `Đưa chữ sang ${d.side === 'right' ? 'trái' : 'phải'}`, apply: otherSide }
          : { label: 'Đặt chữ sau ca sĩ', apply: (x) => ({ ...x, person: { ...x.person, behind: true } }) } })
    } else if (behind && worst && worst.c > 0.3) {
      out.push({ level: 'warn', text: `Ca sĩ che mất ~${pc(worst.c)} ${ROLE_LABEL[worst.t.role]} — kéo khối chữ ra xa hoặc đặt chữ trước ca sĩ`,
        fix: { label: 'Đặt chữ trước ca sĩ', apply: (x) => ({ ...x, person: { ...x.person, behind: false } }) } })
    } else if (behind && (!worst || worst.c < 0.01)) {
      out.push({ level: 'info', text: 'Chữ chưa chạm ca sĩ nên "chữ sau ca sĩ" chưa thấy tác dụng — kéo khối chữ lại gần ca sĩ hoặc tăng cỡ chữ' })
    }
  }
  // vùng giờ video + sát mép
  if (texts.some((t) => inter(t.box, TIMESTAMP_ZONE) > 0))
    out.push({ level: 'warn', text: 'Chữ nằm trong góc dưới phải — YouTube đè thời lượng video lên chỗ này' })
  const m = 16
  if (texts.some((t) => t.box.x < m || t.box.y < m * 0.5 || t.box.x + t.box.w > W - m || t.box.y + t.box.h > H - m * 0.5))
    out.push({ level: 'warn', text: 'Chữ sát mép hoặc tràn ra ngoài khung',
      fix: { label: 'Về vị trí chuẩn', apply: (x) => ({ ...x, offset: { x: 0, y: 0 } }) } })
  const logo = info.placed.find((p) => p.role === 'logo')
  if (logo && texts.some((t) => inter(t.box, logo.box) > area(logo.box) * 0.02))
    out.push({ level: 'warn', text: 'Chữ chạm vào logo kênh',
      fix: { label: `Đưa logo sang ${d.side === 'right' ? 'trái' : 'phải'}`, apply: (x) => ({ ...x, style: { ...x.style, logo: x.side === 'right' ? 'left' : 'right' } }) } })

  // đọc được ở cỡ nhỏ: cỡ 168×94 ("Video tiếp theo") — chữ hoa cao ~0,7 cỡ chữ
  if (title && info.titleMin > 0) {
    const px = info.titleMin * 0.7 * (168 / W)
    if (px < 5.5) out.push({ level: 'warn', text: `Tên bài nhỏ khi xem ở cỡ 168×94 (chữ cao ~${px.toFixed(1)} px) — bớt chữ hoặc tăng cỡ` })
  }
  if (info.trackSize !== null && info.trackSize < 13)
    out.push({ level: 'info', text: `Danh sách bài cỡ ${Math.round(info.trackSize)} px — trên điện thoại chỉ đọc được khi phóng to (bình thường với ảnh album dài)` })

  // nền sáng sau chữ
  if (bgLuma !== null && bgLuma > 0.55)
    out.push({ level: 'warn', text: 'Nền sau chữ khá sáng, chữ ánh bạc khó đọc',
      fix: { label: 'Làm tối nền sau chữ', apply: (x) => ({ ...x, style: { ...x.style, shade: Math.min(0.8, x.style.shade + 0.25) } }) } })

  // tên bài lặp trong danh sách
  if (d.template === 'album') {
    const seen = new Map<string, number>()
    d.fields.tracks.forEach((t, i) => {
      const k = plain(t)
      if (!k) return
      if (seen.has(k)) out.push({ level: 'warn', text: `Tên bài lặp: "${t.toLocaleUpperCase('vi')}" ở số ${trackNo(d, seen.get(k)!)} và ${trackNo(d, i)}`,
        fix: { label: `Bỏ số ${trackNo(d, i)}`, apply: (x) => ({ ...x, fields: { ...x.fields, tracks: x.fields.tracks.filter((_, j) => j !== i) } }) } })
      else seen.set(k, i)
    })
  }

  // chính tả theo danh mục
  if (catalog) {
    const songs = catalog.songs.map((s) => s.title)
    const checkName = (name: string, list: string[], what: string, apply: (x: Design, v: string) => Design) => {
      if (!name.trim()) return
      const r = canonical(name, list)
      if (!r.exact && r.match) out.push({ level: 'warn', text: `${what} "${name}" có thể sai dấu — danh mục ghi "${r.match}"`,
        fix: { label: `Sửa thành "${r.match}"`, apply: (x) => apply(x, r.match!) } })
    }
    if (d.template !== 'album') {
      const r = canonical(title, songs)
      if (!r.exact && r.match) {
        const fixed = r.match
        out.push({ level: 'warn', text: `Tên bài "${title}" có thể sai dấu — danh mục ghi "${fixed}"`,
          fix: { label: `Sửa thành "${fixed}"`, apply: (x) => ({ ...x, fields: { ...x.fields, title: respell(x.fields.title, fixed) } }) } })
      } else if (!r.match && title && catalog.songs.length)
        out.push({ level: 'info', text: `"${title}" chưa có trong danh mục bài hát — kiểm tra lại chính tả` })
      checkName(d.fields.singer, catalog.singers, 'Ca sĩ', (x, v) => ({ ...x, fields: { ...x.fields, singer: v } }))
      if (d.template === 'mv-credit') checkName(d.fields.composer, catalog.composers, 'Nhạc sĩ', (x, v) => ({ ...x, fields: { ...x.fields, composer: v } }))
    } else {
      d.fields.tracks.forEach((t, i) => t.trim() && checkName(t, songs, `Bài số ${trackNo(d, i)}`, (x, v) => ({ ...x, fields: { ...x.fields,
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

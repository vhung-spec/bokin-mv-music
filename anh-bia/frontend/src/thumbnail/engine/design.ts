/** Thiết kế ảnh bìa = JSON lưu ở máy chủ (cột design). Mở lại để sửa chữ, không phải làm lại. */
import type { ThemeId } from './brand'

export type Ornament = 'none' | 'star' | 'flower' | 'snow'
export type Side = 'left' | 'right' // bên đặt CHỮ (ca sĩ ở bên kia)
export type TemplateId = 'mv' | 'mv-credit' | 'album'
export type WordStyle = 'serif' | 'script'
export interface TitleWord {
  text: string
  style: WordStyle
}
export type TitleLines = TitleWord[][]
export type LogoPos = 'auto' | 'left' | 'right' | 'none'

export interface Design {
  v: 1
  template: TemplateId
  side: Side
  /** "Tự động": bên chữ theo mặt ca sĩ (đổi ảnh gốc thì tự tính lại). Thiết kế cũ không có = chọn tay. */
  sideMode?: 'auto' | 'manual'
  theme: ThemeId
  /** tên (không dấu) người dùng bấm "Giữ cách viết" ở cảnh báo chính tả — không cảnh báo lại */
  spellOk?: string[]
  fields: {
    kicker: string
    title: TitleLines
    singer: string
    creditLabel: string
    composer: string
    albumLabel: string
    subtitle: string
    /** khẩu hiệu nhỏ có gạch hai bên ngay dưới tên bài (MV): "BOLERO XƯA · PHỐI MỚI"; trống = không có */
    tagline?: string
    tracks: string[]
    columns: 'auto' | 1 | 2
  }
  style: {
    serif: string
    script: string
    caps: string
    textScale: number
    /** giãn cách giữa các dòng (0 = sát nhau nhưng không chồng, 1 = chuẩn) */
    lineGap: number
    glow: number
    shade: number
    sparkle: boolean
    swash: boolean
    rules: boolean
    logo: LogoPos
    /** họa tiết nhỏ có gạch hai bên, giữa nét lượn và tên ca sĩ (kiểu "—— ✦ ——"); thiết kế cũ: không có */
    ornament?: Ornament
    /** mẫu MV: dòng nhỏ ("MV OFFICIAL") đặt DƯỚI tên ca sĩ thay vì trên tên bài */
    kickerBelow?: boolean
    /** dòng nhấn màu: một dòng tên bài (số thứ tự, từ 0) tô bằng tông khác, vd. dòng viết tay đỏ son dưới chữ in hoa vàng */
    accentLine?: number
    accentTheme?: ThemeId
    /** viền tối quanh chữ 0–1 (kiểu áp phích, chữ nổi trên nền sáng / rối) */
    outline?: number
    /** bóng đổ tối lệch xuống dưới 0–1 (chữ nổi khối) */
    dropShadow?: number
  }
  /** dời cả khối chữ (đơn vị: điểm ảnh của khung 1280×720) */
  offset: { x: number; y: number }
  /** dời riêng từng phần của khối chữ, cộng thêm vào offset: kicker, title-0…, tagline, swash, singer, credit, label, subtitle, tracks */
  moves?: Record<string, { x: number; y: number }>
  /** cắt ảnh nền kiểu "phủ kín": phóng 1–3, dời -1…1 */
  bg: { zoom: number; x: number; y: number }
  /** hiệu ứng theo mặt nạ ca sĩ (tách nền ở máy chủ) — chưa có mặt nạ thì bỏ qua */
  person: PersonFx
}

export interface PersonFx {
  /** ca sĩ không bị lớp "làm tối nền sau chữ" phủ lên */
  keep: boolean
  /** làm tối riêng nền (0–0,7), ca sĩ giữ nguyên */
  dim: number
  /** viền sáng màu chữ quanh ca sĩ (0–1) */
  rim: number
  /** chữ nằm SAU ca sĩ: tóc / vai che nhẹ chữ */
  behind: boolean
  /** ghép ca sĩ lên "nền mới" (ảnh tải lên riêng, hoặc nền có sẵn — xem scene) */
  swap: boolean
  /** nền mới: 'upload' = ảnh tải lên; còn lại là mã nền có sẵn (engine/scenes.ts) */
  scene: string
  /** dời ca sĩ (điểm ảnh khung 1280×720) — chỉ khi ghép lên nền mới (trên ảnh gốc, chỗ cũ vẫn còn ca sĩ) */
  x: number
  y: number
  /** phóng ca sĩ 0,5–2 quanh chân (giữa mép dưới khung người) */
  scale: number
  /** lật ngang ca sĩ */
  flip: boolean
}

export const DEFAULT_PERSON: PersonFx = { keep: true, dim: 0, rim: 0, behind: false, swap: false, scene: 'upload', x: 0, y: 0, scale: 1, flip: false }

export const W = 1280
export const H = 720

export const TEMPLATE_LABELS: Record<TemplateId, string> = {
  mv: 'MV một bài',
  'mv-credit': 'MV + Sáng tác',
  album: 'Album / Liên khúc',
}

export const DEFAULT_STYLE: Design['style'] = {
  serif: 'playfair', script: 'great-vibes', caps: 'cormorant-sc', textScale: 1, lineGap: 1, glow: 1, shade: 0.25,
  sparkle: true, swash: true, rules: true, logo: 'auto', ornament: 'none', kickerBelow: false,
}

export function defaultDesign(p: { title?: string; singer?: string; composer?: string; side?: Side; theme?: ThemeId; template?: TemplateId }): Design {
  const template = p.template ?? 'mv'
  return {
    v: 1,
    template,
    side: p.side ?? 'right',
    theme: p.theme ?? 'tim',
    fields: {
      kicker: 'MV OFFICIAL',
      title: template === 'album' ? albumTitle() : splitTitle(p.title || 'Tên Bài Hát'),
      singer: p.singer || '',
      creditLabel: 'Sáng tác:',
      composer: p.composer || '',
      albumLabel: 'Album',
      subtitle: 'PHỐI MỚI AI TUYỆT ĐỈNH',
      tracks: [],
      columns: 'auto',
    },
    style: { ...DEFAULT_STYLE },
    offset: { x: 0, y: 0 },
    bg: { zoom: 1, x: 0, y: 0 },
    person: { ...DEFAULT_PERSON },
  }
}

export const albumTitle = (): TitleLines => [[{ text: 'Tình', style: 'serif' }, { text: 'Ca', style: 'serif' }, { text: 'Xưa', style: 'script' }]]

/** Tách tên bài thành 1–4 dòng, xen kẽ viết tay / in hoa như kênh:
 *  "Giọt nước mắt ngà" → Giọt · NƯỚC · Mắt · NGÀ;  "Chờ đông" → Chờ · ĐÔNG;  "Khúc thụy du" → Khúc · THỤY · Du. */
export function splitTitle(raw: string): TitleLines {
  const words = raw.trim().split(/\s+/).filter(Boolean)
  if (!words.length) return []
  const cap = (w: string) => w.charAt(0).toLocaleUpperCase('vi') + w.slice(1)
  if (words.length === 1) return [[{ text: cap(words[0]), style: 'serif' }]]
  let groups: string[][]
  if (words.length <= 4) groups = words.map((w) => [w])
  else {
    const per = words.length <= 8 ? 2 : 3
    groups = []
    for (let i = 0; i < words.length; i += per) groups.push(words.slice(i, i + per))
    const last = groups[groups.length - 1]
    if (last.length === 1 && groups.length > 1) groups[groups.length - 2].push(...groups.pop()!)
  }
  return groups.map((g, i) => g.map((w) => ({ text: cap(w), style: (i % 2 === 0 ? 'script' : 'serif') as WordStyle })))
}

export const titleText = (t: TitleLines) => t.map((l) => l.map((w) => w.text).join(' ')).join(' ')

const TIMESTAMP = /(?:^|[\s[(])\d{1,2}:\d{2}(?::\d{2})?(?=$|[\s\])\-–—|.:])/

/** Đọc danh sách bài từ chữ dán vào: bỏ mốc giờ (00:00, 1:02:03, [00:00]), số thứ tự (1., 01), 1 -), gạch đầu dòng.
 *  Dán cả mô tả YouTube (có từ 2 dòng mang mốc giờ) thì chỉ giữ các dòng có mốc — bỏ dòng tiêu đề, hashtag, lời giới thiệu. */
export function parseTracks(raw: string): string[] {
  let lines = raw.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
  if (lines.filter((l) => TIMESTAMP.test(l)).length >= 2) lines = lines.filter((l) => TIMESTAMP.test(l))
  return lines
    .map((l) => l
      .replace(/^\s*[[(]?\s*\d{1,2}:\d{2}(?::\d{2})?\s*[\])]?\s*[-–—:|.]?\s*/, '')
      .replace(/^\s*(?:\d{1,3}\s*[.)\-–:]\s*|[•·*\-–—]\s+)/, '')
      .replace(/\s*[-–—|]?\s*[[(]?\d{1,2}:\d{2}(?::\d{2})?[\])]?\s*$/, '')
      .replace(/\s+/g, ' ')
      .trim())
    .filter((l) => l && !/^\d{1,2}:\d{2}/.test(l))
}

/** So khớp không dấu, không phân biệt hoa thường: "Mua chieu" ~ "Mưa Chiều". */
export function plain(s: string): string {
  return s.replace(/đ/g, 'd').replace(/Đ/g, 'D').normalize('NFD').replace(/[̀-ͯ]/g, '')
    .toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()
}

/** "Mẫu của kênh" chép vào ảnh bìa lúc tạo (máy chủ đã lọc: chỉ phong cách, không có chữ / ảnh riêng). */
export interface Preset {
  template?: TemplateId
  side?: 'auto' | Side
  theme?: 'auto' | ThemeId
  style?: Partial<Design['style']>
  fields?: Partial<Pick<Design['fields'], 'kicker' | 'creditLabel' | 'albumLabel' | 'subtitle' | 'tagline' | 'columns'>>
  person?: Partial<Pick<PersonFx, 'keep' | 'dim' | 'rim' | 'behind'>>
  template_id?: string
  template_name?: string
}

/** Thiết kế đầu tiên của ảnh bìa tạo từ mẫu: mặc định (theo tên bài / ca sĩ nhập lúc tạo) + phong cách của mẫu.
 *  Bên chữ / tông "auto" = theo gợi ý từ ảnh (mặt ca sĩ, màu nền). */
export function applyPreset(base: Design, p: Preset | null | undefined, suggested: { side: Side; theme: ThemeId }): Design {
  if (!p) return base
  const template = p.template ?? base.template
  const title = template === base.template ? base.fields.title : template === 'album' ? albumTitle() : base.fields.title
  return {
    ...base,
    template,
    side: p.side && p.side !== 'auto' ? p.side : suggested.side,
    sideMode: p.side && p.side !== 'auto' ? 'manual' : 'auto',
    theme: p.theme && p.theme !== 'auto' ? p.theme : suggested.theme,
    fields: { ...base.fields, ...(p.fields ?? {}), title },
    style: { ...base.style, ...(p.style ?? {}) },
    person: { ...base.person, ...(p.person ?? {}) },
  }
}

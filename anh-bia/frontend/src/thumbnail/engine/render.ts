/** Bộ vẽ ảnh bìa trên Fabric.js 7: thiết kế JSON → canvas 1280×720 (xuất ×1.5 = 1920×1080).
 *  Không phụ thuộc React để dùng lại cho làm hàng loạt (Chromium nền) sau này.
 *  Lưu ý Fabric 7: điểm neo mặc định là TÂM — mọi đối tượng ở đây đặt originX/originY rõ ràng. */
import { Circle, Ellipse, FabricImage, FabricText, Gradient, Line, Path, Rect, Shadow, StaticCanvas, cache } from 'fabric'
import type { FabricObject } from 'fabric'
import { CAPS_FONTS, SCRIPT_FONTS, SERIF_FONTS, THEMES, fontById } from './brand'
import type { FontDef, Theme, ThemeId } from './brand'
import { H, W } from './design'
import type { Design, Ornament, Side, TitleWord } from './design'

export interface Face {
  x: number
  y: number
  w: number
  h: number
}
export interface Box {
  x: number
  y: number
  w: number
  h: number
}
export interface Assets {
  bg: HTMLImageElement | null
  logo: HTMLImageElement | null
  /** khung mặt, chuẩn hóa 0–1 theo ảnh nền gốc */
  faces: Face[]
  /** ca sĩ đã tách nền (cùng khung hình với ảnh nền, có thể nhỏ hơn) — xem makePerson */
  person?: HTMLCanvasElement | null
  /** "nền mới" để ghép ca sĩ lên (ảnh tải lên hoặc nền có sẵn đã vẽ) */
  backdrop?: Src | null
  /** khung người trong mặt nạ (0–1) — điểm tựa khi dời / phóng / lật ca sĩ */
  personBox?: Face | null
}
export type Src = HTMLImageElement | HTMLCanvasElement
/** Mặt nạ người trên khung 1280×720 (thu nhỏ 1/4) — để kiểm tra chữ đè người. */
export interface PersonMap {
  w: number
  h: number
  /** alpha 0–255, hàng trên trước */
  a: Uint8ClampedArray
  /** tâm (trục x, khung 1280) của vùng người; null nếu ảnh không có người */
  cx: number | null
}
export interface Placed {
  role: 'title' | 'kicker' | 'tagline' | 'singer' | 'credit' | 'album-label' | 'subtitle' | 'track' | 'logo'
  box: Box
  /** cỡ chữ (điểm ảnh khung 1280×720) */
  size: number
}
/** Một phần của khối chữ kéo riêng được (dòng nhỏ, từng dòng tên bài, gạch hoa, ca sĩ…): khung để bấm chọn trên ảnh. */
export interface Part {
  key: string
  box: Box
}
export interface LayoutInfo {
  placed: Placed[]
  /** các phần kéo riêng được, theo thứ tự vẽ */
  parts: Part[]
  /** hợp các khối chữ (không gồm logo) */
  block: Box | null
  /** mặt ca sĩ trên khung 1280×720 */
  faces: Box[]
  /** cỡ chữ nhỏ nhất của tên bài */
  titleMin: number
  trackSize: number | null
  trackCols: number
  /** ca sĩ dời / thu nhỏ làm lộ đường cắt ở mép ảnh gốc (tóc / vai bị cắt thẳng) */
  personCut: ('trên' | 'dưới' | 'trái' | 'phải')[]
  /** dời ca sĩ bao nhiêu (điểm ảnh) cho đường cắt ra khỏi khung; grow: cắt cả hai cạnh đối nhau -> phải phóng to thêm */
  personCutFix?: { dx: number; dy: number; grow: boolean }
}

/** Khung đặt chữ khi chữ nằm bên PHẢI; bên trái thì lật gương. */
const ZONES = {
  mv: { x: 742, y: 44, w: 496, h: 598 }, // đáy 642: tránh vùng giờ video (y ≥ 650)
  album: { x: 688, y: 26, w: 560, h: 628 },
}
const mirror = (b: Box, side: Side): Box => (side === 'right' ? b : { ...b, x: W - b.x - b.w })
export const TIMESTAMP_ZONE: Box = { x: 1100, y: 650, w: 180, h: 70 }

const nfc = (s: string) => s.normalize('NFC')
const upper = (s: string) => nfc(s).toLocaleUpperCase('vi')
/** Có dấu nằm trên chữ hoa không (huyền, sắc, mũ, ngã, trăng, hỏi) — cần chừa chỗ phía trên dòng. */
const hasCapMarks = (s: string) => /[\u0300-\u0303\u0306\u0309]/.test(upper(s).normalize('NFD'))

/** Màu ánh kim theo chiều cao chữ. Dùng đơn vị pixel, KHÔNG dùng 'percentage': với 'percentage' Fabric tô chữ qua một
 *  ảnh mẫu đúng bằng khung chữ, nên nét hoa của chữ viết tay thò ra ngoài khung (chữ M, t, i của Imperial Script…) bị cắt
 *  mất. Gradient pixel là gradient thật của canvas, kéo dài vô hạn ra hai bên. */
function chrome(theme: Theme, h = 1) {
  return new Gradient({
    type: 'linear', gradientUnits: 'pixels', coords: { x1: 0, y1: 0, x2: 0, y2: h },
    colorStops: theme.stops.map((c, i) => ({ offset: i / (theme.stops.length - 1), color: c })),
  })
}

/** Bề rộng chữ theo Fabric — nhớ kết quả: kéo khối chữ vẽ lại mỗi khung hình với cùng chữ / font / cỡ (album 16 bài
 *  dò cỡ chữ tới vài trăm lần đo; tạo FabricText để đo tốn ~0,1 ms mỗi lần). Font nạp xong thì cỡ đo có thể đổi ->
 *  xóa bộ nhớ (resetMeasure, gọi khi document.fonts báo nạp xong). */
const measured = new Map<string, number>()
export function resetMeasure(): void {
  measured.clear()
}
if (typeof document !== 'undefined' && document.fonts?.addEventListener) document.fonts.addEventListener('loadingdone', resetMeasure)
function measure(text: string, opts: Record<string, unknown>): number {
  const st = opts.styles as Record<string, unknown> | undefined
  const k = `${text}\u0000${opts.fontFamily}\u0000${opts.fontWeight}\u0000${opts.fontSize}\u0000${opts.charSpacing ?? 0}\u0000${st && Object.keys(st).length ? JSON.stringify(st) : ''}`
  let w = measured.get(k)
  if (w === undefined) {
    w = new FabricText(text, { ...opts }).width
    if (measured.size > 20000) measured.clear()
    measured.set(k, w)
  }
  return w
}

interface Ctx {
  d: Design
  theme: Theme
  serif: FontDef
  script: FontDef
  caps: FontDef
  objs: FabricObject[]
  placed: Placed[]
  parts: Part[]
}

/** Vẽ một phần của khối chữ rồi dời riêng nó theo d.moves[key] (nhân viên kéo từng dòng trên ảnh). */
function part<T>(c: Ctx, key: string, draw: () => T): T {
  const o = c.objs.length, p = c.placed.length
  const out = draw()
  const m = c.d.moves?.[key]
  const mx = m?.x || 0, my = m?.y || 0
  if (mx || my) {
    for (let i = o; i < c.objs.length; i++) {
      const ob = c.objs[i]
      ob.set({ left: (ob.left ?? 0) + mx, top: (ob.top ?? 0) + my })
      ob.setCoords()
    }
    for (let i = p; i < c.placed.length; i++) {
      const b = c.placed[i].box
      c.placed[i].box = { ...b, x: b.x + mx, y: b.y + my }
    }
  }
  const boxes = c.placed.slice(p).map((x) => x.box)
  if (!boxes.length) {
    // gạch hoa / họa tiết không có chữ: lấy khung của chính các nét vẽ
    for (let i = o; i < c.objs.length; i++) {
      const r = c.objs[i].getBoundingRect()
      boxes.push({ x: r.left, y: r.top, w: r.width, h: r.height })
    }
  }
  const u = union(boxes)
  if (u) c.parts.push({ key, box: u })
  return out
}

/** Màu kèm độ trong (nhân thêm k). Fabric vẽ đối tượng có opacity < 1 + bóng (không cache) thành một khung chữ nhật mờ
 *  quanh chữ, nên độ trong đặt vào màu thay vì opacity. */
export function withAlpha(color: string, k: number): string {
  const m = color.match(/^rgba?\(([^)]+)\)$/)
  if (m) {
    const [r, g, b, a = '1'] = m[1].split(',').map((x) => x.trim())
    return `rgba(${r},${g},${b},${+(Number(a) * k).toFixed(3)})`
  }
  const h = color.match(/^#([0-9a-f]{6})$/i)
  if (h) {
    const n = parseInt(h[1], 16)
    return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${+k.toFixed(3)})`
  }
  return color
}

/** Chữ ánh kim + 2 lớp phát sáng (mỗi đối tượng Fabric chỉ có 1 bóng nên chồng 2 bản). Thêm (nếu bật): bóng đổ tối lệch
 *  xuống dưới (một bản chữ tối phía sau) và viền tối quanh nét (vẽ viền trước rồi tô chữ đè lên, viền không ăn vào nét mảnh). */
function glowText(c: Ctx, text: string, opts: Record<string, unknown>, role: Placed['role'], size: number, vert?: [number, number]) {
  const g = c.d.style.glow
  const ol = Math.min(1, Math.max(0, c.d.style.outline ?? 0))
  const ds = Math.min(1, Math.max(0, c.d.style.dropShadow ?? 0))
  const fs = Number(opts.fontSize) || size || 40
  const base = { originX: 'center', originY: 'center', fill: chrome(c.theme), objectCaching: false, ...opts }
  if (ds > 0) {
    const off = fs * (0.025 + 0.035 * ds)
    c.objs.push(new FabricText(text, { ...base, fill: `rgba(8,4,2,${(0.55 + 0.35 * ds).toFixed(3)})`,
      left: Number(opts.left) + off * 0.45, top: Number(opts.top) + off,
      shadow: new Shadow({ color: 'rgba(0,0,0,0.85)', blur: fs * 0.06 * (0.5 + ds), offsetX: 0, offsetY: 0 }) } as any))
  }
  if (g > 0) {
    c.objs.push(new FabricText(text, { ...base, fill: withAlpha(c.theme.glow, Math.min(0.75, 0.5 * g)),
      shadow: new Shadow({ color: c.theme.glow, blur: 36 * g, offsetX: 0, offsetY: 0 }) } as any))
  }
  const main = new FabricText(text, { ...base,
    ...(ol > 0 ? { stroke: 'rgba(14,8,6,0.92)', strokeWidth: Math.max(1.2, fs * 0.075 * ol), paintFirst: 'stroke', strokeLineJoin: 'round' } : {}),
    shadow: g > 0 ? new Shadow({ color: c.theme.glow, blur: 12 * g, offsetX: 0, offsetY: 0 }) : undefined } as any)
  if (!('fill' in opts)) main.set('fill', chrome(c.theme, main.height))
  c.objs.push(main)
  const r = main.getBoundingRect()
  // vert: đỉnh / đáy nét mực thật (khung dòng của Fabric cao hơn nét chữ) — để kiểm tra đè mặt / vùng giờ cho đúng
  c.placed.push({ role, box: { x: r.left, y: vert ? vert[0] : r.top, w: r.width, h: vert ? vert[1] - vert[0] : r.height }, size })
  return main
}

/** Một dòng tên bài: chữ in hoa (serif) và chữ viết tay (script) có thể trộn trong cùng dòng (style từng ký tự). */
function titleLine(c: Ctx, words: TitleWord[], serifSize: number, scriptSize: number) {
  const hasSerif = words.some((w) => w.style === 'serif')
  const hasScript = words.some((w) => w.style === 'script')
  const baseFont = hasSerif ? c.serif : c.script
  const baseSize = hasSerif ? serifSize : scriptSize
  let text = ''
  const lineStyles: Record<number, Record<string, unknown>> = {}
  let n = 0
  const wt = (w: TitleWord) => (w.style === 'serif' ? upper(w.text) : nfc(w.text))
  const wf = (w: TitleWord): [FontDef, number] => (w.style === 'serif' ? [c.serif, serifSize] : [c.script, scriptSize])
  words.forEach((w, i) => {
    const t = wt(w)
    if (i) {
      // đổi kiểu chữ giữa dòng: nét hoa viết tay vươn ra ngoài bề rộng chữ -> chừa thêm khoảng trắng cho khỏi chạm nhau
      let sp = ' '
      if (w.style !== words[i - 1].style) {
        const space = inkH(' ', baseFont, baseSize).w || baseSize * 0.25
        const a = inkH(wt(words[i - 1]), ...wf(words[i - 1])), b = inkH(t, ...wf(w))
        const need = space + a.r + b.l
        sp = ' '.repeat(Math.max(1, Math.min(6, Math.ceil(need / space - 0.2))))
      }
      text += sp
      n += sp.length
    }
    for (const ch of Array.from(t)) {
      if (hasSerif && w.style === 'script') lineStyles[n] = { fontFamily: c.script.family, fontWeight: c.script.weight, fontSize: scriptSize }
      text += ch
      n++
    }
  })
  const opts = { fontFamily: baseFont.family, fontWeight: baseFont.weight, fontSize: baseSize, styles: hasSerif && hasScript ? { 0: lineStyles } : {} }
  const vis = Math.max(hasSerif ? serifSize * c.serif.vis : 0, hasScript ? scriptSize * c.script.vis : 0)
  return { text, opts, vis, onlyScript: !hasSerif }
}

function fitLine(c: Ctx, words: TitleWord[], serif: number, script: number, maxW: number) {
  let l = titleLine(c, words, serif, script)
  const w = measure(l.text, l.opts)
  if (w > maxW) {
    const k = maxW / w
    l = titleLine(c, words, serif * k, script * k)
    return { ...l, serif: serif * k, script: script * k }
  }
  return { ...l, serif, script }
}

/** Dòng nhỏ in hoa giãn chữ, có gạch hai bên: "—— MV OFFICIAL ——" */
function capsSpec(c: Ctx, text: string, size: number, maxW: number, rules: boolean) {
  const t = upper(text)
  const tracking = 380
  const gap = 22, len = 78
  const extra = rules ? 2 * (gap + len) * (size / 40) : 0
  const opts = { fontFamily: c.caps.family, fontWeight: c.caps.weight, charSpacing: tracking }
  const w = measure(t, { ...opts, fontSize: size }) + extra
  const s = w > maxW ? size * (maxW / w) : size
  return { t, opts, size: s, vis: s * c.caps.vis, rules, gap: gap * (s / 40), len: len * (s / 40) }
}

function drawCaps(c: Ctx, spec: ReturnType<typeof capsSpec>, cx: number, cy: number, role: Placed['role'], vert?: [number, number]) {
  const t = glowText(c, spec.t, { ...spec.opts, fontSize: spec.size, left: cx, top: cy }, role, spec.size, vert)
  if (spec.rules) {
    const half = t.width / 2
    const pl = c.placed[c.placed.length - 1]
    pl.box = { ...pl.box, x: cx - half - spec.gap - spec.len, w: 2 * (half + spec.gap + spec.len) }
    for (const dir of [-1, 1]) {
      const x0 = cx + dir * (half + spec.gap), x1 = x0 + dir * spec.len
      c.objs.push(new Line([x0, cy, x1, cy], { stroke: withAlpha(c.theme.line, 0.9), strokeWidth: Math.max(1.2, spec.size / 22),
        originX: 'center', originY: 'center', shadow: new Shadow({ color: c.theme.glow, blur: 8 * c.d.style.glow }) }))
    }
  }
}

function sparkle(c: Ctx, x: number, y: number, r: number) {
  const radial = (inner: string) => new Gradient({ type: 'radial', gradientUnits: 'percentage',
    coords: { x1: 0.5, y1: 0.5, r1: 0, x2: 0.5, y2: 0.5, r2: 0.5 },
    colorStops: [{ offset: 0, color: 'rgba(255,255,255,1)' }, { offset: 0.3, color: inner }, { offset: 1, color: 'rgba(255,255,255,0)' }] })
  const common = { left: x, top: y, originX: 'center', originY: 'center', globalCompositeOperation: 'lighter' } as const
  c.objs.push(new Circle({ ...common, radius: r, fill: radial(c.theme.glow) }))
  c.objs.push(new Ellipse({ ...common, rx: r * 4.2, ry: r * 0.16, fill: radial('rgba(255,255,255,0.7)') }))
  c.objs.push(new Ellipse({ ...common, rx: r * 0.16, ry: r * 1.7, fill: radial('rgba(255,255,255,0.7)') }))
}

function swash(c: Ctx, x0: number, x1: number, y: number) {
  const mid = (x0 + x1) / 2
  c.objs.push(new Path(`M ${x0} ${y + 6} Q ${mid} ${y - 10} ${x1} ${y - 2}`, { fill: '', stroke: withAlpha(c.theme.line, 0.95), strokeWidth: 2,
    strokeLineCap: 'round', objectCaching: false, shadow: new Shadow({ color: c.theme.glow, blur: 10 * c.d.style.glow }) }))
  if (c.d.style.sparkle) sparkle(c, mid + (x1 - x0) * 0.08, y - 3, 13)
}

/** Họa tiết nhỏ ánh kim có gạch hai bên ("—— ✦ ——", kiểu kênh Quỳnh Ngân): tâm (cx, cy), bán kính r. */
function ornament(c: Ctx, kind: Exclude<Ornament, 'none'>, cx: number, cy: number, r: number) {
  const g = c.d.style.glow
  const glow = () => (g > 0 ? new Shadow({ color: c.theme.glow, blur: 10 * g, offsetX: 0, offsetY: 0 }) : undefined)
  const P = (x: number, y: number) => `${(cx + x).toFixed(2)} ${(cy + y).toFixed(2)}`
  let d = ''
  if (kind === 'star') {
    // sao 4 cánh thon (✦)
    const q = r * 0.16
    d = `M ${P(0, -r)} Q ${P(q, -q)} ${P(r * 0.8, 0)} Q ${P(q, q)} ${P(0, r)} Q ${P(-q, q)} ${P(-r * 0.8, 0)} Q ${P(-q, -q)} ${P(0, -r)} Z`
  } else if (kind === 'flower') {
    // hoa 5 cánh (❀): mỗi cánh một đường cong kín từ tâm
    for (let i = 0; i < 5; i++) {
      const a = -Math.PI / 2 + (i * 2 * Math.PI) / 5, w = 0.62
      const tip = [Math.cos(a) * r, Math.sin(a) * r]
      const l = [Math.cos(a - w) * r * 0.78, Math.sin(a - w) * r * 0.78], rr = [Math.cos(a + w) * r * 0.78, Math.sin(a + w) * r * 0.78]
      d += `M ${P(0, 0)} C ${P(l[0], l[1])} ${P(tip[0] + l[0] * 0.25, tip[1] + l[1] * 0.25)} ${P(tip[0], tip[1])} ` +
        `C ${P(tip[0] + rr[0] * 0.25, tip[1] + rr[1] * 0.25)} ${P(rr[0], rr[1])} ${P(0, 0)} Z `
    }
  }
  if (d) {
    const o = new Path(d, { fill: c.theme.listFill, stroke: withAlpha(c.theme.line, 0.9), strokeWidth: 0.8, objectCaching: false, shadow: glow() })
    if (kind === 'flower') c.objs.push(o, new Circle({ left: cx, top: cy, radius: r * 0.16, originX: 'center', originY: 'center', fill: c.theme.glow }))
    else c.objs.push(o)
  } else {
    // bông tuyết (❄): 6 nhánh, mỗi nhánh có 2 nhánh con
    let sd = ''
    for (let i = 0; i < 6; i++) {
      const a = (i * Math.PI) / 3, ca = Math.cos(a), sa = Math.sin(a)
      sd += `M ${P(0, 0)} L ${P(ca * r, sa * r)} `
      const m = r * 0.55, b = r * 0.32
      for (const t of [-1, 1]) sd += `M ${P(ca * m, sa * m)} L ${P(ca * m + Math.cos(a + t * 0.8) * b, sa * m + Math.sin(a + t * 0.8) * b)} `
    }
    c.objs.push(new Path(sd, { fill: '', stroke: c.theme.listFill, strokeWidth: Math.max(1.2, r * 0.13), strokeLineCap: 'round', objectCaching: false, shadow: glow() }))
  }
  if (c.d.style.rules) {
    const gap = r * 1.1, len = r * 5.2
    for (const dir of [-1, 1]) {
      const x0 = cx + dir * (r + gap), x1 = x0 + dir * len
      c.objs.push(new Line([x0, cy, x1, cy], { stroke: withAlpha(c.theme.line, 0.9), strokeWidth: Math.max(1.1, r / 9),
        originX: 'center', originY: 'center', shadow: glow() }))
    }
  }
}

/** Fabric 7, chữ 1 dòng, originY 'center': đường chân chữ nằm dưới tâm khung 0,314 × cỡ chữ
 *  (khung cao 1,13 × cỡ chữ; chân chữ cách đỉnh khung 1,13 × (1 − 0,222) × cỡ chữ). */
const BASELINE = 0.314
let inkCtx: CanvasRenderingContext2D | null = null
/** Chiều cao nét mực thật trên / dưới đường chân chữ (gồm cả dấu tiếng Việt: Ề, Ộ…). */
function ink(text: string, font: FontDef, size: number): { asc: number; desc: number } {
  if (!text.trim()) return { asc: 0, desc: 0 }
  inkCtx ??= document.createElement('canvas').getContext('2d')
  if (!inkCtx) return { asc: size * 0.8, desc: size * 0.1 }
  inkCtx.font = `${font.weight} ${size}px "${font.family}"`
  const m = inkCtx.measureText(text)
  return { asc: m.actualBoundingBoxAscent, desc: m.actualBoundingBoxDescent }
}
/** Bề rộng chữ (w) và phần nét mực thò ra ngoài bên trái (l) / phải (r) — nét hoa của chữ viết tay. */
function inkH(text: string, font: FontDef, size: number): { w: number; l: number; r: number } {
  inkCtx ??= document.createElement('canvas').getContext('2d')
  if (!inkCtx || !text) return { w: 0, l: 0, r: 0 }
  inkCtx.font = `${font.weight} ${size}px "${font.family}"`
  const m = inkCtx.measureText(text)
  return { w: m.width, l: Math.max(0, m.actualBoundingBoxLeft), r: Math.max(0, m.actualBoundingBoxRight - m.width) }
}

/** Nét mực một dòng tên bài, tách phần IN HOA và phần viết tay. */
function lineInk(c: Ctx, words: TitleWord[], serifSize: number, scriptSize: number) {
  const serifTxt = words.filter((w) => w.style === 'serif').map((w) => upper(w.text)).join(' ')
  const scriptTxt = words.filter((w) => w.style === 'script').map((w) => nfc(w.text)).join(' ')
  return { serif: ink(serifTxt, c.serif, serifSize), script: ink(scriptTxt, c.script, scriptSize), hasMarks: hasCapMarks(serifTxt) }
}

type Item =
  | { kind: 'title'; words: TitleWord[] }
  | { kind: 'caps'; text: string; size: number; role: Placed['role'] }
  | { kind: 'credit' }
  | { kind: 'swash' }
  | { kind: 'ornament' }
  | { kind: 'label' }

/** Xếp tầng một khối chữ trong khung theo nét mực thật của từng dòng (gồm nét hoa viết tay và dấu tiếng Việt): co từng
 *  dòng cho vừa bề ngang, co cả khối cho vừa chiều cao. Các dòng KHÔNG chồng lên nhau: dòng sau bắt đầu dưới nét mực
 *  thấp nhất của dòng trước, cách thêm một khoảng theo "Giãn dòng". */
function stack(c: Ctx, box: Box, items: Item[], valign: 'center' | 'top', maxH: number) {
  const s = c.d.style.textScale
  const lg = Math.max(0, c.d.style.lineGap ?? 1)
  const f = c.d.fields
  const cx = box.x + box.w / 2
  // up / down: phần chiếm chỗ phía trên / dưới đường chân chữ; draw(baseline, k) vẽ khi cả khối co theo hệ số k
  type Built = { kind: Item['kind']; key: string; up: number; down: number; gap: number; draw: (base: number, k: number) => void }
  const built: Built[] = []
  const titleCount = items.filter((i) => i.kind === 'title').length
  const serif0 = (c.d.template === 'album' ? 104 : titleCount >= 4 ? 124 : 136) * s
  const script0 = (c.d.template === 'album' ? 150 : titleCount >= 4 ? 140 : 156) * s
  let ti = 0
  const accent = c.d.style.accentTheme && THEMES[c.d.style.accentTheme] && c.d.style.accentTheme !== c.d.theme ? c.d.style.accentLine ?? -1 : -1
  for (const it of items) {
    if (it.kind === 'title') {
      const idx = ti
      const l = fitLine(c, it.words, serif0, script0, box.w)
      const m = lineInk(c, it.words, l.serif, l.script)
      const dx = c.d.template === 'album' ? 0 : l.onlyScript ? -box.w * 0.05 : box.w * 0.015
      const maxFs = l.onlyScript ? l.script : Math.max(l.serif, it.words.some((w) => w.style === 'script') ? l.script : 0)
      built.push({ kind: 'title', key: `title-${ti++}`, up: Math.max(m.serif.asc, m.script.asc), down: Math.max(m.serif.desc, m.script.desc), gap: 12 * s * lg,
        draw: (base, k) => {
          const ll = k === 1 ? l : titleLine(c, it.words, l.serif * k, l.script * k)
          // dòng nhấn màu: vẽ dòng này bằng tông khác rồi trả lại tông chung
          const keep = c.theme
          if (accent === idx) c.theme = THEMES[c.d.style.accentTheme as ThemeId]
          glowText(c, ll.text, { ...ll.opts, left: cx + dx, top: base - BASELINE * maxFs * k }, 'title',
            Math.min(l.onlyScript ? Infinity : l.serif * k, l.script * k),
            [base - Math.max(m.serif.asc, m.script.asc) * k, base + Math.max(m.serif.desc, m.script.desc) * k])
          c.theme = keep
        } })
    } else if (it.kind === 'caps') {
      if (!it.text.trim()) continue
      const sp = capsSpec(c, it.text, it.size * s, box.w, c.d.style.rules)
      const m = ink(sp.t, c.caps, sp.size)
      built.push({ kind: 'caps', key: it.role, up: m.asc, down: m.desc, gap: 22 * s * lg,
        draw: (base, k) => drawCaps(c, k === 1 ? sp : capsSpec(c, it.text, sp.size * k, box.w, c.d.style.rules), cx, base - BASELINE * sp.size * k, it.role,
          [base - m.asc * k, base + m.desc * k]) })
    } else if (it.kind === 'credit') {
      if (!f.composer.trim() && !f.creditLabel.trim()) continue
      const lab = nfc(f.creditLabel), name = upper(f.composer)
      const ls = 44 * s, ns = 34 * s
      const lo = { fontFamily: c.script.family, fontWeight: c.script.weight }
      const no = { fontFamily: c.caps.family, fontWeight: c.caps.weight, charSpacing: 160 }
      // nét hoa cuối "Sáng tác:" và đầu tên nhạc sĩ thò ra ngoài bề rộng chữ: cộng vào khoảng cách cho khỏi chạm
      const gapPx = 16 * s + inkH(lab, c.script, ls).r + inkH(name, c.caps, ns).l
      const total = measure(lab, { ...lo, fontSize: ls }) + gapPx + measure(name, { ...no, fontSize: ns })
      const k0 = total > box.w ? box.w / total : 1
      const ml = ink(lab, c.script, ls * k0), mn = ink(name, c.caps, ns * k0)
      built.push({ kind: 'credit', key: 'credit', up: Math.max(ml.asc, mn.asc), down: Math.max(ml.desc, mn.desc), gap: 22 * s * lg, draw: (base, k) => {
        const kk = k0 * k
        const lw = measure(lab, { ...lo, fontSize: ls * kk }), nw = measure(name, { ...no, fontSize: ns * kk })
        const x0 = cx - (lw + gapPx * kk + nw) / 2
        if (lab) glowText(c, lab, { ...lo, fontSize: ls * kk, left: x0 + lw / 2, top: base - BASELINE * ls * kk }, 'credit', ls * kk,
          [base - ml.asc * k, base + ml.desc * k])
        if (name) glowText(c, name, { ...no, fontSize: ns * kk, left: x0 + lw + gapPx * kk + nw / 2, top: base - BASELINE * ns * kk }, 'credit', ns * kk,
          [base - mn.asc * k, base + mn.desc * k])
      } })
    } else if (it.kind === 'swash') {
      if (!c.d.style.swash) continue
      built.push({ kind: 'swash', key: 'swash', up: 12, down: 10, gap: 22 * s * lg, draw: (base) => swash(c, box.x + 24, box.x + box.w - 24, base) })
    } else if (it.kind === 'ornament') {
      const kind = c.d.style.ornament ?? 'none'
      if (kind === 'none') continue
      const r = 17 * s
      built.push({ kind: 'ornament', key: 'ornament', up: r, down: r, gap: 16 * s * lg, draw: (base, k) => ornament(c, kind, cx, base, r * k) })
    } else if (it.kind === 'label') {
      if (!f.albumLabel.trim()) continue
      const size = 70 * s
      const m = ink(nfc(f.albumLabel), c.script, size)
      // chữ "Album" đặt lệch trái, phía trên tiêu đề
      built.push({ kind: 'label', key: 'label', up: m.asc, down: m.desc, gap: 6 * s * lg, draw: (base, k) => {
        glowText(c, nfc(f.albumLabel), { fontFamily: c.script.family, fontWeight: c.script.weight, fontSize: size * k,
          left: cx - box.w * 0.27, top: base - BASELINE * size * k }, 'album-label', size * k, [base - m.asc * k, base + m.desc * k])
      } })
    }
  }
  if (!built.length) return box.y
  built.forEach((b, i) => {
    if (b.kind === 'title' && built[i + 1]?.kind === 'caps') b.gap = 18 * s * lg
  })
  const total = built.reduce((a, b, i) => a + b.up + b.down + (i < built.length - 1 ? b.gap : 0), 0)
  const k = Math.min(1, maxH / total)
  let y = valign === 'center' ? box.y + (box.h - total * k) / 2 : box.y
  built.forEach((b, i) => {
    y += b.up * k
    const base = y
    part(c, b.key, () => b.draw(base, k))
    y += b.down * k + (i < built.length - 1 ? b.gap * k : 0)
  })
  return y
}

function trackList(c: Ctx, area: Box): { size: number; cols: number } | null {
  const tracks = c.d.fields.tracks.map((t) => upper(t.trim())).filter(Boolean)
  if (!tracks.length || area.h < 40) return null
  const n = tracks.length
  const cols = c.d.fields.columns === 'auto' ? (n <= 12 ? 1 : 2) : c.d.fields.columns
  const perCol = Math.ceil(n / cols)
  const rowF = 1.36
  const colGap = 28
  const font = { fontFamily: c.caps.family, fontWeight: c.caps.weight }
  let size = Math.min(28 * c.d.style.textScale, area.h / (perCol * rowF))
  const colW = (area.w - colGap * (cols - 1)) / cols
  const numText = n >= 10 ? '00.' : '0.'
  for (let guard = 0; guard < 40; guard++) {
    const numW = measure(numText, { ...font, fontSize: size }) + size * 0.45
    const widest = Math.max(...tracks.map((t) => measure(t, { ...font, fontSize: size, charSpacing: 40 })))
    if (numW + widest <= colW || size <= 9) break
    size *= 0.95
  }
  const numW = measure(numText, { ...font, fontSize: size }) + size * 0.45
  const colWidths = Array.from({ length: cols }, (_, ci) => {
    const part = tracks.slice(ci * perCol, (ci + 1) * perCol)
    return numW + Math.max(0, ...part.map((t) => measure(t, { ...font, fontSize: size, charSpacing: 40 })))
  })
  const blockW = colWidths.reduce((a, b) => a + b, 0) + colGap * (cols - 1)
  let x = area.x + Math.max(0, (area.w - blockW) / 2)
  const st = { ...font, fontSize: size, originY: 'top', fill: c.theme.listFill, objectCaching: false,
    shadow: new Shadow({ color: c.theme.glow, blur: 7 * c.d.style.glow, offsetX: 0, offsetY: 0 }) }
  for (let ci = 0; ci < cols; ci++) {
    for (let r = 0; r < perCol; r++) {
      const i = ci * perCol + r
      if (i >= n) break
      const y = area.y + r * size * rowF
      c.objs.push(new FabricText(`${i + 1}.`, { ...st, left: x + numW - size * 0.45, originX: 'right', top: y } as any))
      const t = new FabricText(tracks[i], { ...st, left: x + numW, originX: 'left', top: y, charSpacing: 40 } as any)
      c.objs.push(t)
      const b = t.getBoundingRect()
      c.placed.push({ role: 'track', box: { x: x, y: b.top, w: numW + b.width, h: b.height }, size })
    }
    x += colWidths[ci] + colGap
  }
  return { size, cols }
}

/** Khung ảnh nền "phủ kín" 16:9 theo phóng / dời. */
export function bgRect(img: { width: number; height: number }, bg: Design['bg']) {
  const s = Math.max(W / img.width, H / img.height) * Math.max(1, bg.zoom)
  const w = img.width * s, h = img.height * s
  const cl = (v: number) => Math.max(-1, Math.min(1, v))
  return { s, x: (W - w) / 2 - cl(bg.x) * (w - W) / 2, y: (H - h) / 2 - cl(bg.y) * (h - H) / 2, w, h }
}

/** Ca sĩ đã tách nền: ảnh nền cắt theo mặt nạ (PNG alpha từ máy chủ), cỡ bằng mặt nạ (rộng ≤ 2560). */
export function makePerson(bg: HTMLImageElement, mask: HTMLImageElement): HTMLCanvasElement {
  const cv = document.createElement('canvas')
  cv.width = mask.naturalWidth || mask.width
  cv.height = mask.naturalHeight || mask.height
  const ctx = cv.getContext('2d')!
  ctx.drawImage(bg, 0, 0, cv.width, cv.height)
  ctx.globalCompositeOperation = 'destination-in'
  ctx.drawImage(mask, 0, 0, cv.width, cv.height)
  return cv
}

/** Khung người trong mặt nạ (0–1 theo ảnh), null nếu mặt nạ trống. */
export function maskBox(mask: CanvasImageSource & { width: number; height: number }): Face | null {
  const w = 160, h = Math.max(1, Math.round(160 * (mask.height / mask.width)))
  const cv = document.createElement('canvas')
  cv.width = w
  cv.height = h
  const ctx = cv.getContext('2d', { willReadFrequently: true })
  if (!ctx) return null
  ctx.drawImage(mask, 0, 0, w, h)
  const px = ctx.getImageData(0, 0, w, h).data
  let x0 = w, y0 = h, x1 = -1, y1 = -1
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (px[(y * w + x) * 4 + 3] < 128) continue
    if (x < x0) x0 = x
    if (x > x1) x1 = x
    if (y < y0) y0 = y
    if (y > y1) y1 = y
  }
  return x1 < 0 ? null : { x: x0 / w, y: y0 / h, w: (x1 + 1 - x0) / w, h: (y1 + 1 - y0) / h }
}

/** Dời / phóng / lật ca sĩ: p' = neo + (±s, s)·(p − neo) + dời. Neo = giữa mép dưới khung người (ca sĩ "đứng" yên khi phóng). */
export interface PersonXf {
  ax: number
  ay: number
  s: number
  f: 1 | -1
  ox: number
  oy: number
}
export const NO_XF: PersonXf = { ax: 0, ay: 0, s: 1, f: 1, ox: 0, oy: 0 }

/** Ca sĩ có đang được ghép lên nền mới không (chỉ khi đó mới dời / phóng / lật được). */
export const isSwapped = (d: Design, a: { bg: unknown; person?: unknown; backdrop?: unknown }) => !!(d.person?.swap && a.bg && a.person && a.backdrop)

export function personXf(d: Design, src: { width: number; height: number }, pbox: Face | null | undefined, swapped: boolean): PersonXf {
  const p = d.person
  if (!swapped || !p) return NO_XF
  const r = bgRect(src, d.bg)
  const b = pbox ?? { x: 0, y: 0, w: 1, h: 1 }
  return { ax: r.x + (b.x + b.w / 2) * r.w, ay: r.y + (b.y + b.h) * r.h, s: Math.max(0.3, Math.min(3, p.scale || 1)),
    f: p.flip ? -1 : 1, ox: p.x || 0, oy: p.y || 0 }
}
export const xfPoint = (t: PersonXf, x: number, y: number): [number, number] =>
  [t.ax + t.f * t.s * (x - t.ax) + t.ox, t.ay + t.s * (y - t.ay) + t.oy]
export function xfBox(t: PersonXf, b: Box): Box {
  const [x0, y0] = xfPoint(t, b.x, b.y), [x1, y1] = xfPoint(t, b.x + b.w, b.y + b.h)
  return { x: Math.min(x0, x1), y: Math.min(y0, y1), w: Math.abs(x1 - x0), h: Math.abs(y1 - y0) }
}
/** Vẽ ảnh khớp khung ảnh nền r (khung 1280×720) đã dời / phóng / lật lên ctx có tỉ lệ k so với khung. */
export function drawXf(ctx: CanvasRenderingContext2D, img: CanvasImageSource, r: Box, t: PersonXf, k: number) {
  ctx.save()
  ctx.translate(k * (t.ax + t.ox), k * (t.ay + t.oy))
  ctx.scale(t.f * t.s, t.s)
  ctx.translate(-k * t.ax, -k * t.ay)
  ctx.drawImage(img, k * r.x, k * r.y, k * r.w, k * r.h)
  ctx.restore()
}

/** Mặt nạ người đặt lên khung 1280×720 theo cách cắt ảnh nền hiện tại (thu nhỏ 1/4), đã dời / phóng / lật nếu có. */
export function personMap(mask: HTMLImageElement, src: { width: number; height: number }, bg: Design['bg'], t: PersonXf = NO_XF): PersonMap {
  const w = W / 4, h = H / 4
  const cv = document.createElement('canvas')
  cv.width = w
  cv.height = h
  const ctx = cv.getContext('2d', { willReadFrequently: true })!
  const r = bgRect(src, bg)
  drawXf(ctx, mask, r, t, 1 / 4)
  const px = ctx.getImageData(0, 0, w, h).data
  const a = new Uint8ClampedArray(w * h)
  let sx = 0, n = 0
  for (let i = 0; i < a.length; i++) {
    a[i] = px[i * 4 + 3]
    if (a[i] >= 128) {
      sx += i % w
      n++
    }
  }
  return { w, h, a, cx: n ? (sx / n) * 4 : null }
}

/** Ảnh phủ kín khung, căn giữa (nền mới). */
const coverRect = (img: { width: number; height: number }) => bgRect(img, { zoom: 1, x: 0, y: 0 })

function union(boxes: Box[]): Box | null {
  if (!boxes.length) return null
  const x0 = Math.min(...boxes.map((b) => b.x)), y0 = Math.min(...boxes.map((b) => b.y))
  const x1 = Math.max(...boxes.map((b) => b.x + b.w)), y1 = Math.max(...boxes.map((b) => b.y + b.h))
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 }
}

/** Vẽ toàn bộ ảnh bìa lên canvas Fabric, trả về vị trí các khối chữ để kiểm tra. */
export function renderDesign(canvas: StaticCanvas, d: Design, a: Assets): LayoutInfo {
  cache.clearFontCache()
  const theme = THEMES[d.theme] ?? THEMES.tim
  const c: Ctx = { d, theme, serif: fontById(SERIF_FONTS, d.style.serif), script: fontById(SCRIPT_FONTS, d.style.script),
    caps: fontById(CAPS_FONTS, d.style.caps), objs: [], placed: [], parts: [] }
  const faces: Box[] = []
  const personCut: LayoutInfo['personCut'] = []
  let personCutFix: LayoutInfo['personCutFix']

  // 1. ảnh nền (hoặc "nền mới" khi ghép ca sĩ lên nền khác)
  const px = d.person ?? { keep: false, dim: 0, rim: 0, behind: false, swap: false, scene: 'upload', x: 0, y: 0, scale: 1, flip: false }
  const person = a.bg && a.person ? a.person : null
  const swapped = isSwapped(d, a)
  let personObj: ((shadow?: Shadow) => FabricImage) | null = null
  let ps = 1
  if (a.bg) {
    const r = bgRect(a.bg, d.bg)
    if (swapped && a.backdrop) {
      const b = coverRect(a.backdrop)
      c.objs.push(new FabricImage(a.backdrop, { left: b.x, top: b.y, scaleX: b.s, scaleY: b.s, originX: 'left', originY: 'top', objectCaching: false }))
    } else {
      c.objs.push(new FabricImage(a.bg, { left: r.x, top: r.y, scaleX: r.s, scaleY: r.s, originX: 'left', originY: 'top', objectCaching: false }))
    }
    const t = personXf(d, a.bg, a.personBox, swapped)
    if (person && swapped && a.personBox) {
      // ca sĩ chạm mép ảnh gốc ở cạnh nào thì cạnh đó là đường cắt thẳng: lộ ra nếu đã nằm trong khung
      const pb = a.personBox, tb = xfBox(t, r), e = 0.01, m = 3
      const flip = t.f < 0
      if (pb.y <= e && tb.y > m) personCut.push('trên')
      if (pb.y + pb.h >= 1 - e && tb.y + tb.h < H - m) personCut.push('dưới')
      const leftCut = pb.x <= e, rightCut = pb.x + pb.w >= 1 - e
      if ((flip ? rightCut : leftCut) && tb.x > m) personCut.push('trái')
      if ((flip ? leftCut : rightCut) && tb.x + tb.w < W - m) personCut.push('phải')
      if (personCut.length) {
        const has = (s: string) => personCut.includes(s as never)
        const grow = (has('trên') && has('dưới')) || (has('trái') && has('phải'))
        personCutFix = { grow,
          dx: has('trái') && has('phải') ? 0 : has('trái') ? -tb.x : has('phải') ? W - (tb.x + tb.w) : 0,
          dy: has('trên') && has('dưới') ? 0 : has('trên') ? -tb.y : has('dưới') ? H - (tb.y + tb.h) : 0 }
      }
    }
    for (const f of a.faces) faces.push(xfBox(t, { x: r.x + f.x * r.w, y: r.y + f.y * r.h, w: f.w * r.w, h: f.h * r.h }))
    if (person) {
      ps = r.w / person.width
      const [mx, my] = xfPoint(t, r.x + r.w / 2, r.y + r.h / 2)
      personObj = (shadow) => new FabricImage(person, { left: mx, top: my, scaleX: ps * t.s, scaleY: ps * t.s, flipX: t.f < 0,
        originX: 'center', originY: 'center', objectCaching: false, shadow })
      ps *= t.s
    }
  } else {
    c.objs.push(new Rect({ left: 0, top: 0, width: W, height: H, originX: 'left', originY: 'top',
      fill: new Gradient({ type: 'linear', gradientUnits: 'percentage', coords: { x1: 0, y1: 0, x2: 1, y2: 1 },
        colorStops: [{ offset: 0, color: '#120c2a' }, { offset: 1, color: '#3a2470' }] }) }))
  }
  // 2. làm tối riêng nền (ca sĩ vẽ lại phía trên), rồi làm tối nền phía sau chữ cho dễ đọc
  if (personObj && px.dim > 0)
    c.objs.push(new Rect({ left: 0, top: 0, width: W, height: H, originX: 'left', originY: 'top', fill: `rgba(6,4,18,${px.dim.toFixed(3)})` }))
  if (d.style.shade > 0) {
    const right = d.side === 'right'
    c.objs.push(new Rect({ left: 0, top: 0, width: W, height: H, originX: 'left', originY: 'top',
      fill: new Gradient({ type: 'linear', gradientUnits: 'percentage', coords: { x1: right ? 0.38 : 0.62, y1: 0, x2: right ? 1 : 0, y2: 0 },
        colorStops: [{ offset: 0, color: 'rgba(0,0,0,0)' }, { offset: 0.55, color: `rgba(6,4,18,${(d.style.shade * 0.75).toFixed(3)})` },
          { offset: 1, color: `rgba(6,4,18,${d.style.shade.toFixed(3)})` }] }) }))
  }

  // 2b. ca sĩ phía trên lớp làm tối (+ viền sáng màu chữ). Bóng Fabric nhân theo tỉ lệ ảnh -> chia lại cho đúng px khung.
  if (personObj && (px.keep || swapped || px.dim > 0 || px.rim > 0)) {
    if (px.rim > 0) {
      c.objs.push(personObj(new Shadow({ color: theme.glow, blur: (46 * px.rim) / ps, offsetX: 0, offsetY: 0 })))
      c.objs.push(personObj(new Shadow({ color: theme.glow, blur: (12 * px.rim) / ps, offsetX: 0, offsetY: 0 })))
    } else c.objs.push(personObj())
  }

  // 3. khối chữ — logo cùng phía với chữ thì khối chữ bắt đầu dưới logo
  const f = d.fields
  const logoPos = !a.logo || d.style.logo === 'none' ? null : d.style.logo === 'auto' ? d.side : d.style.logo
  const logoW = 96, logoH = a.logo ? a.logo.height * (logoW / a.logo.width) : 0
  const underLogo = (z: Box): Box => {
    if (logoPos !== d.side) return z
    const top = Math.max(z.y, 12 + logoH + 4)
    return { ...z, y: top, h: z.y + z.h - top }
  }
  let trackInfo: { size: number; cols: number } | null = null
  if (d.template === 'album') {
    const z = underLogo(mirror(ZONES.album, d.side))
    const box = { ...z, x: z.x + d.offset.x, y: z.y + d.offset.y }
    const hasTracks = f.tracks.some((t) => t.trim())
    const items: Item[] = [{ kind: 'label' }, ...f.title.filter((l) => l.length).map((words) => ({ kind: 'title' as const, words })),
      { kind: 'caps', text: f.subtitle, size: 30, role: 'subtitle' }]
    const headH = hasTracks ? box.h * 0.46 : box.h
    const bottom = stack(c, { ...box, h: headH }, items, hasTracks ? 'top' : 'center', headH)
    if (d.style.sparkle && f.subtitle.trim()) {
      const m = d.moves?.subtitle
      sparkle(c, box.x + box.w * 0.72 + (m?.x || 0), bottom - 44 * d.style.textScale + (m?.y || 0), 11)
    }
    if (hasTracks) trackInfo = part(c, 'tracks', () => trackList(c, { x: box.x, y: bottom + 18, w: box.w, h: box.y + box.h - bottom - 18 }))
  } else {
    const z = underLogo(mirror(ZONES.mv, d.side))
    const box = { ...z, x: z.x + d.offset.x, y: z.y + d.offset.y }
    const title = f.title.filter((l) => l.length).map((words) => ({ kind: 'title' as const, words }))
    const singer: Item = { kind: 'caps', text: f.singer, size: 46, role: 'singer' }
    // khẩu hiệu nhỏ giữa hai gạch ngay dưới tên bài (trống thì stack bỏ qua)
    const tag: Item = { kind: 'caps', text: f.tagline ?? '', size: 24, role: 'tagline' }
    const items: Item[] = d.template === 'mv'
      ? d.style.kickerBelow
        ? [...title, tag, { kind: 'swash' }, { kind: 'ornament' }, singer, { kind: 'caps', text: f.kicker, size: 24, role: 'kicker' }]
        : [{ kind: 'caps', text: f.kicker, size: 30, role: 'kicker' }, ...title, tag, { kind: 'swash' }, { kind: 'ornament' }, singer]
      : [...title, tag, { kind: 'swash' }, { kind: 'ornament' }, { kind: 'credit' }, { kind: 'caps', text: f.kicker, size: 24, role: 'kicker' }]
    stack(c, box, items, 'center', box.h)
  }

  // 3b. chữ nằm SAU ca sĩ: vẽ ca sĩ lần nữa đè lên chữ (tóc / vai che nhẹ chữ)
  if (personObj && px.behind) c.objs.push(personObj())

  // 4. logo
  if (a.logo && logoPos) {
    const s = logoW / a.logo.width
    const x = logoPos === 'right' ? W - 14 - logoW : 14
    c.objs.push(new FabricImage(a.logo, { left: x, top: 12, scaleX: s, scaleY: s, originX: 'left', originY: 'top', objectCaching: false }))
    c.placed.push({ role: 'logo', box: { x, y: 12, w: logoW, h: logoH }, size: 0 })
  }

  canvas.clear()
  canvas.backgroundColor = '#000'
  canvas.add(...c.objs)
  canvas.renderAll()

  const titles = c.placed.filter((p) => p.role === 'title')
  return {
    placed: c.placed,
    parts: c.parts,
    block: union(c.placed.filter((p) => p.role !== 'logo').map((p) => p.box)),
    faces,
    titleMin: titles.length ? Math.min(...titles.map((t) => t.size)) : 0,
    trackSize: trackInfo?.size ?? null,
    trackCols: trackInfo?.cols ?? 0,
    personCut,
    personCutFix,
  }
}

export function createCanvas(el: HTMLCanvasElement): StaticCanvas {
  return new StaticCanvas(el, { width: W, height: H, enableRetinaScaling: false, renderOnAddRemove: false })
}

/** Xuất JPG: mặc định 1920×1080; tự hạ chất lượng nếu vượt 2 MB. */
export async function exportJpeg(canvas: StaticCanvas, width: 1280 | 1920): Promise<Blob> {
  const multiplier = width / W
  for (const q of [0.92, 0.86, 0.8, 0.72, 0.62]) {
    const url = canvas.toDataURL({ format: 'jpeg', quality: q, multiplier, enableRetinaScaling: false })
    const blob = await (await fetch(url)).blob()
    if (blob.size <= 1.9 * 1024 * 1024) return blob
  }
  throw new Error('Ảnh xuất vẫn vượt 2 MB — giảm phóng ảnh nền rồi thử lại')
}

/** Gợi ý tông màu theo màu nền ở bên đặt chữ: ấm → vàng, tím → tím, còn lại xanh. */
export function suggestTheme(img: HTMLImageElement, side: Side): ThemeId {
  const cv = document.createElement('canvas')
  cv.width = 64
  cv.height = 36
  const ctx = cv.getContext('2d', { willReadFrequently: true })
  if (!ctx) return 'tim'
  const r = bgRect(img, { zoom: 1, x: 0, y: 0 })
  ctx.drawImage(img, r.x / 20, r.y / 20, r.w / 20, r.h / 20)
  const data = ctx.getImageData(side === 'right' ? 34 : 0, 0, 30, 36).data
  let R = 0, G = 0, B = 0, n = 0
  for (let i = 0; i < data.length; i += 4) {
    const wgt = Math.max(data[i], data[i + 1], data[i + 2]) + 1
    R += data[i] * wgt; G += data[i + 1] * wgt; B += data[i + 2] * wgt; n += wgt
  }
  R /= n; G /= n; B /= n
  if (R > G * 1.6 && R > B * 1.2) return 'hong' // nền đỏ Tết / hoa đào
  if (R > B * 1.05 && R >= G * 0.95) return 'vang'
  return R / Math.max(B, 1) > 0.62 ? 'tim' : 'xanh'
}

/** Gợi ý bên đặt chữ: phía không có mặt ca sĩ (mặt lớn nhất). */
export function suggestSide(faces: Face[]): Side {
  if (!faces.length) return 'right'
  const f = [...faces].sort((a, b) => b.w * b.h - a.w * a.h)[0]
  return f.x + f.w / 2 < 0.5 ? 'right' : 'left'
}

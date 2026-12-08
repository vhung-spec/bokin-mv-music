/** Nền có sẵn để ghép ca sĩ (đã tách nền) lên: vẽ bằng mã (gradient, đèn, bokeh…), không dùng ảnh có bản quyền.
 *  Mỗi nền dùng bộ số ngẫu nhiên cố định -> vẽ lần nào cũng y hệt (bản xuất khớp bản xem trước).
 *  Riêng "Ảnh gốc làm mờ" dựng từ chính ảnh nền: xóa ca sĩ khỏi ảnh (lấp bằng màu xung quanh) rồi làm mờ — dời ca sĩ đi
 *  chỗ khác không còn bóng ca sĩ cũ. */

export interface SceneDef {
  id: string
  label: string
  /** cần ảnh nền gốc + mặt nạ ca sĩ */
  needsSource?: boolean
}

export const SCENES: SceneDef[] = [
  { id: 'blur', label: 'Ảnh gốc làm mờ', needsSource: true },
  { id: 'tim-bokeh', label: 'Tím lung linh' },
  { id: 'xanh-dem', label: 'Xanh đêm' },
  { id: 'phong-tra', label: 'Phòng trà vàng' },
  { id: 'san-khau', label: 'Sân khấu đèn rọi' },
  { id: 'dem-trang', label: 'Đêm trăng' },
  { id: 'hoa-roi', label: 'Hoa rơi' },
  { id: 'mua-dem', label: 'Mưa đêm phố' },
  { id: 'khoi-tim', label: 'Khói sương tím' },
]

export const sceneById = (id: string) => SCENES.find((s) => s.id === id) ?? null

/** Bộ số ngẫu nhiên có hạt giống (mulberry32). */
function rng(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

type C = CanvasRenderingContext2D

function vgrad(c: C, w: number, h: number, stops: [number, string][]) {
  const g = c.createLinearGradient(0, 0, 0, h)
  for (const [o, col] of stops) g.addColorStop(o, col)
  c.fillStyle = g
  c.fillRect(0, 0, w, h)
}

function glow(c: C, x: number, y: number, r: number, col: string, a = 1) {
  const g = c.createRadialGradient(x, y, 0, x, y, r)
  g.addColorStop(0, col)
  g.addColorStop(1, 'rgba(0,0,0,0)')
  c.globalAlpha = a
  c.fillStyle = g
  c.fillRect(x - r, y - r, 2 * r, 2 * r)
  c.globalAlpha = 1
}

/** Đốm sáng mờ (bokeh): đĩa có viền sáng nhẹ, cộng sáng. */
function bokeh(c: C, w: number, h: number, seed: number, n: number, colors: string[], opt: { rMin: number; rMax: number; yMin?: number; yMax?: number; a?: number }) {
  const r = rng(seed)
  c.save()
  c.globalCompositeOperation = 'lighter'
  for (let i = 0; i < n; i++) {
    const rad = (opt.rMin + (opt.rMax - opt.rMin) * r() ** 1.6) * w
    const x = r() * w
    const y = ((opt.yMin ?? 0) + ((opt.yMax ?? 1) - (opt.yMin ?? 0)) * r()) * h
    const col = colors[Math.floor(r() * colors.length)]
    const a = (opt.a ?? 0.35) * (0.35 + 0.65 * r())
    const g = c.createRadialGradient(x, y, 0, x, y, rad)
    g.addColorStop(0, col)
    g.addColorStop(0.72, col)
    g.addColorStop(0.9, col)
    g.addColorStop(1, 'rgba(0,0,0,0)')
    c.globalAlpha = a
    c.fillStyle = g
    c.beginPath()
    c.arc(x, y, rad, 0, Math.PI * 2)
    c.fill()
  }
  c.restore()
}

/** Chùm đèn rọi từ (x, y) xuống, mở góc spread. */
function beam(c: C, x: number, y: number, angle: number, spread: number, len: number, col: string, a: number) {
  c.save()
  c.globalCompositeOperation = 'lighter'
  c.translate(x, y)
  c.rotate(angle)
  const g = c.createLinearGradient(0, 0, 0, len)
  g.addColorStop(0, col)
  g.addColorStop(1, 'rgba(0,0,0,0)')
  c.globalAlpha = a
  c.fillStyle = g
  c.beginPath()
  c.moveTo(-len * 0.01, 0)
  c.lineTo(len * 0.01, 0)
  c.lineTo(Math.tan(spread) * len, len)
  c.lineTo(-Math.tan(spread) * len, len)
  c.closePath()
  c.fill()
  c.restore()
}

function stars(c: C, w: number, h: number, seed: number, n: number, yMax: number) {
  const r = rng(seed)
  c.save()
  for (let i = 0; i < n; i++) {
    const x = r() * w, y = r() * h * yMax, s = (0.4 + r() * 1.3) * (w / 1920)
    c.globalAlpha = 0.25 + r() * 0.7
    c.fillStyle = '#fff'
    c.beginPath()
    c.arc(x, y, s, 0, Math.PI * 2)
    c.fill()
  }
  c.restore()
}

/** Sương khói: nhiều đốm mềm lớn, độ đậm thấp. */
function fog(c: C, w: number, h: number, seed: number, n: number, colors: string[], a: number, yMin = 0, yMax = 1) {
  const r = rng(seed)
  c.save()
  c.globalCompositeOperation = 'screen'
  for (let i = 0; i < n; i++) {
    const x = r() * w, y = (yMin + (yMax - yMin) * r()) * h, rad = (0.12 + r() * 0.3) * w
    glow(c, x, y, rad, colors[i % colors.length], a * (0.4 + 0.6 * r()))
  }
  c.restore()
}

function vignette(c: C, w: number, h: number, a: number) {
  const g = c.createRadialGradient(w / 2, h * 0.45, h * 0.35, w / 2, h * 0.5, w * 0.75)
  g.addColorStop(0, 'rgba(0,0,0,0)')
  g.addColorStop(1, `rgba(0,0,0,${a})`)
  c.fillStyle = g
  c.fillRect(0, 0, w, h)
}

function petals(c: C, w: number, h: number, seed: number, n: number) {
  const r = rng(seed)
  c.save()
  for (let i = 0; i < n; i++) {
    const x = r() * w, y = r() * h, s = (0.006 + r() * 0.012) * w * (r() < 0.15 ? 1.8 : 1)
    const blur = r() < 0.3
    c.save()
    c.translate(x, y)
    c.rotate(r() * Math.PI * 2)
    c.globalAlpha = blur ? 0.25 : 0.55 + r() * 0.4
    const g = c.createLinearGradient(-s, 0, s, 0)
    g.addColorStop(0, '#ffd6e6')
    g.addColorStop(1, '#f08bb4')
    c.fillStyle = g
    c.beginPath()
    c.ellipse(0, 0, s, s * 0.55, 0, 0, Math.PI * 2)
    c.fill()
    c.restore()
  }
  c.restore()
}

function rain(c: C, w: number, h: number, seed: number, n: number) {
  const r = rng(seed)
  c.save()
  c.strokeStyle = 'rgba(200,220,255,0.9)'
  c.lineCap = 'round'
  for (let i = 0; i < n; i++) {
    const x = r() * w, y = r() * h, len = (0.02 + r() * 0.05) * h
    c.globalAlpha = 0.06 + r() * 0.16
    c.lineWidth = (0.6 + r() * 1.2) * (w / 1920)
    c.beginPath()
    c.moveTo(x, y)
    c.lineTo(x - len * 0.12, y + len)
    c.stroke()
  }
  c.restore()
}

/** Vẽ một nền có sẵn lên ctx kích thước w×h. */
export function drawScene(id: string, c: C, w: number, h: number) {
  c.save()
  c.globalCompositeOperation = 'source-over'
  switch (id) {
    case 'tim-bokeh':
      vgrad(c, w, h, [[0, '#120726'], [0.55, '#2a0f4f'], [1, '#160828']])
      glow(c, w * 0.3, h * 0.35, w * 0.55, 'rgba(150,70,230,0.55)')
      glow(c, w * 0.85, h * 0.2, w * 0.4, 'rgba(230,90,200,0.35)')
      bokeh(c, w, h, 11, 70, ['rgba(200,140,255,1)', 'rgba(255,150,230,1)', 'rgba(150,120,255,1)'], { rMin: 0.008, rMax: 0.06, a: 0.32 })
      vignette(c, w, h, 0.6)
      break
    case 'xanh-dem':
      vgrad(c, w, h, [[0, '#030a1f'], [0.6, '#0b2350'], [1, '#04102a']])
      glow(c, w * 0.5, h * 0.95, w * 0.6, 'rgba(60,130,255,0.45)')
      beam(c, w * 0.2, -h * 0.05, -0.25, 0.09, h * 1.3, 'rgba(120,180,255,0.9)', 0.18)
      beam(c, w * 0.8, -h * 0.05, 0.25, 0.09, h * 1.3, 'rgba(120,180,255,0.9)', 0.18)
      bokeh(c, w, h, 23, 55, ['rgba(110,170,255,1)', 'rgba(170,210,255,1)', 'rgba(80,120,240,1)'], { rMin: 0.006, rMax: 0.05, a: 0.3 })
      vignette(c, w, h, 0.65)
      break
    case 'phong-tra':
      vgrad(c, w, h, [[0, '#140a04'], [0.5, '#3a220e'], [1, '#1a0d05']])
      glow(c, w * 0.25, h * 0.4, w * 0.5, 'rgba(255,170,80,0.45)')
      glow(c, w * 0.8, h * 0.3, w * 0.35, 'rgba(255,200,120,0.3)')
      bokeh(c, w, h, 37, 80, ['rgba(255,190,100,1)', 'rgba(255,220,150,1)', 'rgba(240,140,60,1)'], { rMin: 0.008, rMax: 0.055, a: 0.36, yMax: 0.8 })
      vgrad(c, w, h, [[0, 'rgba(0,0,0,0)'], [0.75, 'rgba(0,0,0,0)'], [1, 'rgba(10,5,0,0.6)']])
      vignette(c, w, h, 0.6)
      break
    case 'san-khau': {
      vgrad(c, w, h, [[0, '#05030c'], [0.7, '#120a24'], [1, '#1d1033']])
      const cols = ['rgba(190,150,255,1)', 'rgba(255,255,255,1)', 'rgba(130,170,255,1)', 'rgba(255,255,255,1)', 'rgba(190,150,255,1)']
      cols.forEach((col, i) => {
        const x = w * (0.1 + i * 0.2)
        beam(c, x, -h * 0.02, (0.5 - (i / 4)) * -0.5, 0.07, h * 1.2, col, 0.16)
      })
      glow(c, w * 0.5, h * 1.02, w * 0.55, 'rgba(170,130,255,0.5)')
      fog(c, w, h, 41, 10, ['rgba(140,110,220,1)', 'rgba(90,90,180,1)'], 0.12, 0.65, 1)
      bokeh(c, w, h, 43, 24, ['rgba(255,255,255,1)', 'rgba(200,170,255,1)'], { rMin: 0.004, rMax: 0.02, a: 0.4, yMax: 0.25 })
      vignette(c, w, h, 0.55)
      break
    }
    case 'dem-trang':
      vgrad(c, w, h, [[0, '#02040f'], [0.6, '#0c1838'], [1, '#132447']])
      stars(c, w, h, 53, 260, 0.75)
      glow(c, w * 0.72, h * 0.26, w * 0.32, 'rgba(180,200,255,0.5)')
      glow(c, w * 0.72, h * 0.26, w * 0.07, 'rgba(255,250,235,1)')
      c.fillStyle = '#fffaf0'
      c.beginPath()
      c.arc(w * 0.72, h * 0.26, w * 0.045, 0, Math.PI * 2)
      c.fill()
      fog(c, w, h, 59, 12, ['rgba(80,110,180,1)', 'rgba(120,140,200,1)'], 0.14, 0.7, 1.05)
      vignette(c, w, h, 0.5)
      break
    case 'hoa-roi':
      vgrad(c, w, h, [[0, '#2a0f22'], [0.6, '#4a1838'], [1, '#22091a']])
      glow(c, w * 0.3, h * 0.3, w * 0.5, 'rgba(255,140,190,0.4)')
      glow(c, w * 0.8, h * 0.7, w * 0.4, 'rgba(255,190,220,0.25)')
      bokeh(c, w, h, 61, 40, ['rgba(255,170,210,1)', 'rgba(255,220,235,1)'], { rMin: 0.01, rMax: 0.05, a: 0.25 })
      petals(c, w, h, 67, 90)
      vignette(c, w, h, 0.55)
      break
    case 'mua-dem':
      vgrad(c, w, h, [[0, '#050a14'], [0.6, '#0e1a2e'], [1, '#0a1220']])
      bokeh(c, w, h, 71, 90, ['rgba(255,180,90,1)', 'rgba(120,180,255,1)', 'rgba(255,110,110,1)', 'rgba(255,230,170,1)'],
        { rMin: 0.01, rMax: 0.045, a: 0.35, yMin: 0.35, yMax: 0.95 })
      rain(c, w, h, 73, 420)
      vgrad(c, w, h, [[0, 'rgba(0,0,0,0.35)'], [0.4, 'rgba(0,0,0,0)'], [1, 'rgba(0,0,0,0.25)']])
      vignette(c, w, h, 0.55)
      break
    case 'khoi-tim':
      vgrad(c, w, h, [[0, '#0d0618'], [1, '#1c0d33']])
      fog(c, w, h, 83, 26, ['rgba(150,90,230,1)', 'rgba(90,70,200,1)', 'rgba(210,120,220,1)'], 0.22)
      stars(c, w, h, 89, 60, 1)
      vignette(c, w, h, 0.6)
      break
    default:
      vgrad(c, w, h, [[0, '#120c2a'], [1, '#3a2470']])
  }
  c.restore()
}

/** Ảnh gốc bỏ ca sĩ (lấp bằng màu xung quanh) rồi làm mờ mạnh. */
function drawBlurred(c: C, w: number, h: number, src: CanvasImageSource & { width: number; height: number }, mask: CanvasImageSource) {
  // 1. thu nhỏ còn 64×36, ca sĩ khoét bỏ (alpha 0)
  const sw = 64, sh = 36
  const s = document.createElement('canvas')
  s.width = sw
  s.height = sh
  const sc = s.getContext('2d', { willReadFrequently: true })!
  const k = Math.max(sw / src.width, sh / src.height)
  const dw = src.width * k, dh = src.height * k, dx = (sw - dw) / 2, dy = (sh - dh) / 2
  sc.drawImage(src, dx, dy, dw, dh)
  sc.globalCompositeOperation = 'destination-out'
  sc.drawImage(mask, dx, dy, dw, dh)
  sc.globalCompositeOperation = 'source-over'
  // 2. lấp lỗ: lặp lan màu từ ô kề (ô trong suốt lấy trung bình các ô đã có màu)
  const im = sc.getImageData(0, 0, sw, sh)
  const p = im.data
  const known = new Uint8Array(sw * sh)
  for (let i = 0; i < sw * sh; i++) {
    if (p[i * 4 + 3] > 200) known[i] = 1
  }
  for (let iter = 0; iter < 80; iter++) {
    let changed = 0
    const next = known.slice()
    for (let y = 0; y < sh; y++) for (let x = 0; x < sw; x++) {
      const i = y * sw + x
      if (known[i]) continue
      let r = 0, g = 0, b = 0, n = 0
      for (let oy = -1; oy <= 1; oy++) for (let ox = -1; ox <= 1; ox++) {
        const xx = x + ox, yy = y + oy
        if (xx < 0 || yy < 0 || xx >= sw || yy >= sh) continue
        const j = yy * sw + xx
        if (!known[j]) continue
        r += p[j * 4]; g += p[j * 4 + 1]; b += p[j * 4 + 2]; n++
      }
      if (n) {
        p[i * 4] = r / n; p[i * 4 + 1] = g / n; p[i * 4 + 2] = b / n; p[i * 4 + 3] = 255
        next[i] = 1
        changed++
      }
    }
    known.set(next)
    if (!changed) break
  }
  for (let i = 0; i < sw * sh; i++) if (!known[i]) { p[i * 4] = 20; p[i * 4 + 1] = 14; p[i * 4 + 2] = 40; p[i * 4 + 3] = 255 }
  sc.putImageData(im, 0, 0)
  // 3. phóng lại qua 2 bậc cho mượt, làm mờ thêm nếu trình duyệt hỗ trợ filter, tối nhẹ
  const m = document.createElement('canvas')
  m.width = 320
  m.height = 180
  const mc = m.getContext('2d')!
  mc.imageSmoothingQuality = 'high'
  mc.drawImage(s, 0, 0, 320, 180)
  c.save()
  c.imageSmoothingQuality = 'high'
  if ('filter' in c) c.filter = `blur(${Math.round(w / 160)}px)`
  c.drawImage(m, -w * 0.03, -h * 0.03, w * 1.06, h * 1.06)
  c.restore()
  c.fillStyle = 'rgba(6,4,18,0.25)'
  c.fillRect(0, 0, w, h)
  vignette(c, w, h, 0.45)
}

const cache = new Map<string, HTMLCanvasElement>()
const srcIds = new WeakMap<object, number>()
let nextSrc = 1
const sid = (o: object) => {
  let v = srcIds.get(o)
  if (!v) srcIds.set(o, (v = nextSrc++))
  return v
}

/** Ảnh nền có sẵn (canvas, mặc định 1920×1080, có bộ nhớ đệm). "blur" cần ảnh nền gốc + mặt nạ ca sĩ. */
export function sceneCanvas(id: string, w = 1920, h = 1080,
  source?: { bg: CanvasImageSource & { width: number; height: number }; mask: CanvasImageSource } | null): HTMLCanvasElement | null {
  const def = sceneById(id)
  if (!def) return null
  if (def.needsSource && !source) return null
  const key = `${id}:${w}x${h}${def.needsSource && source ? `:${sid(source.bg as object)}:${sid(source.mask as object)}` : ''}`
  const hit = cache.get(key)
  if (hit) return hit
  const cv = document.createElement('canvas')
  cv.width = w
  cv.height = h
  const c = cv.getContext('2d')
  if (!c) return null
  if (def.needsSource && source) drawBlurred(c, w, h, source.bg, source.mask)
  else drawScene(id, c, w, h)
  if (cache.size > 40) cache.clear()
  cache.set(key, cv)
  return cv
}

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
  { id: 'tim-san-khau', label: 'Sân khấu tím + piano' },
  { id: 'tim-xanh', label: 'Hòa nhạc tím xanh' },
  { id: 'phong-tra', label: 'Phòng trà nến' },
  { id: 'hoa-tim', label: 'Hoa tím' },
  { id: 'tim-bokeh', label: 'Tím lung linh' },
  { id: 'xanh-dem', label: 'Xanh đêm' },
  { id: 'vang-champagne', label: 'Vàng champagne' },
  { id: 'san-khau', label: 'Sân khấu đèn rọi' },
  { id: 'khoi-tim', label: 'Khói sương tím' },
  { id: 'hoa-roi', label: 'Hoa rơi' },
  { id: 'dem-trang', label: 'Đêm trăng' },
  { id: 'mua-dem', label: 'Mưa đêm phố' },
  { id: 'tet-do', label: 'Tết đỏ hoa đào' },
  { id: 'hoa-dao', label: 'Sân khấu hoa đào' },
  { id: 'hoa-mai', label: 'Xuân hoa mai' },
  { id: 'noel', label: 'Đêm Noel' },
  { id: 'thanh-duong', label: 'Thánh đường nến' },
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

const hasFilter = () => typeof CanvasRenderingContext2D !== 'undefined' && 'filter' in CanvasRenderingContext2D.prototype

/** Vẽ vào lớp riêng rồi phủ lên (làm mờ theo độ sâu, cách trộn tùy chọn) — giống ảnh chụp sân khấu khẩu độ lớn. */
function layer(c: C, w: number, h: number, blur: number, op: GlobalCompositeOperation, draw: (l: C) => void, alpha = 1) {
  const cv = document.createElement('canvas')
  cv.width = w
  cv.height = h
  const l = cv.getContext('2d')
  if (!l) return
  draw(l)
  c.save()
  c.globalCompositeOperation = op
  c.globalAlpha = alpha
  if (blur > 0.3 && hasFilter()) c.filter = `blur(${blur.toFixed(1)}px)`
  c.drawImage(cv, 0, 0)
  c.restore()
}

interface BokehOpt { rMin: number; rMax: number; yMin?: number; yMax?: number; xMin?: number; xMax?: number; a?: number; ring?: number }
/** Đốm bokeh: đĩa phẳng sáng đều, viền sáng hơn một chút (như ống kính thật), cộng sáng. */
function bokehDisks(l: C, w: number, h: number, seed: number, n: number, colors: string[], o: BokehOpt) {
  const r = rng(seed)
  l.globalCompositeOperation = 'lighter'
  for (let i = 0; i < n; i++) {
    const rad = (o.rMin + (o.rMax - o.rMin) * r() ** 1.8) * w
    const x = ((o.xMin ?? -0.02) + ((o.xMax ?? 1.02) - (o.xMin ?? -0.02)) * r()) * w
    const y = ((o.yMin ?? 0) + ((o.yMax ?? 1) - (o.yMin ?? 0)) * r()) * h
    const col = colors[Math.floor(r() * colors.length)]
    l.globalAlpha = (o.a ?? 0.4) * (0.3 + 0.7 * r())
    const g = l.createRadialGradient(x, y, 0, x, y, rad)
    const ring = o.ring ?? 0.5
    g.addColorStop(0, col)
    g.addColorStop(0.85, col)
    g.addColorStop(1, 'rgba(0,0,0,0)')
    l.fillStyle = g
    l.beginPath()
    l.arc(x, y, rad, 0, Math.PI * 2)
    l.fill()
    if (ring > 0 && rad > w * 0.012) {
      l.globalAlpha *= ring
      l.strokeStyle = col
      l.lineWidth = Math.max(1, rad * 0.07)
      l.beginPath()
      l.arc(x, y, rad * 0.93, 0, Math.PI * 2)
      l.stroke()
    }
  }
  l.globalAlpha = 1
  l.globalCompositeOperation = 'source-over'
}

/** Bokeh ba lớp độ sâu: xa (nhỏ, dày, mờ nhẹ), giữa, gần (to, rất nhòe). */
function bokehDepth(c: C, w: number, h: number, seed: number, colors: string[], o: { yMin?: number; yMax?: number; a?: number; n?: number; xMin?: number; xMax?: number }) {
  const u = w / 1920, n = o.n ?? 1, a = o.a ?? 1
  const base = { yMin: o.yMin, yMax: o.yMax, xMin: o.xMin, xMax: o.xMax }
  layer(c, w, h, 0.8 * u, 'lighter', (l) => bokehDisks(l, w, h, seed, Math.round(110 * n), colors, { ...base, rMin: 0.0018, rMax: 0.007, a: 0.75 * a, ring: 0 }))
  layer(c, w, h, 2 * u, 'lighter', (l) => bokehDisks(l, w, h, seed + 1, Math.round(26 * n), colors, { ...base, rMin: 0.009, rMax: 0.024, a: 0.3 * a, ring: 0.7 }))
  layer(c, w, h, 6 * u, 'lighter', (l) => bokehDisks(l, w, h, seed + 2, Math.round(7 * n), colors, { ...base, rMin: 0.03, rMax: 0.06, a: 0.14 * a, ring: 0.6 }))
}

/** Chùm đèn rọi qua khói: lõi hẹp sáng + quầng rộng mờ, nhạt dần theo chiều dài. */
function beam(c: C, x: number, y: number, angle: number, spread: number, len: number, col: string, a: number) {
  c.save()
  c.globalCompositeOperation = 'lighter'
  c.translate(x, y)
  c.rotate(angle)
  for (const [k, aa] of [[1.6, a * 0.55], [1, a * 0.8], [0.4, a]] as const) {
    const g = c.createLinearGradient(0, 0, 0, len)
    g.addColorStop(0, col)
    g.addColorStop(0.55, col.replace(/[\d.]+\)$/, '0.35)'))
    g.addColorStop(1, 'rgba(0,0,0,0)')
    c.globalAlpha = aa
    c.fillStyle = g
    const t = Math.tan(spread * k) * len
    c.beginPath()
    c.moveTo(-len * 0.012 * k, 0)
    c.lineTo(len * 0.012 * k, 0)
    c.lineTo(t, len)
    c.lineTo(-t, len)
    c.closePath()
    c.fill()
  }
  c.restore()
}

/** Đèn trên giàn: lõi trắng + quầng màu + tia sao 4 cánh. */
function lamp(c: C, x: number, y: number, r: number, col: string, flare = 1) {
  glow(c, x, y, r * 7, col, 0.55)
  glow(c, x, y, r * 2.2, 'rgba(255,255,255,0.95)', 0.9)
  if (flare > 0) {
    c.save()
    c.globalCompositeOperation = 'lighter'
    c.globalAlpha = 0.55 * flare
    for (const [rx, ry] of [[r * 9, r * 0.22], [r * 0.22, r * 6]]) {
      const g = c.createRadialGradient(x, y, 0, x, y, Math.max(rx, ry))
      g.addColorStop(0, 'rgba(255,255,255,0.9)')
      g.addColorStop(1, 'rgba(255,255,255,0)')
      c.fillStyle = g
      c.beginPath()
      c.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2)
      c.fill()
    }
    c.restore()
  }
}

/** Giàn đèn sân khấu phía trên + chùm rọi xuống qua khói. */
function rig(c: C, w: number, h: number, seed: number, n: number, cols: string[], beamA: number, y = 0.06) {
  const r = rng(seed), u = w / 1920
  layer(c, w, h, 16 * u, 'lighter', (l) => {
    for (let i = 0; i < n; i++) {
      const x = w * (0.06 + (0.88 * (i + 0.5)) / n) + (r() - 0.5) * w * 0.03
      const ang = (x / w - 0.5) * -0.55 + (r() - 0.5) * 0.25
      beam(l, x, h * y, ang, 0.07 + r() * 0.04, h * (1.05 + r() * 0.3), cols[i % cols.length], beamA * (0.6 + 0.4 * r()))
    }
  })
  const r2 = rng(seed)
  for (let i = 0; i < n; i++) {
    const x = w * (0.06 + (0.88 * (i + 0.5)) / n) + (r2() - 0.5) * w * 0.03
    r2(); r2(); r2()
    lamp(c, x, h * y, 5 * u, cols[i % cols.length], 0.8)
  }
}

/** Khói / sương: nhiều đám mềm rất nhòe. */
function haze(c: C, w: number, h: number, seed: number, n: number, colors: string[], a: number, yMin = 0, yMax = 1) {
  const r = rng(seed), u = w / 1920
  layer(c, w, h, 30 * u, 'screen', (l) => {
    for (let i = 0; i < n; i++) {
      const x = r() * w, y = (yMin + (yMax - yMin) * r()) * h, rx = (0.1 + r() * 0.25) * w, ry = rx * (0.25 + r() * 0.35)
      l.save()
      l.translate(x, y)
      l.scale(1, ry / rx)
      glow(l, 0, 0, rx, colors[i % colors.length], a * (0.4 + 0.6 * r()))
      l.restore()
    }
  })
}

function vignette(c: C, w: number, h: number, a: number) {
  const g = c.createRadialGradient(w / 2, h * 0.45, h * 0.3, w / 2, h * 0.5, w * 0.72)
  g.addColorStop(0, 'rgba(0,0,0,0)')
  g.addColorStop(1, `rgba(0,0,0,${a})`)
  c.fillStyle = g
  c.fillRect(0, 0, w, h)
}

/** Sàn bóng: phản chiếu mờ phần cảnh phía trên, tối dần xuống dưới; mép sàn hòa vào cảnh (không có đường kẻ cứng). */
function glossyFloor(c: C, w: number, h: number, y0: number, _tint: string) {
  const u = w / 1920, fy = h * y0, feather = h * 0.06
  const cv = document.createElement('canvas')
  cv.width = w
  cv.height = h
  const l = cv.getContext('2d')
  if (!l) return
  l.save()
  l.translate(0, 2 * fy)
  l.scale(1, -1)
  if (hasFilter()) l.filter = `blur(${(8 * u).toFixed(1)}px)`
  l.drawImage(c.canvas, 0, 0)
  l.restore()
  // chỉ giữ phần dưới mép sàn, mép mềm
  l.globalCompositeOperation = 'destination-in'
  const m = l.createLinearGradient(0, fy - feather, 0, h)
  m.addColorStop(0, 'rgba(0,0,0,0)')
  m.addColorStop(feather / (h - fy + feather), 'rgba(0,0,0,0.5)')
  m.addColorStop(1, 'rgba(0,0,0,0.15)')
  l.fillStyle = m
  l.fillRect(0, 0, w, h)
  c.drawImage(cv, 0, 0)
  const g = c.createLinearGradient(0, fy - feather, 0, h)
  g.addColorStop(0, 'rgba(0,0,0,0)')
  g.addColorStop(1, 'rgba(0,0,0,0.6)')
  c.fillStyle = g
  c.fillRect(0, fy - feather, w, h - fy + feather)
}

/** Đàn piano cánh (nhìn nghiêng, nắp mở) — bóng tối có viền sáng, sẽ được làm nhòe như ở xa. */
function piano(l: C, x: number, y: number, s: number, rim: string, flip = false) {
  l.save()
  l.translate(x, y)
  l.scale(flip ? -s : s, s)
  l.fillStyle = 'rgba(4,3,10,0.92)'
  l.strokeStyle = rim
  l.lineWidth = 3
  // thân
  l.beginPath()
  l.moveTo(-200, 0)
  l.lineTo(150, 0)
  l.bezierCurveTo(230, 0, 260, -20, 260, -45)
  l.lineTo(260, -70)
  l.lineTo(-200, -70)
  l.closePath()
  l.fill()
  l.stroke()
  // nắp mở
  l.beginPath()
  l.moveTo(-180, -70)
  l.lineTo(230, -260)
  l.lineTo(250, -250)
  l.lineTo(-150, -70)
  l.closePath()
  l.fill()
  l.stroke()
  // chân
  for (const lx of [-180, 60, 230]) {
    l.fillRect(lx, 0, 16, 120)
    l.strokeRect(lx, 0, 16, 120)
  }
  // giá nhạc + phím
  l.fillRect(-215, -40, 30, 40)
  l.globalAlpha = 0.6
  l.fillStyle = rim
  l.fillRect(-212, -36, 24, 4)
  l.restore()
}

/** Bộ trống (bóng mờ có ánh kim loại ở chũm chọe). */
function drums(l: C, x: number, y: number, s: number, rim: string) {
  l.save()
  l.translate(x, y)
  l.scale(s, s)
  l.fillStyle = 'rgba(5,4,12,0.92)'
  l.strokeStyle = rim
  l.lineWidth = 3
  const drum = (cx: number, cy: number, rx: number, ry: number, hh: number) => {
    l.beginPath()
    l.ellipse(cx, cy + hh, rx, ry, 0, 0, Math.PI)
    l.lineTo(cx - rx, cy)
    l.ellipse(cx, cy, rx, ry, 0, Math.PI, 0, true)
    l.closePath()
    l.fill()
    l.stroke()
    l.beginPath()
    l.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2)
    l.stroke()
  }
  drum(0, -40, 110, 110, 0)
  drum(-150, -120, 60, 18, 50)
  drum(150, -120, 60, 18, 50)
  drum(-230, -40, 70, 20, 70)
  for (const [cx, cy, rx] of [[-260, -230, 90], [250, -250, 100], [60, -280, 70]]) {
    l.beginPath()
    l.moveTo(cx, cy)
    l.lineTo(cx, 60)
    l.stroke()
    l.beginPath()
    l.ellipse(cx, cy, rx, 10, -0.08, 0, Math.PI * 2)
    l.fill()
    l.stroke()
  }
  l.restore()
}

/** Nến trên bàn phòng trà: thân nến + ngọn lửa + quầng ấm; xa thì nhỏ, mờ. */
function candles(c: C, w: number, h: number, seed: number, n: number, yMin: number, yMax: number, blur: number) {
  const r = rng(seed), u = w / 1920
  layer(c, w, h, blur * u, 'source-over', (l) => {
    for (let i = 0; i < n; i++) {
      const y = (yMin + (yMax - yMin) * r()) * h
      const depth = (y / h - yMin) / Math.max(0.01, yMax - yMin) // 0 xa → 1 gần
      const s = (0.5 + depth * 1.4) * u
      const x = r() * w
      const ch = (18 + r() * 22) * s, cw = 9 * s
      // cốc thủy tinh đựng nến: hắt sáng cam
      const g = l.createLinearGradient(0, y - ch, 0, y)
      g.addColorStop(0, 'rgba(255,190,110,0.55)')
      g.addColorStop(1, 'rgba(120,60,20,0.35)')
      l.fillStyle = g
      l.fillRect(x - cw * 1.4, y - ch, 2.8 * cw, ch)
      glow(l, x, y - ch * 0.6, 150 * s, 'rgba(255,150,60,0.35)')
      glow(l, x, y - ch - 6 * s, 40 * s, 'rgba(255,200,120,0.7)')
      glow(l, x, y - ch - 6 * s, 12 * s, 'rgba(255,240,200,1)')
      l.fillStyle = 'rgba(255,250,225,1)'
      l.beginPath()
      l.ellipse(x, y - ch - 6 * s, 3 * s, 7 * s, 0, 0, Math.PI * 2)
      l.fill()
    }
  })
}

/** Cụm hoa tiền cảnh (cẩm tú cầu / tử đằng) rất nhòe ở góc khung. */
function flowers(c: C, w: number, h: number, seed: number, cx: number, cy: number, spread: number, n: number, colors: string[], blur: number) {
  const r = rng(seed), u = w / 1920
  layer(c, w, h, blur * u, 'source-over', (l) => {
    for (let i = 0; i < n; i++) {
      const a = r() * Math.PI * 2, d = spread * w * Math.sqrt(r())
      const x = cx * w + Math.cos(a) * d, y = cy * h + Math.sin(a) * d * 0.7
      const s = (22 + r() * 26) * u * (1 + spread * 2)
      const col = colors[Math.floor(r() * colors.length)]
      l.save()
      l.translate(x, y)
      l.rotate(r() * Math.PI)
      l.globalAlpha = 0.55 + r() * 0.45
      for (let p = 0; p < 5; p++) {
        l.rotate((Math.PI * 2) / 5)
        const g = l.createRadialGradient(0, -s * 0.6, 0, 0, -s * 0.6, s * 0.75)
        g.addColorStop(0, 'rgba(255,240,255,0.95)')
        g.addColorStop(0.35, col)
        g.addColorStop(1, col.replace(/[\d.]+\)$/, '0.35)'))
        l.fillStyle = g
        l.beginPath()
        l.ellipse(0, -s * 0.6, s * 0.42, s * 0.62, 0, 0, Math.PI * 2)
        l.fill()
      }
      l.fillStyle = 'rgba(255,245,200,0.9)'
      l.beginPath()
      l.arc(0, 0, s * 0.14, 0, Math.PI * 2)
      l.fill()
      l.restore()
    }
  })
}

/** Hạt lấp lánh nhỏ, vài hạt có tia sao. */
function sparkles(c: C, w: number, h: number, seed: number, n: number, col: string, yMin = 0, yMax = 1) {
  const r = rng(seed), u = w / 1920
  c.save()
  c.globalCompositeOperation = 'lighter'
  for (let i = 0; i < n; i++) {
    const x = r() * w, y = (yMin + (yMax - yMin) * r()) * h, s = (0.6 + r() * 1.6) * u
    c.globalAlpha = 0.3 + r() * 0.7
    c.fillStyle = r() < 0.5 ? '#fff' : col
    c.beginPath()
    c.arc(x, y, s, 0, Math.PI * 2)
    c.fill()
    if (r() < 0.06) lamp(c, x, y, 1.6 * u, col, 0.6)
  }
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

function petals(c: C, w: number, h: number, seed: number, n: number) {
  const r = rng(seed), u = w / 1920
  for (const [blur, part] of [[0, 0.6], [5, 0.4]] as const) {
    layer(c, w, h, blur * u, 'source-over', (l) => {
      for (let i = 0; i < n * part; i++) {
        const x = r() * w, y = r() * h, s = (0.005 + r() * 0.01) * w * (blur ? 2.2 : 1)
        l.save()
        l.translate(x, y)
        l.rotate(r() * Math.PI * 2)
        l.globalAlpha = blur ? 0.5 : 0.55 + r() * 0.4
        const g = l.createLinearGradient(-s, 0, s, 0)
        g.addColorStop(0, '#ffe3ef')
        g.addColorStop(1, '#ee86b3')
        l.fillStyle = g
        l.beginPath()
        l.moveTo(-s, 0)
        l.quadraticCurveTo(0, -s * 0.8, s, 0)
        l.quadraticCurveTo(0, s * 0.8, -s, 0)
        l.fill()
        l.restore()
      }
    })
  }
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

/** Hạt nhiễu phim rất nhẹ — đỡ "phẳng" như ảnh vẽ máy. */
function grain(c: C, w: number, h: number, seed: number, a: number) {
  const t = document.createElement('canvas')
  t.width = t.height = 128
  const tc = t.getContext('2d')
  if (!tc) return
  const im = tc.createImageData(128, 128)
  const r = rng(seed)
  for (let i = 0; i < im.data.length; i += 4) {
    const v = 128 + (r() - 0.5) * 255
    im.data[i] = im.data[i + 1] = im.data[i + 2] = v
    im.data[i + 3] = 255
  }
  tc.putImageData(im, 0, 0)
  const pat = c.createPattern(t, 'repeat')
  if (!pat) return
  c.save()
  c.globalCompositeOperation = 'overlay'
  c.globalAlpha = a
  c.fillStyle = pat
  c.fillRect(0, 0, w, h)
  c.restore()
}

/** Cành hoa đào / mai tiền cảnh mọc từ mép khung: cành nâu thuôn dần, nhánh con, hoa 5 cánh + nụ. */
function blossomBranch(c: C, w: number, h: number, seed: number, x0: number, y0: number, angle: number, len: number,
  petal: [string, string, string], blur: number, scale = 1) {
  const r = rng(seed), u = w / 1920
  layer(c, w, h, blur * u, 'source-over', (l) => {
    const blooms: [number, number, number][] = []
    const grow = (x: number, y: number, a: number, L: number, width: number, depth: number) => {
      const steps = 7
      let px = x, py = y, pa = a
      l.strokeStyle = '#2a140c'
      l.lineCap = 'round'
      for (let i = 0; i < steps; i++) {
        pa += (r() - 0.5) * 0.32
        const nx = px + Math.cos(pa) * (L / steps), ny = py + Math.sin(pa) * (L / steps)
        l.lineWidth = Math.max(1.2 * u, width * (1 - i / steps))
        l.beginPath()
        l.moveTo(px, py)
        l.quadraticCurveTo((px + nx) / 2 + (r() - 0.5) * L * 0.05, (py + ny) / 2 + (r() - 0.5) * L * 0.05, nx, ny)
        l.stroke()
        // chùm 2–4 hoa quanh mắt cành
        if (i > 1 && r() < 0.85) for (let b = 0, nb = 1 + Math.floor(r() * 2.4); b < nb; b++)
          blooms.push([nx + (r() - 0.5) * 70 * u * scale, ny + (r() - 0.5) * 56 * u * scale, 0.55 + r() * 0.55])
        if (depth > 0 && i > 0 && i < steps - 1 && r() < 0.45) grow(nx, ny, pa + (r() < 0.5 ? -1 : 1) * (0.5 + r() * 0.6), L * (0.35 + r() * 0.25), width * 0.55, depth - 1)
        px = nx; py = ny
      }
      blooms.push([px, py, 0.7 + r() * 0.5])
    }
    grow(x0 * w, y0 * h, angle, len * w, 16 * u * scale, 2)
    // ánh hồng lan quanh chùm hoa
    for (const [x, y] of blooms) if (r() < 0.3) glow(l, x, y, 70 * u * scale, petal[1].replace(/[\d.]+\)$/, '0.18)'))
    for (const [x, y, k] of blooms) {
      const sz = (24 + r() * 14) * u * scale * k
      if (r() < 0.22) {
        // nụ
        l.fillStyle = petal[2]
        l.beginPath()
        l.ellipse(x, y, sz * 0.28, sz * 0.38, r() * Math.PI, 0, Math.PI * 2)
        l.fill()
        continue
      }
      l.save()
      l.translate(x, y)
      l.rotate(r() * Math.PI)
      for (let p = 0; p < 5; p++) {
        l.rotate((Math.PI * 2) / 5)
        const g = l.createRadialGradient(0, -sz * 0.1, 0, 0, -sz * 0.45, sz * 0.6)
        g.addColorStop(0, petal[0])
        g.addColorStop(0.55, petal[1])
        g.addColorStop(1, petal[2])
        l.fillStyle = g
        l.beginPath()
        l.moveTo(0, 0)
        l.bezierCurveTo(-sz * 0.42, -sz * 0.2, -sz * 0.36, -sz * 0.8, 0, -sz * 0.68)
        l.bezierCurveTo(sz * 0.36, -sz * 0.8, sz * 0.42, -sz * 0.2, 0, 0)
        l.fill()
      }
      // nhụy
      l.strokeStyle = 'rgba(150,30,60,0.8)'
      l.lineWidth = Math.max(0.8, sz * 0.03)
      for (let q = 0; q < 8; q++) {
        const a = (q / 8) * Math.PI * 2
        l.beginPath()
        l.moveTo(0, 0)
        l.lineTo(Math.cos(a) * sz * 0.22, Math.sin(a) * sz * 0.22)
        l.stroke()
      }
      l.fillStyle = 'rgba(255,225,140,0.95)'
      l.beginPath()
      l.arc(0, 0, sz * 0.08, 0, Math.PI * 2)
      l.fill()
      l.restore()
    }
  })
}
const PEACH: [string, string, string] = ['rgba(255,246,250,1)', 'rgba(255,170,205,1)', 'rgba(232,82,140,1)']
const APRICOT: [string, string, string] = ['rgba(255,252,220,1)', 'rgba(255,214,70,1)', 'rgba(235,150,20,1)']

/** Đèn lồng đỏ Tết treo trên cao: thân bầu dục, nan vàng, chóp + tua, quầng sáng đỏ cam. */
function lanterns(c: C, w: number, h: number, seed: number, spots: [number, number, number][], blur: number) {
  const r = rng(seed), u = w / 1920
  layer(c, w, h, blur * u, 'source-over', (l) => {
    for (const [xf, yf, k] of spots) {
      const x = xf * w, y = yf * h, rx = 46 * u * k, ry = 40 * u * k
      l.strokeStyle = 'rgba(120,60,20,0.8)'
      l.lineWidth = 2 * u
      l.beginPath()
      l.moveTo(x, 0)
      l.lineTo(x, y - ry)
      l.stroke()
      glow(l, x, y, rx * 4, 'rgba(255,70,30,0.35)')
      const g = l.createRadialGradient(x - rx * 0.2, y - ry * 0.2, 0, x, y, rx * 1.1)
      g.addColorStop(0, 'rgba(255,190,90,1)')
      g.addColorStop(0.35, 'rgba(240,50,30,1)')
      g.addColorStop(1, 'rgba(120,6,10,1)')
      l.fillStyle = g
      l.beginPath()
      l.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2)
      l.fill()
      l.strokeStyle = 'rgba(255,200,90,0.55)'
      l.lineWidth = 1.6 * u * k
      for (const f of [-0.6, -0.25, 0.25, 0.6]) {
        l.beginPath()
        l.ellipse(x, y, rx * Math.abs(f), ry, 0, 0, Math.PI * 2)
        l.stroke()
      }
      l.fillStyle = 'rgba(230,170,60,1)'
      l.fillRect(x - rx * 0.45, y - ry - 8 * u * k, rx * 0.9, 9 * u * k)
      l.fillRect(x - rx * 0.45, y + ry - 1, rx * 0.9, 9 * u * k)
      l.strokeStyle = 'rgba(220,40,30,0.9)'
      l.lineWidth = 1.2 * u
      for (let t = 0; t < 9; t++) {
        const tx = x - rx * 0.3 + (t / 8) * rx * 0.6
        l.beginPath()
        l.moveTo(tx, y + ry + 8 * u * k)
        l.lineTo(tx + (r() - 0.5) * 4 * u, y + ry + (40 + r() * 14) * u * k)
        l.stroke()
      }
    }
  })
}

/** Pháo hoa nhòe xa: tia tỏa tròn, đầu tia sáng. */
function fireworks(c: C, w: number, h: number, seed: number, spots: [number, number, number, string][]) {
  const r = rng(seed), u = w / 1920
  layer(c, w, h, 2.5 * u, 'lighter', (l) => {
    for (const [xf, yf, rad, col] of spots) {
      const x = xf * w, y = yf * h, R = rad * w
      glow(l, x, y, R * 1.2, col.replace(/[\d.]+\)$/, '0.18)'))
      for (let i = 0; i < 70; i++) {
        const a = r() * Math.PI * 2, d = R * (0.55 + r() * 0.45)
        l.strokeStyle = col
        l.globalAlpha = 0.25 + r() * 0.5
        l.lineWidth = (1 + r() * 1.5) * u
        l.beginPath()
        l.moveTo(x + Math.cos(a) * d * 0.3, y + Math.sin(a) * d * 0.3)
        l.lineTo(x + Math.cos(a) * d, y + Math.sin(a) * d)
        l.stroke()
        l.fillStyle = '#fff'
        l.beginPath()
        l.arc(x + Math.cos(a) * d, y + Math.sin(a) * d, 1.6 * u, 0, Math.PI * 2)
        l.fill()
      }
      l.globalAlpha = 1
    }
  })
}

/** Cây thông Noel nhòe ở xa: tán xanh sẫm nhiều tầng, đèn vàng, quả châu đỏ, ngôi sao trên ngọn. */
function xmasTree(c: C, w: number, h: number, seed: number, xf: number, base: number, height: number, blur: number) {
  const r = rng(seed), u = w / 1920
  const x = xf * w, yb = base * h, H = height * h, top = yb - H
  layer(c, w, h, blur * u, 'source-over', (l) => {
    glow(l, x, yb - H * 0.45, H * 0.75, 'rgba(255,190,110,0.22)')
    for (let t = 0; t < 5; t++) {
      const y0 = top + (H * t) / 5.6, y1 = top + (H * (t + 1.6)) / 5.6, half = H * (0.12 + t * 0.075)
      const g = l.createLinearGradient(x - half, 0, x + half, 0)
      g.addColorStop(0, '#062014')
      g.addColorStop(0.5, '#0f3a24')
      g.addColorStop(1, '#05180f')
      l.fillStyle = g
      l.beginPath()
      l.moveTo(x, y0)
      l.quadraticCurveTo(x + half * 0.5, y1 - (y1 - y0) * 0.3, x + half, y1)
      l.quadraticCurveTo(x, y1 - (y1 - y0) * 0.12, x - half, y1)
      l.quadraticCurveTo(x - half * 0.5, y1 - (y1 - y0) * 0.3, x, y0)
      l.fill()
    }
    for (let i = 0; i < 110; i++) {
      const fy = r(), y = top + H * (0.08 + fy * 0.9), half = H * (0.05 + fy * 0.42)
      const px = x + (r() * 2 - 1) * half * 0.92
      if (r() < 0.22) {
        l.fillStyle = r() < 0.5 ? 'rgba(200,20,40,1)' : 'rgba(230,180,80,1)'
        l.beginPath()
        l.arc(px, y, (5 + r() * 5) * u, 0, Math.PI * 2)
        l.fill()
      } else {
        glow(l, px, y, 14 * u, 'rgba(255,210,130,0.9)')
        glow(l, px, y, 4 * u, 'rgba(255,255,230,1)')
      }
    }
  })
  lamp(c, x, top - 6 * u, 9 * u, 'rgba(255,220,140,1)', 1.2)
}

/** Tuyết rơi: hạt nhỏ sắc nét + hạt to nhòe gần ống kính. */
function snow(c: C, w: number, h: number, seed: number, n: number) {
  const r = rng(seed), u = w / 1920
  for (const [blur, part, big] of [[0, 0.7, 1], [4, 0.3, 3]] as const) {
    layer(c, w, h, blur * u, 'lighter', (l) => {
      for (let i = 0; i < n * part; i++) {
        l.globalAlpha = 0.35 + r() * 0.6
        l.fillStyle = '#ffffff'
        l.beginPath()
        l.arc(r() * w, r() * h, (0.8 + r() * 2.2) * u * big, 0, Math.PI * 2)
        l.fill()
      }
    })
  }
}

/** Ô kính màu nhà thờ (vòm nhọn) phát sáng nhòe. */
function stainedGlass(c: C, w: number, h: number, seed: number, xf: number, yf: number, wf: number, hf: number, blur: number) {
  const r = rng(seed), u = w / 1920
  const x = xf * w, y = yf * h, ww = wf * w, hh = hf * h
  layer(c, w, h, blur * u, 'lighter', (l) => {
    glow(l, x + ww / 2, y + hh / 2, hh * 0.9, 'rgba(90,120,255,0.25)')
    l.save()
    l.beginPath()
    l.moveTo(x, y + hh)
    l.lineTo(x, y + ww * 0.6)
    l.quadraticCurveTo(x, y, x + ww / 2, y - ww * 0.1)
    l.quadraticCurveTo(x + ww, y, x + ww, y + ww * 0.6)
    l.lineTo(x + ww, y + hh)
    l.closePath()
    l.clip()
    const cols = ['rgba(70,110,255,0.9)', 'rgba(160,80,230,0.85)', 'rgba(255,190,90,0.8)', 'rgba(220,60,90,0.75)', 'rgba(90,200,220,0.75)']
    const cw = ww / 4, chh = hh / 7
    for (let i = 0; i < 4; i++) for (let j = -1; j < 7; j++) {
      l.fillStyle = cols[Math.floor(r() * cols.length)]
      l.fillRect(x + i * cw + 2 * u, y + j * chh + 2 * u, cw - 4 * u, chh - 4 * u)
    }
    // thánh giá sáng giữa ô
    l.fillStyle = 'rgba(255,240,200,0.95)'
    l.fillRect(x + ww / 2 - 5 * u, y + hh * 0.2, 10 * u, hh * 0.42)
    l.fillRect(x + ww / 2 - ww * 0.2, y + hh * 0.32, ww * 0.4, 10 * u)
    l.restore()
  }, 0.7)
}

const PURPLE = ['rgba(200,140,255,1)', 'rgba(255,150,230,1)', 'rgba(150,120,255,1)', 'rgba(235,200,255,1)']
const BLUE = ['rgba(110,170,255,1)', 'rgba(170,210,255,1)', 'rgba(80,120,240,1)', 'rgba(200,225,255,1)']
const GOLD = ['rgba(255,190,100,1)', 'rgba(255,220,150,1)', 'rgba(240,150,70,1)', 'rgba(255,235,190,1)']

/** Vẽ một nền có sẵn lên ctx kích thước w×h. Phong cách theo ảnh bìa kênh: sân khấu / phòng trà chụp khẩu độ lớn
 *  (đèn, bokeh nhiều lớp độ sâu, khói, nhạc cụ nhòe ở xa, hoa tiền cảnh), ánh tím / xanh đêm / vàng nến. */
export function drawScene(id: string, c: C, w: number, h: number) {
  const u = w / 1920
  c.save()
  c.globalCompositeOperation = 'source-over'
  switch (id) {
    case 'tim-san-khau': // giống "Sang Ngang", "Tình ca xưa": sân khấu tím, giàn đèn, piano nhòe, hoa tím góc dưới
      vgrad(c, w, h, [[0, '#0b0420'], [0.5, '#2b0f5a'], [1, '#12062a']])
      glow(c, w * 0.5, h * 0.55, w * 0.6, 'rgba(140,60,230,0.55)')
      glow(c, w * 0.15, h * 0.75, w * 0.35, 'rgba(230,80,200,0.3)')
      rig(c, w, h, 101, 7, ['rgba(210,170,255,1)', 'rgba(255,255,255,1)', 'rgba(170,150,255,1)'], 0.13)
      haze(c, w, h, 103, 14, ['rgba(150,90,240,1)', 'rgba(220,110,230,1)'], 0.16, 0.35, 0.95)
      layer(c, w, h, 14 * u, 'source-over', (l) => piano(l, w * 0.72, h * 0.8, 1.5 * u, 'rgba(220,180,255,0.7)'), 0.85)
      bokehDepth(c, w, h, 107, PURPLE, { yMin: 0.15, yMax: 0.9 })
      glossyFloor(c, w, h, 0.86, '#0d0520')
      flowers(c, w, h, 109, 0.96, 0.98, 0.1, 26, ['rgba(190,120,255,0.95)', 'rgba(150,100,240,0.95)', 'rgba(230,170,255,0.95)'], 12)
      flowers(c, w, h, 111, 0.03, 1.02, 0.08, 18, ['rgba(190,120,255,0.95)', 'rgba(230,170,255,0.95)'], 18)
      sparkles(c, w, h, 113, 90, 'rgba(220,180,255,1)')
      vignette(c, w, h, 0.55)
      grain(c, w, h, 115, 0.06)
      break
    case 'tim-xanh': // giống "Giọt nước mắt ngà": hòa nhạc tím–xanh, bộ trống nhòe, đèn rọi xanh
      vgrad(c, w, h, [[0, '#050722'], [0.55, '#1c1656'], [1, '#0b0a26']])
      glow(c, w * 0.62, h * 0.45, w * 0.55, 'rgba(90,90,255,0.5)')
      glow(c, w * 0.2, h * 0.6, w * 0.4, 'rgba(170,80,230,0.4)')
      rig(c, w, h, 121, 6, ['rgba(140,180,255,1)', 'rgba(255,255,255,1)', 'rgba(190,150,255,1)'], 0.15)
      haze(c, w, h, 123, 12, ['rgba(100,110,240,1)', 'rgba(170,100,230,1)'], 0.15, 0.3, 0.95)
      layer(c, w, h, 13 * u, 'source-over', (l) => drums(l, w * 0.6, h * 0.8, 1.25 * u, 'rgba(180,200,255,0.75)'), 0.8)
      bokehDepth(c, w, h, 127, [...BLUE.slice(0, 2), ...PURPLE.slice(0, 2)], { yMin: 0.1, yMax: 0.92 })
      glossyFloor(c, w, h, 0.87, '#07081c')
      flowers(c, w, h, 129, 0.95, 1, 0.09, 24, ['rgba(170,130,255,0.95)', 'rgba(210,180,255,0.95)'], 13)
      sparkles(c, w, h, 131, 70, 'rgba(190,200,255,1)')
      vignette(c, w, h, 0.55)
      grain(c, w, h, 133, 0.06)
      break
    case 'tim-bokeh':
      vgrad(c, w, h, [[0, '#120726'], [0.55, '#2c1052'], [1, '#150727']])
      glow(c, w * 0.3, h * 0.38, w * 0.55, 'rgba(150,70,230,0.5)')
      glow(c, w * 0.82, h * 0.25, w * 0.4, 'rgba(230,90,200,0.32)')
      haze(c, w, h, 141, 10, ['rgba(160,90,240,1)', 'rgba(230,110,220,1)'], 0.12)
      bokehDepth(c, w, h, 11, PURPLE, { n: 1.4, a: 1.1 })
      sparkles(c, w, h, 143, 80, 'rgba(230,190,255,1)')
      vignette(c, w, h, 0.55)
      grain(c, w, h, 145, 0.05)
      break
    case 'xanh-dem':
      vgrad(c, w, h, [[0, '#020818'], [0.6, '#0a2252'], [1, '#03102a']])
      glow(c, w * 0.5, h * 0.9, w * 0.6, 'rgba(60,130,255,0.45)')
      rig(c, w, h, 151, 6, ['rgba(140,190,255,1)', 'rgba(255,255,255,1)'], 0.14)
      haze(c, w, h, 153, 12, ['rgba(70,120,240,1)', 'rgba(120,170,255,1)'], 0.14, 0.4, 1)
      bokehDepth(c, w, h, 23, BLUE, { yMin: 0.12, yMax: 0.95 })
      glossyFloor(c, w, h, 0.88, '#020816')
      sparkles(c, w, h, 155, 70, 'rgba(180,210,255,1)')
      vignette(c, w, h, 0.6)
      grain(c, w, h, 157, 0.05)
      break
    case 'san-khau': {
      vgrad(c, w, h, [[0, '#04020b'], [0.7, '#120a26'], [1, '#1b0f33']])
      rig(c, w, h, 161, 8, ['rgba(200,160,255,1)', 'rgba(255,255,255,1)', 'rgba(140,170,255,1)'], 0.2, 0.04)
      haze(c, w, h, 163, 16, ['rgba(140,110,230,1)', 'rgba(90,90,190,1)'], 0.2, 0.45, 1)
      glow(c, w * 0.5, h * 1.02, w * 0.55, 'rgba(170,130,255,0.45)')
      bokehDepth(c, w, h, 43, ['rgba(255,255,255,1)', 'rgba(200,170,255,1)'], { yMin: 0.05, yMax: 0.5, n: 0.6, a: 0.8 })
      glossyFloor(c, w, h, 0.84, '#0a0618')
      sparkles(c, w, h, 165, 60, 'rgba(220,200,255,1)', 0, 0.8)
      vignette(c, w, h, 0.5)
      grain(c, w, h, 167, 0.05)
      break
    }
    case 'phong-tra': // giống "Để nhớ một thời ta đã yêu": phòng trà tối, nến trên bàn, đèn dây vàng
      vgrad(c, w, h, [[0, '#0c0603'], [0.5, '#2c180a'], [1, '#120904']])
      glow(c, w * 0.3, h * 0.38, w * 0.5, 'rgba(255,160,70,0.35)')
      glow(c, w * 0.78, h * 0.3, w * 0.35, 'rgba(255,200,120,0.25)')
      haze(c, w, h, 171, 10, ['rgba(200,120,50,1)', 'rgba(255,170,90,1)'], 0.12, 0.2, 0.9)
      bokehDepth(c, w, h, 37, GOLD, { yMin: 0.05, yMax: 0.6, n: 1.2 })
      candles(c, w, h, 173, 16, 0.55, 0.7, 3)
      candles(c, w, h, 175, 6, 0.74, 0.95, 14)
      vgrad(c, w, h, [[0, 'rgba(0,0,0,0)'], [0.8, 'rgba(0,0,0,0)'], [1, 'rgba(8,4,0,0.55)']])
      sparkles(c, w, h, 177, 50, 'rgba(255,220,160,1)')
      vignette(c, w, h, 0.6)
      grain(c, w, h, 179, 0.06)
      break
    case 'vang-champagne': // vàng champagne sang trọng: bokeh vàng ấm dày, ánh kim
      vgrad(c, w, h, [[0, '#0d0804'], [0.55, '#2a1c0c'], [1, '#100a04']])
      glow(c, w * 0.55, h * 0.45, w * 0.55, 'rgba(255,190,100,0.35)')
      haze(c, w, h, 181, 10, ['rgba(220,150,70,1)', 'rgba(255,210,140,1)'], 0.13)
      bokehDepth(c, w, h, 183, GOLD, { n: 1.5, a: 1.1 })
      sparkles(c, w, h, 185, 140, 'rgba(255,225,160,1)')
      vignette(c, w, h, 0.55)
      grain(c, w, h, 187, 0.05)
      break
    case 'hoa-tim': // hoa tím tiền cảnh dày hai góc, nền tím bokeh
      vgrad(c, w, h, [[0, '#0e0620'], [0.55, '#271049'], [1, '#110624']])
      glow(c, w * 0.5, h * 0.4, w * 0.6, 'rgba(160,80,240,0.45)')
      haze(c, w, h, 191, 10, ['rgba(160,100,240,1)', 'rgba(220,120,230,1)'], 0.12)
      bokehDepth(c, w, h, 193, PURPLE, { yMin: 0, yMax: 0.8 })
      flowers(c, w, h, 195, 0.02, 0.95, 0.13, 45, ['rgba(180,110,255,0.95)', 'rgba(140,90,235,0.95)', 'rgba(225,170,255,0.95)'], 7)
      flowers(c, w, h, 197, 0.98, 0.92, 0.13, 45, ['rgba(180,110,255,0.95)', 'rgba(225,170,255,0.95)', 'rgba(255,190,240,0.95)'], 7)
      flowers(c, w, h, 199, 0.5, 1.15, 0.2, 30, ['rgba(160,100,245,0.9)', 'rgba(210,160,255,0.9)'], 20)
      sparkles(c, w, h, 201, 80, 'rgba(230,190,255,1)')
      vignette(c, w, h, 0.5)
      grain(c, w, h, 203, 0.05)
      break
    case 'dem-trang':
      vgrad(c, w, h, [[0, '#02040f'], [0.6, '#0c1838'], [1, '#132447']])
      stars(c, w, h, 53, 260, 0.75)
      glow(c, w * 0.72, h * 0.26, w * 0.32, 'rgba(180,200,255,0.5)')
      glow(c, w * 0.72, h * 0.26, w * 0.07, 'rgba(255,250,235,1)')
      c.fillStyle = '#fffaf0'
      c.beginPath()
      c.arc(w * 0.72, h * 0.26, w * 0.045, 0, Math.PI * 2)
      c.fill()
      haze(c, w, h, 59, 14, ['rgba(80,110,180,1)', 'rgba(120,140,200,1)'], 0.18, 0.65, 1.05)
      bokehDepth(c, w, h, 211, BLUE, { yMin: 0.6, yMax: 1, n: 0.5, a: 0.8 })
      vignette(c, w, h, 0.5)
      grain(c, w, h, 213, 0.05)
      break
    case 'hoa-roi':
      vgrad(c, w, h, [[0, '#260d20'], [0.6, '#441634'], [1, '#1f0818']])
      glow(c, w * 0.3, h * 0.3, w * 0.5, 'rgba(255,140,190,0.38)')
      glow(c, w * 0.8, h * 0.7, w * 0.4, 'rgba(255,190,220,0.22)')
      haze(c, w, h, 221, 10, ['rgba(240,120,180,1)', 'rgba(255,180,220,1)'], 0.1)
      bokehDepth(c, w, h, 61, ['rgba(255,170,210,1)', 'rgba(255,220,235,1)', 'rgba(255,140,190,1)'], { n: 0.9 })
      petals(c, w, h, 67, 110)
      vignette(c, w, h, 0.55)
      grain(c, w, h, 223, 0.05)
      break
    case 'mua-dem':
      vgrad(c, w, h, [[0, '#050a14'], [0.6, '#0e1a2e'], [1, '#0a1220']])
      bokehDepth(c, w, h, 71, ['rgba(255,180,90,1)', 'rgba(120,180,255,1)', 'rgba(255,110,110,1)', 'rgba(255,230,170,1)'], { yMin: 0.3, yMax: 0.95, n: 1.2 })
      rain(c, w, h, 73, 420)
      vgrad(c, w, h, [[0, 'rgba(0,0,0,0.35)'], [0.4, 'rgba(0,0,0,0)'], [1, 'rgba(0,0,0,0.25)']])
      vignette(c, w, h, 0.55)
      grain(c, w, h, 231, 0.06)
      break
    case 'khoi-tim':
      vgrad(c, w, h, [[0, '#0d0618'], [1, '#1c0d33']])
      haze(c, w, h, 83, 30, ['rgba(150,90,230,1)', 'rgba(90,70,200,1)', 'rgba(210,120,220,1)'], 0.3)
      rig(c, w, h, 241, 4, ['rgba(220,190,255,1)', 'rgba(255,255,255,1)'], 0.1)
      sparkles(c, w, h, 89, 90, 'rgba(220,190,255,1)')
      vignette(c, w, h, 0.6)
      grain(c, w, h, 243, 0.05)
      break
    case 'tet-do': // Tết: sân khấu đỏ vàng, đèn lồng, pháo hoa xa, cành đào hai góc, cánh hoa bay
      vgrad(c, w, h, [[0, '#1a0204'], [0.5, '#4a060c'], [1, '#1c0205']])
      glow(c, w * 0.5, h * 0.5, w * 0.6, 'rgba(230,40,40,0.45)')
      glow(c, w * 0.5, h * 0.25, w * 0.35, 'rgba(255,170,60,0.35)')
      fireworks(c, w, h, 251, [[0.32, 0.2, 0.07, 'rgba(255,200,90,1)'], [0.7, 0.14, 0.05, 'rgba(255,120,90,1)'], [0.55, 0.3, 0.04, 'rgba(255,220,150,1)']])
      rig(c, w, h, 253, 6, ['rgba(255,190,110,1)', 'rgba(255,255,255,1)', 'rgba(255,120,90,1)'], 0.12)
      haze(c, w, h, 255, 12, ['rgba(230,60,50,1)', 'rgba(255,150,70,1)'], 0.14, 0.3, 0.95)
      bokehDepth(c, w, h, 257, [...GOLD.slice(0, 2), 'rgba(255,90,80,1)', 'rgba(255,170,200,1)'], { yMin: 0.1, yMax: 0.9 })
      lanterns(c, w, h, 259, [[0.12, 0.13, 1.1], [0.26, 0.07, 0.8], [0.84, 0.1, 1], [0.95, 0.2, 0.75]], 6)
      glossyFloor(c, w, h, 0.86, '#1a0204')
      blossomBranch(c, w, h, 261, -0.02, 0.02, 0.55, 0.32, PEACH, 0.6)
      blossomBranch(c, w, h, 263, -0.02, 1.0, -0.45, 0.26, PEACH, 3.5, 1.2)
      blossomBranch(c, w, h, 265, 1.02, 0.95, Math.PI + 0.5, 0.2, APRICOT, 8, 1.3)
      petals(c, w, h, 267, 36)
      sparkles(c, w, h, 269, 80, 'rgba(255,215,150,1)')
      vignette(c, w, h, 0.5)
      grain(c, w, h, 271, 0.05)
      break
    case 'hoa-dao': // sân khấu xanh tím đêm, cành hoa đào hồng góc trên + góc dưới, cánh đào bay
      vgrad(c, w, h, [[0, '#04061a'], [0.55, '#17154a'], [1, '#070822']])
      glow(c, w * 0.55, h * 0.45, w * 0.55, 'rgba(90,80,230,0.45)')
      glow(c, w * 0.15, h * 0.2, w * 0.3, 'rgba(255,120,190,0.25)')
      rig(c, w, h, 281, 7, ['rgba(150,170,255,1)', 'rgba(255,255,255,1)', 'rgba(200,150,255,1)'], 0.13)
      haze(c, w, h, 283, 12, ['rgba(110,100,240,1)', 'rgba(200,110,230,1)'], 0.14, 0.3, 0.95)
      layer(c, w, h, 13 * u, 'source-over', (l) => piano(l, w * 0.3, h * 0.82, 1.3 * u, 'rgba(190,190,255,0.7)', true), 0.8)
      bokehDepth(c, w, h, 285, [...BLUE.slice(0, 2), ...PURPLE.slice(0, 2)], { yMin: 0.05, yMax: 0.9 })
      glossyFloor(c, w, h, 0.87, '#05061a')
      blossomBranch(c, w, h, 287, -0.02, 0.0, 0.45, 0.3, PEACH, 0.6)
      blossomBranch(c, w, h, 289, 1.02, 1.0, Math.PI + 0.55, 0.24, PEACH, 5, 1.25)
      petals(c, w, h, 291, 40)
      sparkles(c, w, h, 293, 80, 'rgba(210,200,255,1)')
      vignette(c, w, h, 0.55)
      grain(c, w, h, 295, 0.05)
      break
    case 'hoa-mai': // xuân vàng ấm: cành mai vàng, đèn lồng, bokeh vàng
      vgrad(c, w, h, [[0, '#120703'], [0.5, '#3a1a08'], [1, '#140803']])
      glow(c, w * 0.5, h * 0.45, w * 0.55, 'rgba(255,160,60,0.4)')
      haze(c, w, h, 301, 10, ['rgba(220,130,50,1)', 'rgba(255,190,90,1)'], 0.13, 0.2, 0.95)
      rig(c, w, h, 302, 6, ['rgba(255,200,120,1)', 'rgba(255,255,255,1)'], 0.1)
      bokehDepth(c, w, h, 303, GOLD, { n: 1.2 })
      lanterns(c, w, h, 305, [[0.9, 0.12, 1], [0.78, 0.05, 0.7]], 7)
      blossomBranch(c, w, h, 307, -0.02, 0.05, 0.5, 0.32, APRICOT, 0.6)
      blossomBranch(c, w, h, 306, -0.02, 0.3, 0.1, 0.26, APRICOT, 2)
      blossomBranch(c, w, h, 309, -0.02, 0.98, -0.5, 0.22, APRICOT, 4, 1.2)
      sparkles(c, w, h, 311, 110, 'rgba(255,225,150,1)')
      vignette(c, w, h, 0.55)
      grain(c, w, h, 313, 0.05)
      break
    case 'noel': // đêm Noel: sân khấu xanh đêm, cây thông nhòe, tuyết rơi, nến, đèn ấm
      vgrad(c, w, h, [[0, '#020617'], [0.55, '#0b1c4a'], [1, '#040a1e']])
      glow(c, w * 0.55, h * 0.5, w * 0.55, 'rgba(70,110,255,0.4)')
      stainedGlass(c, w, h, 321, 0.86, 0.08, 0.08, 0.36, 10)
      rig(c, w, h, 323, 6, ['rgba(160,190,255,1)', 'rgba(255,255,255,1)'], 0.11)
      haze(c, w, h, 325, 12, ['rgba(80,110,240,1)', 'rgba(140,170,255,1)'], 0.14, 0.35, 1)
      xmasTree(c, w, h, 327, 0.58, 0.9, 0.62, 9)
      bokehDepth(c, w, h, 329, [...GOLD.slice(0, 2), ...BLUE.slice(0, 2)], { yMin: 0.05, yMax: 0.95 })
      glossyFloor(c, w, h, 0.9, '#030818')
      candles(c, w, h, 331, 5, 0.9, 1, 10)
      snow(c, w, h, 333, 260)
      vignette(c, w, h, 0.55)
      grain(c, w, h, 335, 0.05)
      break
    case 'thanh-duong': // nhà thờ đêm: ô kính màu, nến, ánh vàng ấm
      vgrad(c, w, h, [[0, '#03040f'], [0.55, '#121533'], [1, '#06060f']])
      stainedGlass(c, w, h, 341, 0.6, 0.1, 0.1, 0.42, 14)
      stainedGlass(c, w, h, 343, 0.82, 0.14, 0.08, 0.34, 22)
      glow(c, w * 0.3, h * 0.75, w * 0.4, 'rgba(255,170,80,0.3)')
      haze(c, w, h, 345, 10, ['rgba(90,100,220,1)', 'rgba(255,170,90,1)'], 0.12, 0.3, 1)
      bokehDepth(c, w, h, 347, [...GOLD.slice(0, 2), ...BLUE.slice(0, 1)], { yMin: 0.3, yMax: 0.95, n: 0.8 })
      candles(c, w, h, 349, 12, 0.7, 0.85, 4)
      candles(c, w, h, 351, 5, 0.86, 1, 12)
      sparkles(c, w, h, 353, 60, 'rgba(255,225,170,1)')
      vignette(c, w, h, 0.6)
      grain(c, w, h, 355, 0.05)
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

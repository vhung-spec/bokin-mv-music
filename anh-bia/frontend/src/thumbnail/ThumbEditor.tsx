import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { StaticCanvas } from 'fabric'
import { ApiError } from '../api'
import { UserMenu, useAuth } from '../auth'
import { timeAgo, useToast } from '../util'
import { ACCENT_THEMES, CAPS_FONTS, DEFAULT_LOGO, FONT_PAIRS, SCRIPT_FONTS, SERIF_FONTS, THEMES, designFonts, ensureFonts, fontById, fontsLoaded } from './engine/brand'
import type { ThemeId } from './engine/brand'
import { DEFAULT_PERSON, DEFAULT_STYLE, H, TEMPLATE_LABELS, W, applyPreset, defaultDesign, parseTracks, splitTitle, titleText } from './engine/design'
import type { Design, LogoPos, Ornament, Side, TemplateId } from './engine/design'
import { bgRect, createCanvas, drawXf, exportJpeg, isSwapped, makePerson, maskBox, personMap, personXf, renderDesign, suggestSide, suggestTheme, TIMESTAMP_ZONE } from './engine/render'
import type { Assets, Box, LayoutInfo, Part, PersonMap, Src } from './engine/render'
import { sceneCanvas } from './engine/scenes'
import FontPicker from './FontPicker'
import { runChecks } from './engine/checks'
import type { Catalog, Issue } from './engine/checks'
import { History, dropHistory, historyFor, moveHistory, noteTip } from './engine/history'
import { Saver, exportKey, withRetry } from './engine/saver'
import type { SaveState } from './engine/saver'
import { loadImage, thumbApi, urlTag } from './thumbApi'
import type { SegStatus, ThumbRecord, ThumbVersion } from './thumbApi'
import TitleEditor, { splitAlbum } from './TitleEditor'
import AiSuggest from './AiSuggest'
import PersonCard from './PersonCard'
import PublishPanel from './PublishPanel'
import Slider, { pct } from './Slider'

/** Bổ sung trường còn thiếu khi mở thiết kế lưu từ bản cũ hơn. */
function migrate(d: Partial<Design>, fallback: Design): Design {
  return {
    ...fallback, ...d, v: 1,
    fields: { ...fallback.fields, ...(d.fields ?? {}) },
    style: { ...DEFAULT_STYLE, ...(d.style ?? {}) },
    offset: { ...fallback.offset, ...(d.offset ?? {}) },
    bg: { ...fallback.bg, ...(d.bg ?? {}) },
    person: { ...DEFAULT_PERSON, ...(d.person ?? {}) },
  }
}

/** Độ sáng ảnh nền (đã cắt; hoặc nền mới khi ghép ca sĩ) trong một vùng của khung 1280×720. */
function bgLuma(img: Src, d: Design, b: Box, backdrop: boolean, dim: number): number {
  const cv = document.createElement('canvas')
  cv.width = 128
  cv.height = 72
  const ctx = cv.getContext('2d', { willReadFrequently: true })
  if (!ctx) return 0
  const r = bgRect(img, backdrop ? { zoom: 1, x: 0, y: 0 } : d.bg)
  ctx.drawImage(img, r.x / 10, r.y / 10, r.w / 10, r.h / 10)
  const x = Math.max(0, Math.floor(b.x / 10)), y = Math.max(0, Math.floor(b.y / 10))
  const w = Math.min(128 - x, Math.ceil(b.w / 10)), h = Math.min(72 - y, Math.ceil(b.h / 10))
  if (w <= 0 || h <= 0) return 0
  const px = ctx.getImageData(x, y, w, h).data
  let s = 0
  for (let i = 0; i < px.length; i += 4) s += 0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2]
  return s / (px.length / 4) / 255 * (1 - d.style.shade * 0.85) * (1 - dim)
}

/** Đo thời gian (performance.measure "anhbia:<tên>") — xem ở DevTools hoặc tools/do_do_tre.cjs. */
function timed<T>(name: string, fn: () => T): T {
  const t0 = performance.now()
  try {
    return fn()
  } finally {
    try {
      performance.measure(`anhbia:${name}`, { start: t0, end: performance.now() })
    } catch {
      /* trình duyệt cũ */
    }
  }
}

/** Ảnh trong bộ nhớ trình duyệt -> tệp (lưu bản riêng khi ảnh trên máy chủ đã bị người khác thay). */
function imgBlob(img: CanvasImageSource & { width: number; height: number }, type: 'image/jpeg' | 'image/png'): Promise<Blob> {
  const cv = document.createElement('canvas')
  cv.width = img.width
  cv.height = img.height
  cv.getContext('2d')!.drawImage(img, 0, 0)
  return new Promise((res, rej) => cv.toBlob((b) => (b ? res(b) : rej(new Error('Không chép được ảnh từ bộ nhớ'))), type, 0.95))
}

const MODE_LABEL = { text: 'khối chữ', bg: 'ảnh gốc', person: 'ca sĩ' } as const

/** Tên phần chữ đang chọn để kéo riêng (khóa: engine/render.ts, d.moves). */
export function partLabel(key: string, template: TemplateId, kickerBelow = false): string {
  const t = key.match(/^title-(\d+)$/)
  if (t) return `${template === 'album' ? 'Tên album' : 'Tên bài'} – dòng ${+t[1] + 1}`
  const names: Record<string, string> = {
    kicker: template === 'mv' && !kickerBelow ? 'Dòng nhỏ phía trên' : 'Dòng nhỏ phía dưới', tagline: 'Khẩu hiệu', swash: 'Nét lượn', ornament: 'Họa tiết', singer: 'Tên ca sĩ',
    credit: 'Sáng tác', label: 'Chữ "Album"', subtitle: 'Dòng phụ', tracks: 'Danh sách bài',
  }
  return names[key] ?? key
}

/** Phần chữ dưới điểm (x, y) của khung 1280×720: khung nhỏ nhất chứa điểm (nới 8 px cho dễ bấm dòng mảnh). */
export function hitPart(parts: Part[], x: number, y: number): string | null {
  const pad = 8
  const hit = parts.filter((p) => x >= p.box.x - pad && x <= p.box.x + p.box.w + pad && y >= p.box.y - pad && y <= p.box.y + p.box.h + pad)
  hit.sort((a, b) => a.box.w * a.box.h - b.box.w * b.box.h)
  return hit[0]?.key ?? null
}

const hasMoves = (d: Design) => Object.values(d.moves ?? {}).some((m) => m.x || m.y)
type Tab = 'content' | 'layout' | 'image'
const TABS: [Tab, string][] = [['content', 'Nội dung'], ['layout', 'Chữ & bố cục'], ['image', 'Ảnh & ca sĩ']]

const sameJson = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b)
/** bản ghi mới từ máy chủ: giữ thiết kế đang sửa ở máy; mảng faces không đổi thì giữ nguyên (khỏi vẽ lại) */
const mergeRec = (old: ThumbRecord | null, r: ThumbRecord): ThumbRecord =>
  old ? { ...r, design: old.design, faces: sameJson(old.faces, r.faces) ? old.faces : r.faces } : r
const stashKey = (id: string) => `anhbia-chua-luu:${id}`
interface Stash { design: Design; rev: number; at: number; conflict?: boolean }
const isTextField = (el: Element | null) => {
  if (!el) return false
  const h = el as HTMLElement
  if (h.isContentEditable || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT') return true
  return el.tagName === 'INPUT' && !['checkbox', 'radio', 'range', 'button', 'submit', 'color', 'file'].includes((el as HTMLInputElement).type)
}

const SAVE_TEXT: Record<SaveState, string> = {
  saved: '✓ Đã lưu', pending: 'Đang lưu…', saving: 'Đang lưu…', error: '⚠ Chưa lưu được', conflict: '⛔ Chưa lưu được (xung đột)',
}

export default function ThumbEditor({ id }: { id: string }) {
  const toast = useToast()
  const auth = useAuth()
  const [rec, setRec] = useState<ThumbRecord | null>(null)
  const [design, setDesign] = useState<Design | null>(null)
  const designRef = useRef<Design | null>(null)
  const [err, setErr] = useState('')
  const [fontTick, setFontTick] = useState(0)
  const [bg, setBg] = useState<HTMLImageElement | null>(null)
  /** URL (kèm ?v=) của ảnh gốc / mặt nạ / nền tải lên ĐANG hiện — so với máy chủ khi lưu bản riêng, chặn kết quả về muộn */
  const bgUrlRef = useRef<string | null>(null)
  const [logo, setLogo] = useState<HTMLImageElement | null>(null)
  const [logoDone, setLogoDone] = useState(false)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [info, setInfo] = useState<LayoutInfo | null>(null)
  const [issues, setIssues] = useState<Issue[]>([])
  const [mode, setMode] = useState<'text' | 'bg' | 'person'>('text')
  /** phần chữ đang chọn để kéo riêng (null = kéo cả khối) */
  const [sel, setSel] = useState<string | null>(null)
  /** kéo chữ: từng dòng (bấm trúng dòng nào kéo dòng đó) hay cả khối */
  const [grab, setGrab] = useState<'line' | 'block'>(() => (localStorage.getItem('anhbia.grab') === 'block' ? 'block' : 'line'))
  useEffect(() => { localStorage.setItem('anhbia.grab', grab); if (grab === 'block') setSel(null) }, [grab])
  /** khung các phần chữ của lần vẽ mới nhất (cả lúc đang kéo) */
  const [parts, setParts] = useState<Part[]>([])
  /** lớp trợ giúp (vùng đã tách, khung mặt, ô thời lượng): mặc định TẮT — thấy màu thật */
  const [guides, setGuides] = useState(false)
  const [tab, setTab] = useState<Tab>('content')
  const [busy, setBusy] = useState('')
  const [size, setSize] = useState<1920 | 1280>(1920)
  const [publish, setPublish] = useState(false)
  const [suggest, setSuggest] = useState<{ side: Side; theme: ThemeId } | null>(null)
  const [seg, setSeg] = useState<SegStatus | null>(null)
  const [mask, setMask] = useState<HTMLImageElement | null>(null)
  const maskUrlRef = useRef<string | null>(null)
  const [backdrop, setBackdrop] = useState<HTMLImageElement | null>(null)
  const backdropUrlRef = useRef<string | null>(null)
  const [saveState, setSaveState] = useState<SaveState>('saved')
  const [saveErr, setSaveErr] = useState('')
  const [conflict, setConflict] = useState<{ by?: string | null; at?: string } | null>(null)
  const [hist, setHist] = useState({ undo: 0, redo: 0 })
  const [dragEnd, setDragEnd] = useState(0)
  const histRef = useRef<History<Design> | null>(null)
  const saverRef = useRef<Saver<Design, ThumbRecord> | null>(null)
  const personEl = useRef<HTMLCanvasElement>(null)
  const autoCut = useRef(false)
  const canvasEl = useRef<HTMLCanvasElement>(null)
  const phoneEl = useRef<HTMLCanvasElement>(null)
  const tinyEl = useRef<HTMLCanvasElement>(null)
  const fc = useRef<StaticCanvas | null>(null)
  const stageEl = useRef<HTMLDivElement>(null)
  const exporting = useRef(false)
  const dragging = useRef(false)
  const ro = !auth.canEdit

  // ---------- nạp dữ liệu
  useEffect(() => {
    let dead = false
    thumbApi.get(id).then((r) => {
      if (dead) return
      setRec(r)
      bgUrlRef.current = r.background.url
      loadImage(r.background.url).then((im) => !dead && setBg(im)).catch((e) => setErr(e.message))
    }).catch((e) => setErr(e.message))
    ensureFonts().then(() => !dead && setFontTick((t) => t + 1))
    thumbApi.brand().then((b) => loadImage(b.logo_url || DEFAULT_LOGO)).catch(() => loadImage(DEFAULT_LOGO))
      .then((im) => !dead && setLogo(im)).catch(() => setLogo(null)).finally(() => !dead && setLogoDone(true))
    thumbApi.catalog().then((c) => !dead && setCatalog(c)).catch(() => setCatalog(null))
    thumbApi.segStatus().then((s) => !dead && setSeg(s)).catch(() => setSeg(null))
    return () => {
      dead = true
    }
  }, [id])

  // ---------- tách nền ca sĩ: tải mặt nạ / nền mới, theo dõi khi máy chủ đang tách
  // đang tách lại (hoặc tách lại lỗi) thì máy chủ vẫn giữ mặt nạ cũ -> dùng tiếp, ca sĩ không biến mất khỏi ảnh
  const maskUrl = rec?.cutout?.url ?? null
  useEffect(() => {
    let dead = false
    if (!maskUrl) {
      setMask(null)
      maskUrlRef.current = null
    } else loadImage(maskUrl).then((im) => {
      if (dead) return
      setMask(im)
      maskUrlRef.current = maskUrl
    }).catch(() => !dead && setMask(null))
    return () => {
      dead = true
    }
  }, [maskUrl])
  const backdropUrl = rec?.backdrop?.url ?? null
  useEffect(() => {
    let dead = false
    if (!backdropUrl) {
      setBackdrop(null)
      backdropUrlRef.current = null
    } else loadImage(backdropUrl).then((im) => {
      if (dead) return
      setBackdrop(im)
      backdropUrlRef.current = backdropUrl
    }).catch(() => !dead && setBackdrop(null))
    return () => {
      dead = true
    }
  }, [backdropUrl])
  const cutStatus = rec?.cutout?.status
  useEffect(() => {
    if (cutStatus !== 'pending' && cutStatus !== 'running') return
    let fails = 0, n = 0
    const iv = window.setInterval(() => {
      if (++n > 800) {  // ~20 phút: thôi theo dõi (tải lại trang để xem tiếp)
        window.clearInterval(iv)
        return
      }
      const asked = bgUrlRef.current
      thumbApi.get(id).then((r) => {
        fails = 0
        // kết quả về muộn của ẢNH GỐC CŨ (vừa thay ảnh trong lúc chờ): bỏ, không gắn mặt nạ cũ lên ảnh mới
        if (r.background.url !== asked || asked !== bgUrlRef.current) return
        setRec((old) => (old ? { ...old, cutout: r.cutout } : old))
      }).catch((e: ApiError) => {
        if (++fails >= 5 || e.status === 404) {
          window.clearInterval(iv)
          toast(`Không theo dõi được việc tách nền: ${e.message}`, 'error')
        }
      })
    }, 1500)
    return () => window.clearInterval(iv)
  }, [id, cutStatus])
  // ảnh bìa làm trước khi có tách nền: tự tách khi mở (nếu máy chủ bật tự động)
  useEffect(() => {
    if (!rec || !seg || autoCut.current || ro || !seg.enabled || !seg.auto || !seg.ready || rec.cutout?.status) return
    autoCut.current = true
    thumbApi.cutout(id).then((r) => setRec((old) => (old ? { ...old, cutout: r.cutout } : old))).catch(() => {})
  }, [rec, seg])
  // ca sĩ đã cắt khỏi nền — mặt nạ phải đúng là của ảnh nền đang hiện (đổi ảnh nền thì máy chủ bỏ mặt nạ cũ)
  const person = useMemo(() => (bg && mask ? makePerson(bg, mask) : null), [bg, mask])
  const personBox = useMemo(() => (mask ? maskBox(mask) : null), [mask])
  const source = useMemo(() => (bg && mask ? { bg, mask } : null), [bg, mask])
  // nền mới để ghép ca sĩ: ảnh tải lên, hoặc nền có sẵn (vẽ bằng mã, 1920×1080)
  const scene = design?.person.scene ?? 'upload'
  const sceneImg = useMemo(() => (scene === 'upload' ? backdrop : sceneCanvas(scene, 1920, 1080, source)), [scene, backdrop, source])
  const assets: Assets = useMemo(() => ({ bg, logo, faces: rec?.faces ?? [], person, backdrop: sceneImg, personBox }),
    [bg, logo, rec?.faces, person, sceneImg, personBox])
  // cho "Gợi ý bố cục": kiểm tra một thiết kế bất kỳ đúng như khung chính (vùng người theo vị trí ca sĩ của thiết kế đó)
  const checkDesign = useCallback((d: Design, li: LayoutInfo, a: Assets) => {
    const sw = isSwapped(d, a)
    const pm = mask && bg ? personMap(mask, bg, d.bg, personXf(d, bg, personBox, sw)) : null
    const lumaImg = sw ? a.backdrop : bg
    return runChecks(d, li, catalog, lumaImg && li.block ? bgLuma(lumaImg, d, li.block, sw, person ? d.person.dim : 0) : null, pm)
  }, [mask, bg, personBox, catalog, person])
  const sceneFor = useCallback((sid: string) => sceneCanvas(sid, 1920, 1080, source), [source])
  // font của thiết kế: chỉ tải font đang dùng (app có hơn 30 font); chưa tải xong thì giữ hình cũ, chưa vẽ lại
  const fontKey = design ? `${design.style.serif}|${design.style.script}|${design.style.caps}` : ''
  useEffect(() => {
    if (!design) return
    let dead = false
    ensureFonts(designFonts(design.style)).then(() => !dead && setFontTick((t) => t + 1))
    return () => {
      dead = true
    }
  }, [fontKey])
  const fontsOk = !!design && fontTick > 0 && fontsLoaded(designFonts(design.style))
  const swapped = !!design && isSwapped(design, assets)
  // ảnh cần cho bản xuất đã tải xong (xuất đúng như đang thấy: có logo, ca sĩ, nền mới)
  const assetsReady = !!bg && logoDone && (!maskUrl || !!mask) && (!(design?.person.swap && scene === 'upload' && backdropUrl) || !!backdrop)
  useEffect(() => {
    if (mode === 'person' && !swapped) setMode('text')
  }, [mode, swapped])

  // ---------- lịch sử + tự lưu
  const syncHist = () => setHist(histRef.current ? histRef.current.size : { undo: 0, redo: 0 })
  const stash = (d: Design, rev: number, isConflict = false) => {
    try {
      sessionStorage.setItem(stashKey(id), JSON.stringify({ design: d, rev, at: Date.now(), conflict: isConflict } satisfies Stash))
    } catch {
      /* hết chỗ / chế độ riêng tư */
    }
  }
  const openConflict = (d: Design | null) => {
    if (d) stash(d, saverRef.current?.rev ?? 0, true)
    setConflict({})
    // ai vừa sửa: lấy bản mới nhất để báo (không đổi thiết kế đang hiện)
    thumbApi.get(id).then((r) => setConflict({ by: r.updated_by, at: r.updated_at })).catch(() => {})
  }
  const makeSaver = (rev: number) => new Saver<Design, ThumbRecord>({
    rev,
    save: (d, base) => thumbApi.save(id, { design: d, base_rev: base }),
    onSaved: (r) => {
      setRec((old) => mergeRec(old, r))
      if (!saverRef.current?.busy()) sessionStorage.removeItem(stashKey(id))
    },
    onConflict: (d) => openConflict(d ?? designRef.current),
    onError: (e, d) => {
      // hết phiên đăng nhập / mất mạng: giữ thiết kế trong tab, mở lại (sau khi đăng nhập) sẽ khôi phục
      stash(d, saverRef.current?.rev ?? 0)
      toast(`Chưa lưu được: ${e.message}`, 'error')
    },
    onState: (s, e) => {
      setSaveState(s)
      setSaveErr(e)
    },
  })

  // thiết kế: mở bản đã lưu, hoặc tạo mặc định theo gợi ý (mặt ca sĩ → bên chữ, màu nền → tông) và mẫu của kênh
  useEffect(() => {
    if (!rec || !bg || designRef.current) return
    const side = suggestSide(rec.faces)
    const theme = suggestTheme(bg, side)
    setSuggest({ side, theme })
    const base = applyPreset(defaultDesign({ title: rec.hints?.title || rec.name, singer: rec.hints?.singer, composer: rec.hints?.composer, side, theme }),
      rec.preset, { side, theme })
    let d = rec.design ? migrate(rec.design, base) : base
    const saver = makeSaver(rec.rev)
    saverRef.current = saver
    let restored: '' | 'same' | 'conflict' = ''
    try {
      const st = JSON.parse(sessionStorage.getItem(stashKey(id)) || 'null') as Stash | null
      if (st && Date.now() - st.at < 24 * 3600e3 && auth.canEdit) {
        d = migrate(st.design, base)
        // máy chủ chưa đổi từ lúc đó: khôi phục và lưu tiếp; đã đổi (người khác lưu): giữ bản nháp, hỏi cách xử lý
        restored = st.rev === rec.rev && !st.conflict ? 'same' : 'conflict'
      }
    } catch {
      /* bỏ qua */
    }
    if (restored !== 'conflict') sessionStorage.removeItem(stashKey(id))
    designRef.current = d
    setDesign(d)
    histRef.current = historyFor<Design>(id, d)
    syncHist()
    if (restored === 'conflict') {
      saver.markConflict(null, Object.assign(new Error('xung đột'), { status: 409 }))
      toast('Bản nháp chưa lưu được của bạn vẫn còn — chọn cách xử lý ở dải báo xung đột', 'error')
    } else if ((!rec.design || restored) && auth.canEdit) saver.queue(d)
    if (restored === 'same') toast('Đã khôi phục thay đổi chưa kịp lưu lần trước', 'ok')
  }, [rec, bg])

  /** Đổi thiết kế. group: các thay đổi liên tiếp cùng nhóm (một lần kéo, một lượt gõ, một lần kéo thanh trượt) = MỘT
   *  bước hoàn tác; không có nhóm = bước riêng (đổi bộ chữ, sửa theo cảnh báo, áp dụng gợi ý AI…). */
  const update = useCallback((fn: (d: Design) => Design, group?: string) => {
    const cur = designRef.current
    if (!cur || ro) return
    const n = fn(cur)
    if (n === cur || sameJson(n, cur)) return
    histRef.current?.record(cur, group)
    commit(n)
  }, [ro])
  /** Hiện + tự lưu thiết kế, KHÔNG ghi lịch sử (hoàn tác / làm lại, bên chữ tự động theo ảnh mới). */
  const commit = (n: Design) => {
    designRef.current = n
    setDesign(n)
    saverRef.current?.queue(n)
    noteTip(id, n)
    syncHist()
  }
  const undo = () => {
    const cur = designRef.current, h = histRef.current
    if (!cur || !h || ro) return
    const p = h.undo(cur)
    if (p) commit(p)
  }
  const redo = () => {
    const cur = designRef.current, h = histRef.current
    if (!cur || !h || ro) return
    const n = h.redo(cur)
    if (n) commit(n)
  }
  // Ctrl+Z / Ctrl+Y (Ctrl+Shift+Z) trong trình sửa; đang gõ trong ô chữ thì để ô chữ tự hoàn tác (giữ bộ gõ tiếng Việt)
  const keysRef = useRef({ undo, redo })
  keysRef.current = { undo, redo }
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.isComposing) return
      const key = e.key.toLowerCase()
      const isUndo = key === 'z' && !e.shiftKey, isRedo = key === 'y' || (key === 'z' && e.shiftKey)
      if (!isUndo && !isRedo) return
      if (isTextField(e.target as Element) || document.querySelector('.modal-bg')) return
      e.preventDefault()
      if (isUndo) keysRef.current.undo()
      else keysRef.current.redo()
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [])

  // ---------- canvas
  useEffect(() => {
    if (!canvasEl.current) return
    const c = createCanvas(canvasEl.current)
    c.setDimensions({ width: '100%', height: 'auto' }, { cssOnly: true })
    fc.current = c
    return () => {
      fc.current = null
      c.dispose()
    }
  }, [])

  // vùng người theo mặt nạ: chỉ tính lại khi ảnh / mặt nạ / vị trí ca sĩ đổi (kéo khối chữ không phải tính lại)
  const pxf = design && bg ? personXf(design, bg, personBox, swapped) : null
  const pxfKey = pxf ? JSON.stringify(pxf) : ''
  const bgKey = design ? JSON.stringify(design.bg) : ''
  const pmap: PersonMap | null = useMemo(() => (mask && bg && design && pxf
    ? timed('personMap', () => personMap(mask, bg, design.bg, pxf)) : null), [mask, bg, bgKey, pxfKey])

  useEffect(() => {
    if (!fc.current || !design || !fontsOk) return
    const raf = requestAnimationFrame(() => {
      if (!fc.current) return
      const li = timed('render', () => renderDesign(fc.current!, design, assets))
      setParts(li.parts)
      // đang kéo: chỉ vẽ lại khung chính; kiểm tra + ảnh xem trước nhỏ chạy khi nhả chuột
      if (dragging.current) return
      setInfo(li)
      const sw = isSwapped(design, assets)
      const lumaImg = sw ? assets.backdrop! : bg
      setIssues(timed('checks', () => runChecks(design, li, catalog,
        lumaImg && li.block ? bgLuma(lumaImg, design, li.block, sw, person ? design.person.dim : 0) : null, pmap)))
      timed('previews', () => {
        for (const [el, label] of [[phoneEl.current, true], [tinyEl.current, false]] as const) {
          if (!el || !canvasEl.current) continue
          const ctx = el.getContext('2d')
          if (!ctx) continue
          ctx.imageSmoothingQuality = 'high'
          ctx.drawImage(canvasEl.current, 0, 0, el.width, el.height)
          // ô thời lượng giả như YouTube (chỉ ở ảnh xem trước, không có trong ảnh xuất)
          const s = el.width / W, bw = (label ? 40 : 30) * (el.width / 360) * 2.2, bh = bw * 0.5
          ctx.fillStyle = 'rgba(0,0,0,0.8)'
          ctx.fillRect(el.width - bw - 6 * s * 4, el.height - bh - 6 * s * 4, bw, bh)
          ctx.fillStyle = '#fff'
          ctx.font = `600 ${bh * 0.62}px Arial`
          ctx.textAlign = 'center'
          ctx.textBaseline = 'middle'
          ctx.fillText('4:32', el.width - bw / 2 - 6 * s * 4, el.height - bh / 2 - 6 * s * 4)
        }
      })
    })
    return () => cancelAnimationFrame(raf)
  }, [design, assets, fontsOk, fontTick, catalog, pmap, dragEnd])

  // lớp xem vùng ca sĩ đã tách ("Xem vùng đã tách")
  const hasInfo = !!info
  useEffect(() => {
    const el = personEl.current
    const pc = el?.getContext('2d')
    if (!el || !pc) return
    const k = el.width / W
    pc.clearRect(0, 0, el.width, el.height)
    if (!mask || !bg || !design) return
    const r = bgRect(bg, design.bg)
    drawXf(pc, mask, r, personXf(design, bg, personBox, swapped), k)
    pc.globalCompositeOperation = 'source-in'
    pc.fillStyle = 'rgba(46, 214, 180, 0.32)'
    pc.fillRect(0, 0, el.width, el.height)
    pc.globalCompositeOperation = 'source-over'
  }, [mask, bg, design?.bg, design?.person, personBox, swapped, guides, hasInfo])

  // đóng tab / tải lại khi còn thay đổi chưa lưu: hỏi lại (bản nháp xung đột đã giữ trong tab -> không hỏi)
  useEffect(() => {
    const f = (e: BeforeUnloadEvent) => {
      const s = saverRef.current
      if (!s || s.conflict) return
      if (s.busy()) {
        s.flush()
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', f)
    return () => window.removeEventListener('beforeunload', f)
  }, [])
  useEffect(() => () => saverRef.current?.flush(), [])

  const setField = <K extends keyof Design['fields']>(k: K, v: Design['fields'][K]) => update((d) => ({ ...d, fields: { ...d.fields, [k]: v } }), `field:${k}`)
  const setStyle = <K extends keyof Design['style']>(k: K, v: Design['style'][K], group?: string) => update((d) => ({ ...d, style: { ...d.style, [k]: v } }), group)
  const setTemplate = (t: TemplateId) => update((d) => {
    if (d.template === t) return d
    const toAlbum = t === 'album', fromAlbum = d.template === 'album'
    const title = toAlbum === fromAlbum ? d.fields.title
      : toAlbum ? splitAlbum('Tình Ca Xưa') : splitTitle(rec?.hints?.title || rec?.name || titleText(d.fields.title))
    return { ...d, template: t, fields: { ...d.fields, title } }
  })
  const setSide = (m: 'left' | 'auto' | 'right') => update((d) => m === 'auto'
    ? { ...d, sideMode: 'auto', side: suggestSide(rec?.faces ?? []), offset: { x: 0, y: 0 }, moves: {} }
    : { ...d, sideMode: 'manual', side: m, offset: { x: 0, y: 0 }, moves: {} })

  // ---------- kéo khối chữ / ảnh nền / ca sĩ trên khung xem trước: một lần kéo = một bước hoàn tác
  const drag = useRef<{ x: number; y: number; g: string; part: string | null } | null>(null)
  const gestures = useRef(0)
  const onDown = (e: React.PointerEvent) => {
    if (ro || (e.target as HTMLElement).closest('button')) return
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    // chế độ chữ: bấm trúng một dòng = chọn và kéo riêng dòng đó; bấm chỗ trống = kéo cả khối
    let hit: string | null = null
    if (mode === 'text' && grab === 'line' && canvasEl.current) {
      const r = canvasEl.current.getBoundingClientRect()
      hit = hitPart(parts, (e.clientX - r.left) * (W / r.width), (e.clientY - r.top) * (H / r.height))
      setSel(hit)
    }
    drag.current = { x: e.clientX, y: e.clientY, g: `drag:${++gestures.current}`, part: hit }
  }
  const onMove = (e: React.PointerEvent) => {
    if (!drag.current || !canvasEl.current) return
    const k = W / canvasEl.current.clientWidth
    const dx = (e.clientX - drag.current.x) * k, dy = (e.clientY - drag.current.y) * k
    if (!dx && !dy) return
    drag.current = { ...drag.current, x: e.clientX, y: e.clientY }
    dragging.current = true
    nudge(dx, dy, drag.current.g, drag.current.part)
  }
  /** dời khối chữ (chế độ chữ), ca sĩ, hoặc phần ảnh nền đang thấy (chế độ nền) dx, dy điểm ảnh của khung 1280×720 */
  const nudge = (dx: number, dy: number, group: string, part: string | null = sel) => {
    if (ro) return
    if (mode === 'text' && part) {
      update((d) => {
        const m = d.moves?.[part] ?? { x: 0, y: 0 }
        return { ...d, moves: { ...d.moves, [part]: { x: Math.round(m.x + dx), y: Math.round(m.y + dy) } } }
      }, group)
    } else if (mode === 'text') {
      update((d) => ({ ...d, offset: { x: Math.round(d.offset.x + dx), y: Math.round(d.offset.y + dy) } }), group)
    } else if (mode === 'person') {
      update((d) => ({ ...d, person: { ...d.person, x: Math.round(d.person.x + dx), y: Math.round(d.person.y + dy) } }), group)
    } else if (bg) {
      update((d) => {
        const r = bgRect(bg, d.bg)
        const sx = (r.w - W) / 2, sy = (r.h - H) / 2
        const cl = (v: number) => Math.max(-1, Math.min(1, v))
        return { ...d, bg: { ...d.bg, x: sx > 1 ? cl(d.bg.x - dx / sx) : 0, y: sy > 1 ? cl(d.bg.y - dy / sy) : 0 } }
      }, group)
    }
  }
  const onUp = () => {
    drag.current = null
    if (dragging.current) {
      dragging.current = false
      setDragEnd((t) => t + 1) // chạy kiểm tra + ảnh xem trước
    }
  }
  // bàn phím: bấm vào khung xem trước rồi dùng phím mũi tên (Shift = bước lớn); Home = khối chữ về chỗ chuẩn
  const onKey = (e: React.KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return
    const step = e.shiftKey ? 60 : 10
    const dir: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
    if (dir[e.key]) {
      e.preventDefault()
      nudge(dir[e.key][0] * step, dir[e.key][1] * step, `nudge:${mode}${mode === 'text' && sel ? `:${sel}` : ''}`)
    } else if (e.key === 'Escape' && sel) {
      e.preventDefault()
      setSel(null)
    } else if (e.key === 'Home' && mode === 'text') {
      e.preventDefault()
      if (sel) resetPart(sel)
      else resetText()
    } else if (e.key === 'Home' && mode === 'person') {
      e.preventDefault()
      update((x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1, flip: false } }))
    } else if (mode === 'person' && ['+', '=', '-', '_'].includes(e.key)) {
      e.preventDefault()
      const k = e.key === '+' || e.key === '=' ? 1.05 : 1 / 1.05
      update((x) => ({ ...x, person: { ...x.person, scale: Math.max(0.5, Math.min(2, Math.round(x.person.scale * k * 100) / 100)) } }), 'nudge:pscale')
    } else if (e.key === 't' || e.key === 'b') {
      setMode(e.key === 't' ? 'text' : 'bg')
    } else if (e.key === 'c' && swapped) {
      setMode('person')
    }
  }

  const resetText = () => update((x) => ({ ...x, offset: { x: 0, y: 0 }, moves: {} }))
  const resetPart = (key: string) => update((x) => {
    const { [key]: _, ...rest } = x.moves ?? {}
    return { ...x, moves: rest }
  })
  // phần đang chọn không còn trên ảnh (xóa chữ, đổi mẫu): bỏ chọn
  useEffect(() => {
    if (sel && parts.length && !parts.some((p) => p.key === sel)) setSel(null)
  }, [parts, sel])
  useEffect(() => { if (mode !== 'text') setSel(null) }, [mode])

  // ---------- thao tác
  const onRec = (r: ThumbRecord) => setRec((old) => mergeRec(old, r))
  const serialRec = (fn: (rev: number) => Promise<ThumbRecord>) => saverRef.current!.serialRec(fn)
  const sourceChanged = (what: string) => {
    histRef.current?.clear()
    syncHist()
    toast(`Đã thay ${what}. Việc này không hoàn tác được — lịch sử hoàn tác bắt đầu lại từ đây.`, 'info')
  }
  const renameTo = async (name: string) => {
    if (!rec || !name.trim() || name === rec.name || !saverRef.current) return
    try {
      onRec(await saverRef.current.serialRec((rev) => thumbApi.save(id, { name: name.trim(), base_rev: rev })))
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  const replaceBg = async (f: File) => {
    setBusy('bg')
    try {
      const r = await serialRec((rev) => thumbApi.background(id, f, rev))
      bgUrlRef.current = r.background.url
      setRec((old) => mergeRec(old, r))
      setBg(await loadImage(r.background.url))
      // ảnh mới: khung ảnh về chuẩn; bên chữ "Tự động" tính lại theo mặt ca sĩ mới (không phải bước hoàn tác)
      const cur = designRef.current!
      commit({ ...cur, bg: { zoom: 1, x: 0, y: 0 }, ...(cur.sideMode === 'auto' ? { side: suggestSide(r.faces), offset: { x: 0, y: 0 } } : {}) })
      sourceChanged('ảnh gốc')
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
    }
  }

  /** Xuất: chụp thiết kế + ảnh NGAY LÚC BẤM, vẽ JPG từ bản chụp đó và gửi kèm đúng bản chụp đó làm thiết kế của phiên
   *  bản — kể cả khi tự lưu 800 ms đang chờ hoặc đang gửi. Giữ chỗ trong hàng lưu ngay lúc bấm: sửa tiếp sau khi bấm
   *  được lưu SAU bản xuất. Bấm đúp bị chặn; mạng lỗi thì tự gửi lại với cùng mã -> không tạo phiên bản trùng. */
  const doExport = async (themes?: ThemeId[]) => {
    const saver = saverRef.current, d0 = designRef.current
    if (exporting.current || !saver || !d0 || !assetsReady || !fontsOk) return
    if (saver.conflict) return toast('Ảnh bìa vừa được người khác sửa — chọn cách xử lý ở dải báo xung đột trước khi xuất', 'error')
    const blocking = issues.find((i) => i.level === 'error')
    if (blocking) return toast(blocking.text, 'error')
    exporting.current = true
    setBusy(themes ? 'export3' : 'export')
    const snap = JSON.parse(JSON.stringify(d0)) as Design
    const a = assets, px = size
    const jobs = (themes ?? [snap.theme]).map((t) => ({ d: { ...snap, theme: t }, key: exportKey() }))
    const rendered = (async () => {
      await ensureFonts(designFonts(snap.style))
      await document.fonts.ready
      const off = createCanvas(document.createElement('canvas'))
      try {
        const out: { d: Design; key: string; blob: Blob }[] = []
        for (const j of jobs) {
          renderDesign(off, j.d, a)
          out.push({ ...j, blob: await exportJpeg(off, px) })
        }
        return out
      } finally {
        off.dispose()
      }
    })()
    rendered.catch(() => {})
    try {
      const made = await saver.serial(async () => {
        const items = await rendered
        if (saver.conflict) throw Object.assign(new Error('Ảnh bìa vừa được người khác sửa — chưa xuất'), { status: 409 })
        const out: ThumbVersion[] = []
        for (const j of items) {
          // "Xuất 3 tông màu": chỉ lưu thiết kế kèm từng phiên bản, thiết kế đang dùng giữ nguyên tông
          const r = await withRetry(() => thumbApi.export(id, j.blob, j.d, saver.rev, !!themes, j.key), 3, undefined,
            (n) => toast(`Mạng chập chờn — đang gửi lại bản xuất (lần ${n + 1})…`, 'info'))
          saver.rev = r.thumbnail.rev
          setRec((old) => mergeRec(old, r.thumbnail))
          out.push(r.version)
        }
        return out
      })
      const list = jobs.map((j) => j.d.theme)
      toast(made.length > 1 ? `Đã xuất v${made[0].n}–v${made[made.length - 1].n} (${list.map((t) => THEMES[t].label).join(', ')})` : `Đã xuất v${made[0].n}`, 'ok')
      if (made.length === 1) {
        const el = document.createElement('a')
        el.href = made[0].download_url
        el.download = ''
        document.body.appendChild(el)
        el.click()
        el.remove()
      }
    } catch (e: any) {
      if (e?.status === 409) saver.markConflict(null, e)
      toast(e.message, 'error')
    } finally {
      exporting.current = false
      setBusy('')
    }
  }
  const duplicate = async () => {
    const saver = saverRef.current
    if (!saver) return
    await saver.idle()
    if (saver.conflict) return toast('Ảnh bìa vừa được người khác sửa — chọn cách xử lý ở dải báo xung đột trước', 'error')
    try {
      const r = await thumbApi.duplicate(id)
      window.location.hash = `#/sua/${r.id}`
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }

  // ---------- xung đột: lưu phần mình sửa thành bản riêng / mở bản mới nhất
  const forkMine = async () => {
    const d = designRef.current
    if (!d || !rec) return
    setBusy('fork')
    try {
      const body = {
        design: d, hints: rec.hints,
        bg_tag: urlTag(bgUrlRef.current), mask_tag: mask ? urlTag(maskUrlRef.current) : null,
        backdrop_tag: backdrop ? urlTag(backdropUrlRef.current) : null,
      }
      let r: ThumbRecord
      try {
        r = await thumbApi.fork(id, body)
      } catch (e: any) {
        if (e?.status !== 412) throw e
        // ảnh đang xem đã bị thay trên máy chủ: gửi đúng ảnh đang hiện từ bộ nhớ trình duyệt
        const files: { background?: Blob; mask?: Blob; backdrop?: Blob } = {}
        if (bg) files.background = await imgBlob(bg, 'image/jpeg')
        if (mask) files.mask = await imgBlob(mask, 'image/png')
        if (backdrop) files.backdrop = await imgBlob(backdrop, 'image/jpeg')
        r = await thumbApi.fork(id, { design: d, hints: rec.hints }, files)
      }
      sessionStorage.removeItem(stashKey(id))
      moveHistory(id, r.id)
      noteTip(r.id, r.design)
      toast(`Đã lưu phần bạn sửa thành ảnh bìa riêng "${r.name}"`, 'ok')
      window.location.hash = `#/sua/${r.id}`
    } catch (e: any) {
      toast(`Chưa lưu được bản riêng: ${e.message}`, 'error')
    } finally {
      setBusy('')
    }
  }
  const openLatest = () => {
    if (!window.confirm('Mở bản mới nhất trên máy chủ? Phần bạn sửa chưa lưu sẽ bị bỏ.')) return
    sessionStorage.removeItem(stashKey(id))
    dropHistory(id)
    saverRef.current?.discard()
    window.location.reload()
  }

  // mẫu chữ trong ô chọn font / bộ chữ: lấy chính chữ trên ảnh bìa
  const fontSample = useMemo(() => {
    const words = design?.fields.title.flat() ?? []
    const of = (st: string) => words.filter((w) => w.style === st).map((w) => w.text).join(' ')
    return {
      serif: of('serif') || 'Cõi Về',
      script: of('script') || 'Một Đi Về',
      caps: (design?.template === 'mv-credit' ? design.fields.composer : design?.fields.singer) || 'Trịnh Công Sơn',
    }
  }, [design?.fields.title, design?.template, design?.fields.singer, design?.fields.composer])
  // bộ chữ: tải font của các bộ khi mở mục "Chữ & bố cục" lần đầu (để xem trước đúng font)
  const [pairsTick, setPairsTick] = useState(0)
  useEffect(() => {
    if (tab !== 'layout' || pairsTick) return
    Promise.all(FONT_PAIRS.map((p) => ensureFonts(designFonts(p)))).then(() => setPairsTick(1))
  }, [tab])
  const songTitles = useMemo(() => (catalog?.songs ?? []).map((s) => s.title), [catalog])
  const tracksText = design?.fields.tracks.join('\n') ?? ''
  const basis = useMemo(() => ({
    bg: urlTag(rec?.background.url), title: design ? titleText(design.fields.title) : '', singer: design?.fields.singer ?? '', template: design?.template ?? '',
  }), [rec?.background.url, design?.fields.title, design?.fields.singer, design?.template])

  if (err) return <div className="center-msg error">{err} <a href="#/">← Danh sách ảnh bìa</a></div>
  const d = design
  const box = (b: Box) => ({ left: pct(b.x / W), top: pct(b.y / H), width: pct(b.w / W), height: pct(b.h / H) })
  const warnCount = issues.filter((i) => i.level !== 'info').length
  const canExport = !!d && fontsOk && assetsReady && !!info && !conflict
  const sideMode = d ? (d.sideMode === 'auto' ? 'auto' : d.side) : 'auto'

  return (
    <div className="thumb-page editor">
      <header className="topbar editor-bar">
        <a className="btn ghost" href="#/" title="Về danh sách ảnh bìa">← Danh sách</a>
        <input className="thumb-name" aria-label="Tên ảnh bìa" defaultValue={rec?.name ?? ''} key={rec?.id} disabled={ro}
          onBlur={(e) => renameTo(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()} />
        <span className={`save-state ${ro ? 'ro' : saveState}`} role="status" aria-live="polite" title={saveErr || undefined}>
          {ro ? 'Chỉ xem' : SAVE_TEXT[saveState]}
          {!ro && saveState === 'error' && <button className="small" onClick={() => saverRef.current?.retry()}>Thử lại</button>}
        </span>
        <span className="grow" />
        {!ro && (
          <span className="undo-redo">
            <button className="ghost" disabled={!hist.undo} onClick={undo} title="Hoàn tác (Ctrl+Z)" aria-label="Hoàn tác">↶</button>
            <button className="ghost" disabled={!hist.redo} onClick={redo} title="Làm lại (Ctrl+Y)" aria-label="Làm lại">↷</button>
          </span>
        )}
        <span className="publish-wrap">
          <button className={`ghost publish-toggle ${publish ? 'on' : ''}`} aria-expanded={publish} onClick={() => setPublish(!publish)}>
            Phiên bản & đăng{rec?.versions.length ? ` (${rec.versions.length})` : ''} ▾</button>
          {publish && rec && (
            <PublishPanel rec={rec} ro={ro} size={size} setSize={setSize} busy={busy} canExport={canExport}
              onExport3={() => doExport(['tim', 'xanh', 'vang'])} onDuplicate={duplicate} onRec={onRec} onClose={() => setPublish(false)} />
          )}
        </span>
        {!ro && (
          <button className="primary export-btn" disabled={!!busy || !canExport} onClick={() => doExport()}
            title={!assetsReady ? 'Đang tải ảnh / logo…' : `Xuất JPG ${size}×${size === 1920 ? 1080 : 720} (đổi cỡ ở "Phiên bản & đăng")`}>
            {busy === 'export' ? 'Đang xuất…' : `Xuất JPG`}<small> {size}×{size === 1920 ? 1080 : 720}</small></button>
        )}
        <UserMenu compact />
      </header>

      {conflict && (
        <div className="conflict-bar" role="alert">
          <span>⛔ Ảnh bìa vừa được <b>{conflict.by || 'người khác'}</b> lưu trước{conflict.at ? ` (${timeAgo(conflict.at)})` : ''}. Phần bạn sửa
            vẫn còn trên màn hình nhưng <b>chưa được lưu</b>.</span>
          <span className="grow" />
          <button className="primary" disabled={busy === 'fork'} onClick={forkMine}>{busy === 'fork' ? 'Đang lưu…' : 'Lưu phần tôi sửa thành bản riêng'}</button>
          <button className="ghost" disabled={busy === 'fork'} onClick={openLatest}>Mở bản mới nhất</button>
        </div>
      )}

      <main className="thumb-main">
        <section className="thumb-stage">
          <div className="stage-tools">
            <div className="seg" role="group" aria-label="Kéo trên ảnh để dời">
              <button aria-pressed={mode === 'text'} className={mode === 'text' ? 'on' : ''} onClick={() => setMode('text')} title="Bấm vào một dòng chữ rồi kéo (hoặc dùng phím mũi tên) để dời riêng dòng đó; kéo ở chỗ trống để dời cả khối chữ">✥ Dời chữ</button>
              <button aria-pressed={mode === 'bg'} className={mode === 'bg' ? 'on' : ''} onClick={() => setMode('bg')} title="Kéo trên ảnh để chọn phần ảnh gốc hiện ra (cần phóng > 100%, ở mục Ảnh & ca sĩ)">🖼 Dời ảnh</button>
              <button aria-pressed={mode === 'person'} className={mode === 'person' ? 'on' : ''} disabled={!swapped} onClick={() => setMode('person')}
                title={swapped ? 'Kéo trên ảnh để dời ca sĩ; phím + / − đổi cỡ' : 'Ghép ca sĩ lên nền mới (mục Ảnh & ca sĩ) để dời được ca sĩ'}>👤 Dời ca sĩ</button>
            </div>
            {mode === 'text' && !ro && (
              <div className="seg" role="group" aria-label="Kéo chữ">
                <button aria-pressed={grab === 'line'} className={grab === 'line' ? 'on' : ''} onClick={() => setGrab('line')} title="Bấm vào dòng nào thì kéo riêng dòng đó; kéo ở chỗ trống = cả khối">Từng dòng</button>
                <button aria-pressed={grab === 'block'} className={grab === 'block' ? 'on' : ''} onClick={() => setGrab('block')} title="Kéo ở đâu cũng dời cả khối chữ">Cả khối</button>
              </div>
            )}
            {d && (mode === 'text'
              ? (sel
                ? <span className="sel-tools">
                    <b>Đang chọn: {partLabel(sel, d.template, d.style.kickerBelow)}</b>
                    <button className="ghost small" disabled={ro || !(d.moves?.[sel]?.x || d.moves?.[sel]?.y)} onClick={() => resetPart(sel)}>Dòng này về chỗ cũ</button>
                    <button className="ghost small" onClick={() => setSel(null)} title="Esc">Bỏ chọn</button>
                  </span>
                : <button className="ghost small" disabled={ro || (!d.offset.x && !d.offset.y && !hasMoves(d))} onClick={resetText}>Chữ về chỗ chuẩn</button>)
              : mode === 'person'
                ? <button className="ghost small" disabled={ro} onClick={() => update((x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1, flip: false } }))}>Ca sĩ về chỗ cũ</button>
                : <span className="muted small">Phóng ảnh: {pct(d.bg.zoom)} (mục Ảnh & ca sĩ)</span>)}
            <span className="grow" />
            <a className={`warn-count ${warnCount ? 'amber' : 'green'}`} href="#kiem-tra" onClick={(e) => {
              e.preventDefault()
              document.getElementById('kiem-tra')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
            }}>{warnCount ? `⚠ ${warnCount} cảnh báo` : '✓ Không có cảnh báo'}</a>
          </div>
          <div className="stage-fit">
            <div ref={stageEl} className={`stage ${mode}`} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
              tabIndex={ro ? -1 : 0} onKeyDown={onKey} role="application"
              aria-label={`Khung xem trước ảnh bìa. Bấm vào một dòng chữ để kéo riêng dòng đó. Phím mũi tên dời ${MODE_LABEL[mode]} hoặc dòng đang chọn (Shift: bước lớn), Esc: bỏ chọn dòng, T: dời chữ, B: dời ảnh, C: dời ca sĩ, + / −: cỡ ca sĩ, Home: về chỗ chuẩn, Ctrl+Z / Ctrl+Y: hoàn tác / làm lại`}>
              <canvas ref={canvasEl} />
              {mode === 'text' && grab === 'line' && !ro && d && (
                <div className="parts" aria-hidden>
                  {parts.map((p) => <div key={p.key} className={`g-part${p.key === sel ? ' on' : ''}`} style={box(p.box)} />)}
                </div>
              )}
              {guides && info && (
                <div className="guides" aria-hidden>
                  <canvas ref={personEl} className="g-person" width={640} height={360} />
                  {info.faces.map((f, i) => <div key={i} className="g-face" style={box(f)}><span>mặt ca sĩ</span></div>)}
                  <div className="g-time" style={box(TIMESTAMP_ZONE)}><span>giờ video</span></div>
                </div>
              )}
              {guides && (
                <div className="guide-label">
                  <span>Đang xem vùng đã tách (xanh) — lớp này không có trong ảnh xuất</span>
                  <button className="small" onPointerDown={(e) => e.stopPropagation()} onClick={() => setGuides(false)}>Xem ảnh thật</button>
                </div>
              )}
              {(!fontsOk || !d) && <div className="stage-wait">Đang tải font và ảnh gốc…</div>}
              {!ro && <div className="key-hint">{mode === 'text' && grab === 'line' ? 'Bấm vào một dòng để kéo riêng · ' : ''}← ↑ → ↓ dời {mode === 'text' && sel && d ? partLabel(sel, d.template, d.style.kickerBelow).toLowerCase() : MODE_LABEL[mode]} · Shift: bước lớn · T / B{swapped ? ' / C' : ''}: chữ / ảnh{swapped ? ' / ca sĩ' : ''}{mode === 'person' ? ' · + / −: cỡ ca sĩ' : ''}{sel ? ' · Esc: bỏ chọn' : ''} · Home: về chỗ chuẩn · Ctrl+Z: hoàn tác</div>}
            </div>
          </div>
          <div className="previews">
            <figure>
              <canvas ref={phoneEl} width={360} height={202} />
              <figcaption>Điện thoại (360×202, ô "4:32" chỉ để xem)</figcaption>
            </figure>
            <figure>
              <canvas ref={tinyEl} width={168} height={94} />
              <figcaption>Cột "Video tiếp theo" (168×94)</figcaption>
            </figure>
            <div className="checks" id="kiem-tra">
              <h4>Kiểm tra {issues.length === 0 ? <span className="tag green">Ổn</span> : <span className={`tag ${warnCount ? 'amber' : ''}`}>{issues.length}</span>}</h4>
              {issues.length === 0 && <p className="muted small">Không thấy lỗi: chữ không đè mặt, không chạm ô thời lượng video, đúng danh mục.</p>}
              <ul>
                {issues.map((it, i) => (
                  <li key={i} className={it.level}>
                    <span>{it.level === 'error' ? '⛔' : it.level === 'warn' ? '⚠️' : 'ℹ️'} {it.text}</span>
                    {!ro && (it.fix || it.alt) && (
                      <span className="fixes">
                        {it.fix && <button className="small" onClick={() => update(it.fix!.apply)}>{it.fix.label}</button>}
                        {it.alt && <button className="small ghost" onClick={() => update(it.alt!.apply)}>{it.alt.label}</button>}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        {d && rec && (
          <aside className="thumb-panel" onBlurCapture={() => histRef.current?.seal()}>
            <div className="tabs" role="tablist" aria-label="Công cụ">
              {TABS.map(([t, label]) => (
                <button key={t} role="tab" id={`tab-${t}`} aria-selected={tab === t} aria-controls={`panel-${t}`} className={tab === t ? 'on' : ''}
                  onClick={() => setTab(t)}>{label}</button>
              ))}
            </div>

            {/* các mục luôn được giữ (chỉ ẩn): chuyển mục không mất chữ đang gõ, ô đang mở, gợi ý AI đang chờ */}
            <div className="tab-body" role="tabpanel" id="panel-content" aria-labelledby="tab-content" hidden={tab !== 'content'}>
              <fieldset disabled={ro} className="plain">
                <div className="card">
                  <h3>Loại mẫu</h3>
                  <div className="seg wrap">
                    {(Object.keys(TEMPLATE_LABELS) as TemplateId[]).map((t) => (
                      <button key={t} aria-pressed={d.template === t} className={d.template === t ? 'on' : ''} onClick={() => setTemplate(t)}>{TEMPLATE_LABELS[t]}</button>
                    ))}
                  </div>
                  {rec.preset?.template_name && <p className="muted small">Tạo từ mẫu của kênh: {rec.preset.template_name}</p>}
                </div>
                <div className="card">
                  {d.template === 'album' ? (
                    <>
                      <label htmlFor="f-title" className="block">Tiêu đề album</label>
                      <TitleEditor id="f-title" album value={d.fields.title} onChange={(v) => setField('title', v)} placeholder="Tình Ca Xưa" suggestions={songTitles} />
                      <label>Dòng phụ<input value={d.fields.subtitle} onChange={(e) => setField('subtitle', e.target.value)} placeholder="PHỐI MỚI AI TUYỆT ĐỈNH" /></label>
                      <label>Chữ nhỏ phía trên<input value={d.fields.albumLabel} onChange={(e) => setField('albumLabel', e.target.value)} placeholder="Album" /></label>
                      <label>Danh sách bài <span className="muted small">(mỗi dòng một bài; dán mô tả YouTube có mốc giờ cũng được)</span>
                        <textarea rows={8} value={tracksText}
                          onChange={(e) => setField('tracks', e.target.value.normalize('NFC').split('\n'))}
                          onPaste={(e) => {
                            const txt = e.clipboardData.getData('text')
                            if (!txt.includes('\n')) return
                            e.preventDefault()
                            // dán nhiều dòng: thay đúng phần đang bôi đen (Ctrl+A rồi dán = thay cả danh sách)
                            const el = e.currentTarget, v = el.value
                            const before = v.slice(0, el.selectionStart).split('\n').filter((t) => t.trim())
                            const after = v.slice(el.selectionEnd).split('\n').filter((t) => t.trim())
                            update((x) => ({ ...x, fields: { ...x.fields, tracks: [...before, ...parseTracks(txt.normalize('NFC')), ...after] } }))
                          }} />
                      </label>
                      <div className="row">
                        <span className="lbl">Số cột</span>
                        <div className="seg">
                          {(['auto', 1, 2] as const).map((c) => (
                            <button key={String(c)} aria-pressed={d.fields.columns === c} className={d.fields.columns === c ? 'on' : ''} onClick={() => update((x) => ({ ...x, fields: { ...x.fields, columns: c } }))}>{c === 'auto' ? 'Tự động' : `${c} cột`}</button>
                          ))}
                        </div>
                        <button className="ghost small" onClick={() => update((x) => ({ ...x, fields: { ...x.fields, tracks: parseTracks(x.fields.tracks.join('\n')) } }))} title="Bỏ mốc giờ, số thứ tự, dòng trống">Làm sạch mốc giờ</button>
                      </div>
                      <div className="muted small">{d.fields.tracks.filter((t) => t.trim()).length} bài{info?.trackCols ? ` · đang chia ${info.trackCols} cột` : ''}</div>
                    </>
                  ) : (
                    <>
                      {/* thứ tự ô theo thứ tự trên ảnh: dòng nhỏ phía trên → tên bài → ca sĩ */}
                      {d.template === 'mv' && !d.style.kickerBelow && <label>Dòng nhỏ phía trên<input value={d.fields.kicker} onChange={(e) => setField('kicker', e.target.value)} placeholder="MV OFFICIAL" /></label>}
                      <label htmlFor="f-title" className="block">Tên bài</label>
                      <TitleEditor id="f-title" value={d.fields.title} onChange={(v) => setField('title', v)} placeholder="Giọt nước mắt ngà" suggestions={songTitles} />
                      <label title="Dòng chữ nhỏ in hoa có gạch hai bên, ngay dưới tên bài. Để trống = không có.">Khẩu hiệu dưới tên bài<input value={d.fields.tagline ?? ''} onChange={(e) => setField('tagline', e.target.value)} placeholder="BOLERO XƯA · PHỐI MỚI (để trống: không có)" /></label>
                      {d.template === 'mv' ? (
                        <label>Ca sĩ<input value={d.fields.singer} list="thumb-singers" onChange={(e) => setField('singer', e.target.value.normalize('NFC'))} placeholder="Thúy Lan" /></label>
                      ) : (
                        <div className="grid-credit">
                          <label>Chữ dẫn<input value={d.fields.creditLabel} onChange={(e) => setField('creditLabel', e.target.value)} /></label>
                          <label>Nhạc sĩ<input value={d.fields.composer} list="thumb-composers" onChange={(e) => setField('composer', e.target.value.normalize('NFC'))} placeholder="Anh Bằng" /></label>
                        </div>
                      )}
                      {(d.template !== 'mv' || d.style.kickerBelow) && <label>Dòng nhỏ phía dưới<input value={d.fields.kicker} onChange={(e) => setField('kicker', e.target.value)} placeholder="MV OFFICIAL" /></label>}
                    </>
                  )}
                  <datalist id="thumb-singers">{catalog?.singers.map((s) => <option key={s} value={s} />)}</datalist>
                  <datalist id="thumb-composers">{catalog?.composers.map((s) => <option key={s} value={s} />)}</datalist>
                </div>
              </fieldset>
            </div>

            <div className="tab-body" role="tabpanel" id="panel-layout" aria-labelledby="tab-layout" hidden={tab !== 'layout'}>
              <fieldset disabled={ro} className="plain">
                <div className="card">
                  <h3>Vị trí chữ</h3>
                  <div className="seg" role="group" aria-label="Vị trí chữ">
                    {([['left', 'Chữ bên trái'], ['auto', 'Tự động'], ['right', 'Chữ bên phải']] as const).map(([v, l]) => (
                      <button key={v} aria-pressed={sideMode === v} className={sideMode === v ? 'on' : ''} onClick={() => setSide(v)}>{l}</button>
                    ))}
                  </div>
                  <p className="muted small">{sideMode === 'auto'
                    ? `Tự động: chữ bên ${d.side === 'right' ? 'phải' : 'trái'} vì ${rec.faces.length ? `mặt ca sĩ ở bên ${d.side === 'right' ? 'trái' : 'phải'}` : 'không thấy mặt ca sĩ'}; thay ảnh gốc sẽ tính lại.`
                    : suggest && rec.faces.length ? `Gợi ý theo ảnh: chữ bên ${suggest.side === 'right' ? 'phải' : 'trái'}.` : ''}</p>
                </div>
                <div className="card">
                  <h3>Bộ chữ</h3>
                  <div className="pair-grid" role="group" aria-label="Bộ chữ">
                    {FONT_PAIRS.map((p) => {
                      const on = d.style.serif === p.serif && d.style.script === p.script && d.style.caps === p.caps
                      const sf = fontById(SERIF_FONTS, p.serif), cf = fontById(SCRIPT_FONTS, p.script)
                      return (
                        <button key={p.label} className={`pair ${on ? 'on' : ''}`} aria-pressed={on} title={`${p.label}: ${cf.label} + ${sf.label}`}
                          onClick={() => update((x) => ({ ...x, style: { ...x.style, serif: p.serif, script: p.script, caps: p.caps } }))}>
                          <span className="pair-sample" data-ready={pairsTick || undefined}>
                            <span style={{ fontFamily: `"${cf.family}", cursive`, fontWeight: cf.weight }}>{fontSample.script.split(' ')[0]}</span>{' '}
                            <span style={{ fontFamily: `"${sf.family}", serif`, fontWeight: sf.weight }}>{fontSample.serif.split(' ')[0].toLocaleUpperCase('vi')}</span>
                          </span>
                          <small>{p.label}</small>
                        </button>
                      )
                    })}
                  </div>
                </div>
                <div className="card">
                  <h3>Tông màu</h3>
                  <div className="row">
                    {(Object.keys(THEMES) as ThemeId[]).map((t) => (
                      <button key={t} aria-pressed={d.theme === t} className={`swatch ${d.theme === t ? 'on' : ''}`} style={{ background: THEMES[t].swatch }} onClick={() => update((x) => ({ ...x, theme: t }))}>
                        {THEMES[t].label}
                      </button>
                    ))}
                  </div>
                  {suggest && <div className="muted small">Gợi ý theo màu ảnh: {THEMES[suggest.theme].label}</div>}
                  {d.fields.title.filter((l) => l.length).length > 1 && (
                    <div className="row accent-row">
                      <span className="lbl" title="Tô một dòng tên bài bằng tông khác — vd. dòng viết tay đỏ son dưới chữ in hoa vàng kim">Dòng nhấn màu</span>
                      <select aria-label="Dòng nhấn màu" value={d.style.accentTheme && d.style.accentLine != null ? d.style.accentLine : -1}
                        onChange={(e) => {
                          const n = +e.target.value
                          update((x) => ({ ...x, style: { ...x.style, accentLine: n < 0 ? undefined : n,
                            accentTheme: n < 0 ? undefined : x.style.accentTheme && x.style.accentTheme !== x.theme ? x.style.accentTheme : ACCENT_THEMES.find((t) => t !== x.theme) } }))
                        }}>
                        <option value={-1}>Không</option>
                        {d.fields.title.filter((l) => l.length).map((l, i) => <option key={i} value={i}>Dòng {i + 1}: {l.map((w) => w.text).join(' ')}</option>)}
                      </select>
                      {d.style.accentTheme && d.style.accentLine != null && (
                        <div className="row mini-swatches" role="group" aria-label="Tông của dòng nhấn">
                          {ACCENT_THEMES.filter((t) => t !== d.theme).map((t) => (
                            <button key={t} title={THEMES[t].label} aria-label={THEMES[t].label} aria-pressed={d.style.accentTheme === t}
                              className={`swatch mini ${d.style.accentTheme === t ? 'on' : ''}`} style={{ background: THEMES[t].swatch }}
                              onClick={() => setStyle('accentTheme', t)} />
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
                {d.template !== 'album' && (
                  <div className="card">
                    <h3>Trang trí</h3>
                    <div className="row">
                      <span className="lbl">Họa tiết</span>
                      <div className="seg" role="group" aria-label="Họa tiết giữa nét lượn và tên ca sĩ">
                        {([['none', 'Không'], ['star', '✦ Sao'], ['flower', '❀ Hoa'], ['snow', '❄ Tuyết']] as [Ornament, string][]).map(([v, l]) => (
                          <button key={v} aria-pressed={(d.style.ornament ?? 'none') === v} className={(d.style.ornament ?? 'none') === v ? 'on' : ''}
                            onClick={() => setStyle('ornament', v)}>{l}</button>
                        ))}
                      </div>
                    </div>
                    {d.template === 'mv' && (
                      <div className="row">
                        <span className="lbl">Dòng nhỏ</span>
                        <div className="seg" role="group" aria-label="Chỗ đặt dòng nhỏ (MV OFFICIAL)">
                          {([[false, 'Trên tên bài'], [true, 'Dưới tên ca sĩ']] as [boolean, string][]).map(([v, l]) => (
                            <button key={l} aria-pressed={!!d.style.kickerBelow === v} className={!!d.style.kickerBelow === v ? 'on' : ''}
                              onClick={() => setStyle('kickerBelow', v)}>{l}</button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </fieldset>
              {!ro && (
                <AiSuggest rec={rec} design={d} assets={assets} fontsOk={fontsOk} basis={basis} check={checkDesign} sceneFor={sceneFor}
                  onApply={(nd) => update(() => nd)} onRun={(ai) => setRec((old) => (old ? { ...old, ai } : old))}
                  onCut={(r) => r.background.url === bgUrlRef.current && setRec((old) => (old ? { ...old, cutout: r.cutout } : old))} />
              )}
              <fieldset disabled={ro} className="plain">
                <details className="card more">
                  <summary><h3>Tùy chỉnh thêm</h3><span className="muted small">cỡ chữ, giãn dòng, trang trí, font riêng, logo (kiểu từng từ / xếp dòng tên bài: mục Nội dung)</span></summary>
                  <Slider label="Cỡ chữ" min={0.7} max={1.3} value={d.style.textScale} onChange={(v) => setStyle('textScale', v, 'slider:textScale')} />
                  <Slider label="Giãn dòng" min={0} max={3} value={d.style.lineGap} onChange={(v) => setStyle('lineGap', v, 'slider:lineGap')}
                    title="Khoảng cách giữa các dòng chữ — 0: sát nhau nhưng không chồng lên nhau" />
                  <Slider label="Độ sáng chữ" min={0} max={1.5} value={d.style.glow} onChange={(v) => setStyle('glow', v, 'slider:glow')} />
                  <Slider label="Làm tối nền sau chữ" min={0} max={0.8} value={d.style.shade} onChange={(v) => setStyle('shade', v, 'slider:shade')} />
                  <Slider label="Viền chữ" min={0} max={1} value={d.style.outline ?? 0} onChange={(v) => setStyle('outline', v, 'slider:outline')}
                    title="Viền tối quanh nét chữ — chữ rõ trên nền sáng hoặc rối (kiểu áp phích). 0 = không viền" />
                  <Slider label="Bóng đổ" min={0} max={1} value={d.style.dropShadow ?? 0} onChange={(v) => setStyle('dropShadow', v, 'slider:dropShadow')}
                    title="Bóng tối lệch xuống dưới chữ, chữ nổi khối. 0 = không có" />
                  <div className="checks-row">
                    <label className="inline"><input type="checkbox" checked={d.style.sparkle} onChange={(e) => setStyle('sparkle', e.target.checked)} /> Ngôi sao</label>
                    {d.template !== 'album' && <label className="inline"><input type="checkbox" checked={d.style.swash} onChange={(e) => setStyle('swash', e.target.checked)} /> Nét lượn</label>}
                    <label className="inline"><input type="checkbox" checked={d.style.rules} onChange={(e) => setStyle('rules', e.target.checked)} /> Gạch hai bên</label>
                  </div>
                  <div className="row">
                    <span className="lbl">Logo</span>
                    <div className="seg">
                      {([['auto', 'Theo chữ'], ['left', 'Trái'], ['right', 'Phải'], ['none', 'Ẩn']] as [LogoPos, string][]).map(([v, l]) => (
                        <button key={v} aria-pressed={d.style.logo === v} className={d.style.logo === v ? 'on' : ''} onClick={() => setStyle('logo', v)}>{l}</button>
                      ))}
                    </div>
                  </div>
                  <FontPicker label="Chữ in hoa" list={SERIF_FONTS} value={d.style.serif} upper sample={fontSample.serif} onChange={(v) => setStyle('serif', v)} />
                  <FontPicker label="Chữ viết tay" list={SCRIPT_FONTS} value={d.style.script} sample={fontSample.script} onChange={(v) => setStyle('script', v)} />
                  <FontPicker label="Dòng nhỏ / danh sách" list={CAPS_FONTS} value={d.style.caps} upper sample={fontSample.caps} onChange={(v) => setStyle('caps', v)} />
                  <div className="row">
                    <button className="ghost small" onClick={resetText}>Chữ về chỗ chuẩn</button>
                    <button className="ghost small" onClick={() => update((x) => ({ ...x, style: { ...DEFAULT_STYLE }, offset: { x: 0, y: 0 }, moves: {}, bg: { zoom: 1, x: 0, y: 0 } }))}>Về mặc định</button>
                    {auth.isAdmin && <SaveTemplate design={d} />}
                  </div>
                </details>
              </fieldset>
            </div>

            <div className="tab-body" role="tabpanel" id="panel-image" aria-labelledby="tab-image" hidden={tab !== 'image'}>
              <PersonCard rec={rec} d={d} seg={seg} ro={ro} update={update} onRec={onRec} serialRec={serialRec} source={source}
                guides={guides} setGuides={setGuides} onReplaceBg={replaceBg} bgBusy={busy === 'bg'} onSourceChanged={sourceChanged}
                onMoveMode={(m) => {
                  setMode(m)
                  stageEl.current?.focus()
                }}
                onCut={(r) => setRec((old) => (old ? { ...old, cutout: r.cutout } : old))} />
            </div>
          </aside>
        )}
      </main>
    </div>
  )
}

/** (quản trị) Lưu phong cách thiết kế đang mở làm "Mẫu của kênh" — máy chủ chỉ giữ phong cách, bỏ chữ / ảnh riêng. */
function SaveTemplate({ design }: { design: Design }) {
  const toast = useToast()
  const save = async () => {
    const name = window.prompt('Tên mẫu của kênh (vd. "MV tím phòng trà"). Mẫu chỉ giữ loại mẫu, bên chữ, tông màu, font, cỡ chữ, trang trí, logo — không giữ tên bài, ca sĩ, ảnh.')
    if (!name?.trim()) return
    try {
      await thumbApi.addTemplate(name.trim(), design, window.confirm('Đặt làm mẫu mặc định khi tạo ảnh bìa mới?'))
      toast(`Đã lưu mẫu "${name.trim()}"`, 'ok')
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  return <button className="ghost small" onClick={save} title="Chỉ quản trị">Lưu làm mẫu của kênh…</button>
}

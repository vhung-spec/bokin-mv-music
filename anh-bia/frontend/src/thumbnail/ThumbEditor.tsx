import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { StaticCanvas } from 'fabric'
import { ApiError } from '../api'
import { UserMenu, useAuth } from '../auth'
import { timeAgo, useDebounced, useToast } from '../util'
import { CAPS_FONTS, DEFAULT_LOGO, FONT_PAIRS, SCRIPT_FONTS, SERIF_FONTS, THEMES, designFonts, ensureFonts, fontsLoaded } from './engine/brand'
import type { ThemeId } from './engine/brand'
import { DEFAULT_PERSON, DEFAULT_STYLE, H, TEMPLATE_LABELS, W, defaultDesign, parseTracks, splitTitle, titleText } from './engine/design'
import type { Design, LogoPos, Side, TemplateId } from './engine/design'
import { bgRect, createCanvas, drawXf, exportJpeg, isSwapped, makePerson, maskBox, personMap, personXf, renderDesign, suggestSide, suggestTheme, TIMESTAMP_ZONE } from './engine/render'
import type { Assets, Box, LayoutInfo, Src } from './engine/render'
import { sceneCanvas } from './engine/scenes'
import FontPicker from './FontPicker'
import { runChecks } from './engine/checks'
import type { Catalog, Issue } from './engine/checks'
import { loadImage, thumbApi } from './thumbApi'
import type { SegStatus, ThumbRecord } from './thumbApi'
import TitleEditor, { splitAlbum } from './TitleEditor'
import AiSuggest from './AiSuggest'
import PersonCard from './PersonCard'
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

const MODE_LABEL = { text: 'khối chữ', bg: 'ảnh nền', person: 'ca sĩ' } as const

const kb = (n: number) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(2)} MB` : `${Math.round(n / 1024)} KB`)

const sameJson = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b)
/** bản ghi mới từ máy chủ: giữ thiết kế đang sửa ở máy; mảng faces không đổi thì giữ nguyên (khỏi vẽ lại) */
const mergeRec = (old: ThumbRecord | null, r: ThumbRecord): ThumbRecord =>
  old ? { ...r, design: old.design, faces: sameJson(old.faces, r.faces) ? old.faces : r.faces } : r
const stashKey = (id: string) => `anhbia-chua-luu:${id}`

export default function ThumbEditor({ id }: { id: string }) {
  const toast = useToast()
  const auth = useAuth()
  const [rec, setRec] = useState<ThumbRecord | null>(null)
  const [design, setDesign] = useState<Design | null>(null)
  const designRef = useRef<Design | null>(null)
  const [err, setErr] = useState('')
  const [fontTick, setFontTick] = useState(0)
  const [bg, setBg] = useState<HTMLImageElement | null>(null)
  const [logo, setLogo] = useState<HTMLImageElement | null>(null)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [yt, setYt] = useState<{ configured: boolean; status: string } | null>(null)
  const [info, setInfo] = useState<LayoutInfo | null>(null)
  const [issues, setIssues] = useState<Issue[]>([])
  const [mode, setMode] = useState<'text' | 'bg' | 'person'>('text')
  const [guides, setGuides] = useState(true)
  const [busy, setBusy] = useState('')
  const [size, setSize] = useState<1920 | 1280>(1920)
  const [ytVideo, setYtVideo] = useState('')
  const [conflict, setConflict] = useState(false)
  const [suggest, setSuggest] = useState<{ side: Side; theme: ThemeId } | null>(null)
  const [seg, setSeg] = useState<SegStatus | null>(null)
  const [mask, setMask] = useState<HTMLImageElement | null>(null)
  const [backdrop, setBackdrop] = useState<HTMLImageElement | null>(null)
  const personEl = useRef<HTMLCanvasElement>(null)
  const autoCut = useRef(false)
  const canvasEl = useRef<HTMLCanvasElement>(null)
  const phoneEl = useRef<HTMLCanvasElement>(null)
  const tinyEl = useRef<HTMLCanvasElement>(null)
  const fc = useRef<StaticCanvas | null>(null)
  const revRef = useRef(0)
  const saving = useRef<Promise<unknown>>(Promise.resolve())
  const inflight = useRef(0)
  const conflictRef = useRef(false)
  const bgFile = useRef<HTMLInputElement>(null)
  const stageEl = useRef<HTMLDivElement>(null)
  const ro = !auth.canEdit

  // ---------- nạp dữ liệu
  useEffect(() => {
    let dead = false
    thumbApi.get(id).then((r) => {
      if (dead) return
      revRef.current = r.rev
      setRec(r)
      loadImage(r.background.url).then((im) => !dead && setBg(im)).catch((e) => setErr(e.message))
    }).catch((e) => setErr(e.message))
    ensureFonts().then(() => !dead && setFontTick((t) => t + 1))
    thumbApi.brand().then((b) => loadImage(b.logo_url || DEFAULT_LOGO)).catch(() => loadImage(DEFAULT_LOGO))
      .then((im) => !dead && setLogo(im)).catch(() => setLogo(null))
    thumbApi.catalog().then((c) => !dead && setCatalog(c)).catch(() => setCatalog(null))
    thumbApi.youtubeStatus().then((s) => !dead && setYt(s)).catch(() => setYt(null))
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
    if (!maskUrl) setMask(null)
    else loadImage(maskUrl).then((im) => !dead && setMask(im)).catch(() => !dead && setMask(null))
    return () => {
      dead = true
    }
  }, [maskUrl])
  const backdropUrl = rec?.backdrop?.url ?? null
  useEffect(() => {
    let dead = false
    if (!backdropUrl) setBackdrop(null)
    else loadImage(backdropUrl).then((im) => !dead && setBackdrop(im)).catch(() => !dead && setBackdrop(null))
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
      thumbApi.get(id).then((r) => {
        fails = 0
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
  useEffect(() => {
    if (mode === 'person' && !swapped) setMode('text')
  }, [mode, swapped])

  // thiết kế: mở bản đã lưu, hoặc tạo mặc định theo gợi ý (mặt ca sĩ → bên chữ, màu nền → tông)
  useEffect(() => {
    if (!rec || !bg || designRef.current) return
    const side = suggestSide(rec.faces)
    const theme = suggestTheme(bg, side)
    setSuggest({ side, theme })
    const base = defaultDesign({ title: rec.hints?.title || rec.name, singer: rec.hints?.singer, composer: rec.hints?.composer, side, theme })
    let d = rec.design ? migrate(rec.design, base) : base
    let restored = false
    try {
      const st = JSON.parse(sessionStorage.getItem(stashKey(id)) || 'null')
      if (st && st.rev === rec.rev && Date.now() - st.at < 24 * 3600e3 && auth.canEdit) {
        d = migrate(st.design, base)
        restored = true
      }
    } catch {
      /* bỏ qua */
    }
    sessionStorage.removeItem(stashKey(id))
    designRef.current = d
    setDesign(d)
    if ((!rec.design || restored) && auth.canEdit) save.call(d)
    if (restored) toast('Đã khôi phục thay đổi chưa kịp lưu lần trước', 'ok')
  }, [rec, bg])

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

  useEffect(() => {
    if (!fc.current || !design || !fontsOk) return
    const raf = requestAnimationFrame(() => {
      if (!fc.current) return
      const li = renderDesign(fc.current, design, assets)
      setInfo(li)
      const sw = isSwapped(design, assets)
      const pm = mask && bg ? personMap(mask, bg, design.bg, personXf(design, bg, personBox, sw)) : null
      const lumaImg = sw ? assets.backdrop! : bg
      setIssues(runChecks(design, li, catalog,
        lumaImg && li.block ? bgLuma(lumaImg, design, li.block, sw, person ? design.person.dim : 0) : null, pm))

      for (const [el, label] of [[phoneEl.current, true], [tinyEl.current, false]] as const) {
        if (!el || !canvasEl.current) continue
        const ctx = el.getContext('2d')
        if (!ctx) continue
        ctx.imageSmoothingQuality = 'high'
        ctx.drawImage(canvasEl.current, 0, 0, el.width, el.height)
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
    return () => cancelAnimationFrame(raf)
  }, [design, assets, fontsOk, fontTick, catalog, mask])

  // khung xem vùng ca sĩ (bật "Hiện khung mặt / ca sĩ / vùng giờ")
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

  // ---------- lưu tự động (tuần tự, chống ghi đè)
  const doSave = useCallback((d: Design) => {
    if (conflictRef.current) return
    inflight.current++
    saving.current = saving.current.then(() => conflictRef.current ? null : thumbApi.save(id, { design: d, base_rev: revRef.current })
      .then((r) => {
        revRef.current = r.rev
        setRec((old) => mergeRec(old, r))
      })
      .catch((e: ApiError) => {
        if (e.status === 409) {
          conflictRef.current = true
          setConflict(true)
          toast('Ảnh bìa vừa được người khác sửa — đã dừng tự lưu. Bấm "Tải lại" để xem bản mới.', 'error')
        } else {
          // hết phiên đăng nhập / mất mạng: giữ thiết kế trong tab, mở lại (sau khi đăng nhập) sẽ khôi phục
          sessionStorage.setItem(stashKey(id), JSON.stringify({ design: d, rev: revRef.current, at: Date.now() }))
          toast(`Chưa lưu được: ${e.message}`, 'error')
        }
      })
      .finally(() => {
        inflight.current--
      }))
  }, [id])
  const save = useDebounced<Design>(doSave, 800)
  /** Việc làm tăng rev ở máy chủ (xuất, đổi nền...): chạy sau các lần lưu đang chờ; lần lưu sau chờ nó xong, dùng rev
   *  mới -> không báo xung đột giả, không ghi đè thiết kế mới hơn. */
  const serial = <T,>(fn: () => Promise<T>): Promise<T> => {
    save.flush()
    const p = saving.current.then(fn)
    saving.current = p.catch(() => {})
    return p
  }
  /** như serial, cho thao tác trả về bản ghi: nhận rev hiện tại, cập nhật rev ngay khi xong (trước lần lưu kế tiếp) */
  const serialRec = (fn: (rev: number) => Promise<ThumbRecord>): Promise<ThumbRecord> => serial(async () => {
    const r = await fn(revRef.current)
    revRef.current = r.rev
    return r
  })
  // đóng tab / tải lại khi còn thay đổi chưa lưu: hỏi lại
  useEffect(() => {
    const f = (e: BeforeUnloadEvent) => {
      if (conflictRef.current) return
      if (save.pending() || inflight.current > 0) {
        save.flush()
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', f)
    return () => window.removeEventListener('beforeunload', f)
  }, [save])

  const update = (fn: (d: Design) => Design) => {
    if (!designRef.current || ro) return
    const n = fn(designRef.current)
    designRef.current = n
    setDesign(n)
    save.call(n)
  }
  const setField = <K extends keyof Design['fields']>(k: K, v: Design['fields'][K]) => update((d) => ({ ...d, fields: { ...d.fields, [k]: v } }))
  const setStyle = <K extends keyof Design['style']>(k: K, v: Design['style'][K]) => update((d) => ({ ...d, style: { ...d.style, [k]: v } }))
  const setTemplate = (t: TemplateId) => update((d) => {
    if (d.template === t) return d
    const toAlbum = t === 'album', fromAlbum = d.template === 'album'
    const title = toAlbum === fromAlbum ? d.fields.title
      : toAlbum ? splitAlbum('Tình Ca Xưa') : splitTitle(rec?.hints?.title || rec?.name || titleText(d.fields.title))
    return { ...d, template: t, fields: { ...d.fields, title } }
  })

  // ---------- kéo khối chữ / ảnh nền trên khung xem trước
  const drag = useRef<{ x: number; y: number } | null>(null)
  const onDown = (e: React.PointerEvent) => {
    if (ro) return
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    drag.current = { x: e.clientX, y: e.clientY }
  }
  const onMove = (e: React.PointerEvent) => {
    if (!drag.current || !canvasEl.current) return
    const k = W / canvasEl.current.clientWidth
    const dx = (e.clientX - drag.current.x) * k, dy = (e.clientY - drag.current.y) * k
    drag.current = { x: e.clientX, y: e.clientY }
    nudge(dx, dy)
  }
  /** dời khối chữ (chế độ chữ) hoặc phần ảnh nền đang thấy (chế độ nền) dx, dy điểm ảnh của khung 1920×1080 */
  const nudge = (dx: number, dy: number) => {
    if (ro) return
    if (mode === 'text') {
      update((d) => ({ ...d, offset: { x: Math.round(d.offset.x + dx), y: Math.round(d.offset.y + dy) } }))
    } else if (mode === 'person') {
      update((d) => ({ ...d, person: { ...d.person, x: Math.round(d.person.x + dx), y: Math.round(d.person.y + dy) } }))
    } else if (bg) {
      update((d) => {
        const r = bgRect(bg, d.bg)
        const sx = (r.w - W) / 2, sy = (r.h - H) / 2
        const cl = (v: number) => Math.max(-1, Math.min(1, v))
        return { ...d, bg: { ...d.bg, x: sx > 1 ? cl(d.bg.x - dx / sx) : 0, y: sy > 1 ? cl(d.bg.y - dy / sy) : 0 } }
      })
    }
  }
  const onUp = () => {
    drag.current = null
  }
  // bàn phím: bấm vào khung xem trước rồi dùng phím mũi tên (Shift = bước lớn); Home = khối chữ về chỗ chuẩn
  const onKey = (e: React.KeyboardEvent) => {
    const step = e.shiftKey ? 60 : 10
    const dir: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
    if (dir[e.key]) {
      e.preventDefault()
      nudge(dir[e.key][0] * step, dir[e.key][1] * step)
    } else if (e.key === 'Home' && mode === 'text') {
      e.preventDefault()
      update((x) => ({ ...x, offset: { x: 0, y: 0 } }))
    } else if (e.key === 'Home' && mode === 'person') {
      e.preventDefault()
      update((x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1, flip: false } }))
    } else if (mode === 'person' && ['+', '=', '-', '_'].includes(e.key)) {
      e.preventDefault()
      const k = e.key === '+' || e.key === '=' ? 1.05 : 1 / 1.05
      update((x) => ({ ...x, person: { ...x.person, scale: Math.max(0.5, Math.min(2, Math.round(x.person.scale * k * 100) / 100)) } }))
    } else if (e.key === 't' || e.key === 'b') {
      setMode(e.key === 't' ? 'text' : 'bg')
    } else if (e.key === 'c' && swapped) {
      setMode('person')
    }
  }

  // ---------- thao tác
  const onRec = (r: ThumbRecord) => {
    revRef.current = r.rev
    setRec((old) => mergeRec(old, r))
  }
  const renameTo = async (name: string) => {
    if (!rec || !name.trim() || name === rec.name) return
    try {
      const r = await thumbApi.save(id, { name: name.trim() })
      revRef.current = r.rev
      setRec((old) => mergeRec(old, r))
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  const replaceBg = async (f: File) => {
    setBusy('bg')
    try {
      const r = await serialRec((rev) => thumbApi.background(id, f, rev))
      setRec((old) => mergeRec(old, r))
      setBg(await loadImage(r.background.url))
      update((d) => ({ ...d, bg: { zoom: 1, x: 0, y: 0 } }))
      toast('Đã đổi ảnh nền', 'ok')
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
      if (bgFile.current) bgFile.current.value = ''
    }
  }
  const doExport = async (themes?: ThemeId[]) => {
    if (!designRef.current || !bg || !fontsOk || !info) return
    if (conflictRef.current) return toast('Ảnh bìa vừa được người khác sửa — bấm "Tải lại" trước khi xuất', 'error')
    if (issues.some((i) => i.level === 'error')) return toast(issues.find((i) => i.level === 'error')!.text, 'error')
    setBusy('export')
    try {
      // vẽ bản xuất trên khung riêng (không đụng khung đang xem); chờ các lần lưu dở xong, gửi kèm rev để không
      // ghi đè thiết kế người khác vừa sửa
      const { made, last, list } = await serial(async () => {
        const cur = designRef.current!
        await ensureFonts(designFonts(cur.style))
        const list = themes ?? [cur.theme]
        const made: number[] = []
        let last: string | null = null
        const off = createCanvas(document.createElement('canvas'))
        try {
          for (const t of list) {
            const d = { ...cur, theme: t }
            renderDesign(off, d, assets)
            const blob = await exportJpeg(off, size)
            // "Xuất 3 tông màu": chỉ lưu thiết kế kèm từng phiên bản, thiết kế đang dùng giữ nguyên tông
            const r = await thumbApi.export(id, blob, d, revRef.current, !!themes)
            revRef.current = r.thumbnail.rev
            setRec((old) => mergeRec(old, r.thumbnail))
            last = r.version.download_url
            made.push(r.version.n)
          }
        } finally {
          off.dispose()
        }
        return { made, last, list }
      })
      toast(made.length > 1 ? `Đã xuất v${made[0]}–v${made[made.length - 1]} (${list.map((t) => THEMES[t].label).join(', ')})` : `Đã xuất v${made[0]}`, 'ok')
      if (last && made.length === 1) {
        const a = document.createElement('a')
        a.href = last
        a.download = ''
        document.body.appendChild(a)
        a.click()
        a.remove()
      }
    } catch (e: any) {
      if (e?.status === 409) {
        conflictRef.current = true
        setConflict(true)
      }
      toast(e.message, 'error')
    } finally {
      setBusy('')
    }
  }
  const duplicate = async () => {
    save.flush()
    await saving.current
    if (conflictRef.current) return toast('Ảnh bìa vừa được người khác sửa — bấm "Tải lại" trước', 'error')
    try {
      const r = await thumbApi.duplicate(id)
      window.location.hash = `#/sua/${r.id}`
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  const setYoutube = async () => {
    if (!ytVideo.trim()) return toast('Dán link hoặc mã video YouTube', 'error')
    setBusy('yt')
    try {
      const r = await thumbApi.setYoutube(id, ytVideo.trim())
      toast(r.message, 'ok')
      thumbApi.get(id).then((x) => setRec((old) => mergeRec(old, x))).catch(() => {})
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
    }
  }

  // mẫu chữ trong ô chọn font: lấy chính chữ trên ảnh bìa
  const fontSample = useMemo(() => {
    const words = design?.fields.title.flat() ?? []
    const of = (st: string) => words.filter((w) => w.style === st).map((w) => w.text).join(' ')
    return {
      serif: of('serif') || 'Cõi Về',
      script: of('script') || 'Một Đi Về',
      caps: (design?.template === 'mv-credit' ? design.fields.composer : design?.fields.singer) || 'Trịnh Công Sơn',
    }
  }, [design?.fields.title, design?.template, design?.fields.singer, design?.fields.composer])
  const songTitles = useMemo(() => (catalog?.songs ?? []).map((s) => s.title), [catalog])
  const tracksText = design?.fields.tracks.join('\n') ?? ''

  if (err) return <div className="center-msg error">{err} <a href="#/">← Danh sách ảnh bìa</a></div>
  const d = design
  const box = (b: Box) => ({ left: pct(b.x / W), top: pct(b.y / H), width: pct(b.w / W), height: pct(b.h / H) })
  const errors = issues.filter((i) => i.level !== 'info').length

  return (
    <div className="thumb-page">
      <header className="topbar">
        <a className="btn ghost" href="#/">← Ảnh bìa</a>
        <input className="thumb-name" defaultValue={rec?.name ?? ''} key={rec?.id} disabled={ro}
          onBlur={(e) => renameTo(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()} />
        <span className="grow" />
        {conflict && <span className="error small">Ảnh bìa vừa được người khác sửa. <button onClick={() => window.location.reload()}>Tải lại</button></span>}
        {!ro && <button className="ghost" onClick={duplicate} title="Tạo bản sao để làm biến thể khác">Nhân bản</button>}
        {!ro && <button className="primary" disabled={!!busy || !d || !fontsOk || !info || conflict} onClick={() => doExport()}>{busy === 'export' ? 'Đang xuất…' : `Xuất JPG ${size}×${size === 1920 ? 1080 : 720}`}</button>}
        <UserMenu compact />
      </header>

      <main className="thumb-main">
        <section className="thumb-stage">
          <div className="stage-tools">
            <div className="seg">
              <button aria-pressed={mode === 'text'} className={mode === 'text' ? 'on' : ''} onClick={() => setMode('text')} title="Kéo trên ảnh (hoặc bấm vào ảnh rồi dùng phím mũi tên) để dời cả khối chữ">✥ Dời khối chữ</button>
              <button aria-pressed={mode === 'bg'} className={mode === 'bg' ? 'on' : ''} onClick={() => setMode('bg')} title="Kéo trên ảnh để chọn phần ảnh nền (cần phóng > 100%)">🖼 Dời ảnh nền</button>
              <button aria-pressed={mode === 'person'} className={mode === 'person' ? 'on' : ''} disabled={!swapped} onClick={() => setMode('person')}
                title={swapped ? 'Kéo trên ảnh để dời ca sĩ; phím + / − đổi cỡ' : 'Ghép ca sĩ lên nền mới (thẻ "Ca sĩ") để dời được ca sĩ'}>👤 Dời ca sĩ</button>
            </div>
            {mode === 'person' && d ? (
              <>
                <label className="inline small">Cỡ ca sĩ
                  <input type="range" min={0.5} max={2} step={0.01} value={d.person.scale} disabled={ro}
                    onChange={(e) => update((x) => ({ ...x, person: { ...x.person, scale: Number(e.target.value) } }))} />
                  <span>{pct(d.person.scale)}</span>
                </label>
                <label className="inline small"><input type="checkbox" checked={d.person.flip} disabled={ro}
                  onChange={(e) => update((x) => ({ ...x, person: { ...x.person, flip: e.target.checked } }))} /> Lật ngang</label>
                <button className="ghost small" disabled={ro} onClick={() => update((x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1, flip: false } }))}>Ca sĩ về chỗ cũ</button>
              </>
            ) : (
              <>
                <label className="inline small">Phóng ảnh nền
                  <input type="range" min={1} max={3} step={0.01} value={d?.bg.zoom ?? 1} disabled={ro}
                    onChange={(e) => update((x) => ({ ...x, bg: { ...x.bg, zoom: Number(e.target.value) } }))} />
                  <span>{pct(d?.bg.zoom ?? 1)}</span>
                </label>
                <button className="ghost small" disabled={ro} onClick={() => update((x) => ({ ...x, offset: { x: 0, y: 0 } }))}>Khối chữ về chỗ chuẩn</button>
              </>
            )}
            <span className="grow" />
            <label className="inline small"><input type="checkbox" checked={guides} onChange={(e) => setGuides(e.target.checked)} /> Hiện khung mặt / ca sĩ / vùng giờ</label>
          </div>
          <div ref={stageEl} className={`stage ${mode}`} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerCancel={onUp}
            tabIndex={ro ? -1 : 0} onKeyDown={onKey} role="application"
            aria-label={`Khung xem trước ảnh bìa. Phím mũi tên dời ${MODE_LABEL[mode]} (Shift: bước lớn), T: dời chữ, B: dời nền, C: dời ca sĩ, + / −: cỡ ca sĩ, Home: về chỗ chuẩn`}>
            <canvas ref={canvasEl} />
            {guides && info && (
              <div className="guides">
                <canvas ref={personEl} className="g-person" width={640} height={360} />
                {info.faces.map((f, i) => <div key={i} className="g-face" style={box(f)}><span>mặt ca sĩ</span></div>)}
                <div className="g-time" style={box(TIMESTAMP_ZONE)}><span>giờ video</span></div>
              </div>
            )}
            {(!fontsOk || !d) && <div className="stage-wait">Đang tải font và ảnh nền…</div>}
            {!ro && <div className="key-hint">← ↑ → ↓ dời {MODE_LABEL[mode]} · Shift: bước lớn · T / B{swapped ? ' / C' : ''}: chữ / nền{swapped ? ' / ca sĩ' : ''}{mode === 'person' ? ' · + / −: cỡ ca sĩ' : ''} · Home: về chỗ chuẩn</div>}
          </div>
          <div className="previews">
            <figure>
              <canvas ref={phoneEl} width={360} height={202} />
              <figcaption>Điện thoại (360×202)</figcaption>
            </figure>
            <figure>
              <canvas ref={tinyEl} width={168} height={94} />
              <figcaption>Cột "Video tiếp theo" (168×94)</figcaption>
            </figure>
            <div className="checks">
              <h4>Kiểm tra {issues.length === 0 ? <span className="tag green">Ổn</span> : <span className={`tag ${errors ? 'amber' : ''}`}>{issues.length}</span>}</h4>
              {issues.length === 0 && <p className="muted small">Không thấy lỗi: chữ không đè mặt, không chạm vùng giờ video, đúng danh mục.</p>}
              <ul>
                {issues.map((it, i) => (
                  <li key={i} className={it.level}>
                    <span>{it.level === 'error' ? '⛔' : it.level === 'warn' ? '⚠️' : 'ℹ️'} {it.text}</span>
                    {it.fix && !ro && <button className="small" onClick={() => update(it.fix!.apply)}>{it.fix.label}</button>}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        {d && (
          <aside className="thumb-panel">
            {!ro && rec && (
              <AiSuggest rec={rec} design={d} assets={assets} fontsOk={fontsOk}
                onApply={(nd) => update(() => nd)} onRun={(ai) => setRec((old) => (old ? { ...old, ai } : old))} />
            )}
            <fieldset disabled={ro}>
              <div className="card">
                <h3>Mẫu</h3>
                <div className="seg wrap">
                  {(Object.keys(TEMPLATE_LABELS) as TemplateId[]).map((t) => (
                    <button key={t} className={d.template === t ? 'on' : ''} onClick={() => setTemplate(t)}>{TEMPLATE_LABELS[t]}</button>
                  ))}
                </div>
                <div className="row">
                  <span className="lbl">Chữ bên</span>
                  <div className="seg">
                    <button aria-pressed={d.side === 'left'} className={d.side === 'left' ? 'on' : ''} onClick={() => update((x) => ({ ...x, side: 'left', offset: { x: 0, y: 0 } }))}>Trái</button>
                    <button aria-pressed={d.side === 'right'} className={d.side === 'right' ? 'on' : ''} onClick={() => update((x) => ({ ...x, side: 'right', offset: { x: 0, y: 0 } }))}>Phải</button>
                  </div>
                  {suggest && rec?.faces.length ? <span className="muted small">gợi ý: {suggest.side === 'right' ? 'phải' : 'trái'} (mặt ca sĩ bên {suggest.side === 'right' ? 'trái' : 'phải'})</span> : null}
                </div>
                <div className="row">
                  <span className="lbl">Tông màu</span>
                  {(Object.keys(THEMES) as ThemeId[]).map((t) => (
                    <button key={t} className={`swatch ${d.theme === t ? 'on' : ''}`} style={{ background: THEMES[t].swatch }} onClick={() => update((x) => ({ ...x, theme: t }))}>
                      {THEMES[t].label}
                    </button>
                  ))}
                </div>
                {suggest && <div className="muted small">Gợi ý theo màu nền: {THEMES[suggest.theme].label}</div>}
              </div>

              <div className="card">
                <h3>Chữ</h3>
                {d.template === 'album' ? (
                  <>
                    <label>Chữ nhỏ phía trên<input value={d.fields.albumLabel} onChange={(e) => setField('albumLabel', e.target.value)} placeholder="Album" /></label>
                    <label className="block">Tiêu đề album</label>
                    <TitleEditor album value={d.fields.title} onChange={(v) => setField('title', v)} placeholder="Tình Ca Xưa" suggestions={songTitles} />
                    <label>Dòng phụ<input value={d.fields.subtitle} onChange={(e) => setField('subtitle', e.target.value)} placeholder="PHỐI MỚI AI TUYỆT ĐỈNH" /></label>
                    <label>Danh sách bài <span className="muted small">(mỗi dòng một bài; dán mô tả YouTube có mốc giờ cũng được)</span>
                      <textarea rows={9} value={tracksText}
                        onChange={(e) => setField('tracks', e.target.value.normalize('NFC').split('\n'))}
                        onPaste={(e) => {
                          const txt = e.clipboardData.getData('text')
                          if (!txt.includes('\n')) return
                          e.preventDefault()
                          // dán nhiều dòng: thay đúng phần đang bôi đen (Ctrl+A rồi dán = thay cả danh sách)
                          const el = e.currentTarget, v = el.value
                          const before = v.slice(0, el.selectionStart).split('\n').filter((t) => t.trim())
                          const after = v.slice(el.selectionEnd).split('\n').filter((t) => t.trim())
                          setField('tracks', [...before, ...parseTracks(txt.normalize('NFC')), ...after])
                        }} />
                    </label>
                    <div className="row">
                      <span className="lbl">Số cột</span>
                      <div className="seg">
                        {(['auto', 1, 2] as const).map((c) => (
                          <button key={String(c)} className={d.fields.columns === c ? 'on' : ''} onClick={() => setField('columns', c)}>{c === 'auto' ? 'Tự động' : `${c} cột`}</button>
                        ))}
                      </div>
                      <button className="ghost small" onClick={() => setField('tracks', parseTracks(d.fields.tracks.join('\n')))} title="Bỏ mốc giờ, số thứ tự, dòng trống">Làm sạch</button>
                    </div>
                    <div className="muted small">{d.fields.tracks.filter((t) => t.trim()).length} bài{info?.trackCols ? ` · ${info.trackCols} cột` : ''}</div>
                  </>
                ) : (
                  <>
                    {d.template === 'mv' && <label>Dòng nhỏ phía trên<input value={d.fields.kicker} onChange={(e) => setField('kicker', e.target.value)} placeholder="MV OFFICIAL" /></label>}
                    <label className="block">Tên bài</label>
                    <TitleEditor value={d.fields.title} onChange={(v) => setField('title', v)} placeholder="Giọt nước mắt ngà" suggestions={songTitles} />
                    {d.template === 'mv' ? (
                      <label>Ca sĩ<input value={d.fields.singer} list="thumb-singers" onChange={(e) => setField('singer', e.target.value.normalize('NFC'))} placeholder="Thúy Lan" /></label>
                    ) : (
                      <>
                        <div className="grid-credit">
                          <label>Chữ dẫn<input value={d.fields.creditLabel} onChange={(e) => setField('creditLabel', e.target.value)} /></label>
                          <label>Nhạc sĩ<input value={d.fields.composer} list="thumb-composers" onChange={(e) => setField('composer', e.target.value.normalize('NFC'))} placeholder="Anh Bằng" /></label>
                        </div>
                        <label>Dòng nhỏ phía dưới<input value={d.fields.kicker} onChange={(e) => setField('kicker', e.target.value)} placeholder="MV OFFICIAL" /></label>
                      </>
                    )}
                  </>
                )}
                <datalist id="thumb-singers">{catalog?.singers.map((s) => <option key={s} value={s} />)}</datalist>
                <datalist id="thumb-composers">{catalog?.composers.map((s) => <option key={s} value={s} />)}</datalist>
              </div>

              {rec && <PersonCard rec={rec} d={d} seg={seg} update={update} onRec={onRec} serialRec={serialRec} source={source}
                onMoveMode={() => {
                  setMode('person')
                  stageEl.current?.focus()
                }}
                onCut={(r) => setRec((old) => (old ? { ...old, cutout: r.cutout } : old))} />}

              <div className="card">
                <h3>Tinh chỉnh</h3>
                <Slider label="Cỡ chữ" min={0.7} max={1.3} value={d.style.textScale} onChange={(v) => setStyle('textScale', v)} />
                <Slider label="Giãn dòng" min={0} max={3} value={d.style.lineGap} onChange={(v) => setStyle('lineGap', v)}
                  title="Khoảng cách giữa các dòng chữ — 0: sát nhau nhưng không chồng lên nhau" />
                <Slider label="Độ sáng chữ" min={0} max={1.5} value={d.style.glow} onChange={(v) => setStyle('glow', v)} />
                <Slider label="Làm tối nền sau chữ" min={0} max={0.8} value={d.style.shade} onChange={(v) => setStyle('shade', v)} />
                <div className="checks-row">
                  <label className="inline"><input type="checkbox" checked={d.style.sparkle} onChange={(e) => setStyle('sparkle', e.target.checked)} /> Ngôi sao</label>
                  {d.template !== 'album' && <label className="inline"><input type="checkbox" checked={d.style.swash} onChange={(e) => setStyle('swash', e.target.checked)} /> Nét lượn</label>}
                  <label className="inline"><input type="checkbox" checked={d.style.rules} onChange={(e) => setStyle('rules', e.target.checked)} /> Gạch hai bên</label>
                </div>
                <div className="row">
                  <span className="lbl">Logo</span>
                  <div className="seg">
                    {([['auto', 'Theo chữ'], ['left', 'Trái'], ['right', 'Phải'], ['none', 'Ẩn']] as [LogoPos, string][]).map(([v, l]) => (
                      <button key={v} className={d.style.logo === v ? 'on' : ''} onClick={() => setStyle('logo', v)}>{l}</button>
                    ))}
                  </div>
                </div>
                <div className="row"><span className="lbl">Bộ font phối sẵn</span></div>
                <div className="font-pairs">
                  {FONT_PAIRS.map((p) => {
                    const on = d.style.serif === p.serif && d.style.script === p.script && d.style.caps === p.caps
                    return <button key={p.label} className={`small ${on ? 'on' : 'ghost'}`} aria-pressed={on}
                      onClick={() => update((x) => ({ ...x, style: { ...x.style, serif: p.serif, script: p.script, caps: p.caps } }))}>{p.label}</button>
                  })}
                </div>
                <FontPicker label="Chữ in hoa" list={SERIF_FONTS} value={d.style.serif} upper sample={fontSample.serif} onChange={(v) => setStyle('serif', v)} />
                <FontPicker label="Chữ viết tay" list={SCRIPT_FONTS} value={d.style.script} sample={fontSample.script} onChange={(v) => setStyle('script', v)} />
                <FontPicker label="Dòng nhỏ / danh sách" list={CAPS_FONTS} value={d.style.caps} upper sample={fontSample.caps} onChange={(v) => setStyle('caps', v)} />
                <div className="row">
                  <button className="ghost small" disabled={busy === 'bg'} onClick={() => bgFile.current?.click()}>{busy === 'bg' ? 'Đang tải…' : 'Đổi ảnh nền…'}</button>
                  <input ref={bgFile} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => e.target.files?.[0] && replaceBg(e.target.files[0])} />
                  <button className="ghost small" onClick={() => update((x) => ({ ...x, style: { ...DEFAULT_STYLE }, offset: { x: 0, y: 0 }, bg: { zoom: 1, x: 0, y: 0 } }))}>Về mặc định</button>
                </div>
              </div>
            </fieldset>

            <div className="card">
              <h3>Xuất</h3>
              {!ro && (
                <>
                  <div className="row">
                    <div className="seg">
                      <button aria-pressed={size === 1920} className={size === 1920 ? 'on' : ''} onClick={() => setSize(1920)}>1920×1080</button>
                      <button aria-pressed={size === 1280} className={size === 1280 ? 'on' : ''} onClick={() => setSize(1280)}>1280×720</button>
                    </div>
                    <button className="primary" disabled={!!busy} onClick={() => doExport()}>{busy === 'export' ? 'Đang xuất…' : 'Xuất JPG'}</button>
                  </div>
                  <button className="ghost small" disabled={!!busy} onClick={() => doExport(['tim', 'xanh', 'vang'])}
                    title="3 phiên bản để thử A/B (Thử nghiệm & So sánh trong YouTube Studio)">Xuất 3 tông màu (thử A/B)</button>
                  <p className="muted small">JPG ≤ 2 MB, đúng 16:9 — đạt yêu cầu ảnh bìa YouTube.</p>
                </>
              )}
              {rec && rec.versions.length > 0 ? (
                <ul className="versions">
                  {[...rec.versions].reverse().map((v) => (
                    <li key={v.n}>
                      <a href={v.url} target="_blank" rel="noreferrer"><img src={v.url} alt="" /></a>
                      <div>
                        <b>v{v.n}</b> <span className="muted small">{v.width}×{v.height} · {kb(v.bytes)}</span>
                        <div className="muted small">{timeAgo(v.created_at)}{v.created_by ? ` · ${v.created_by}` : ''}</div>
                      </div>
                      <a className="btn small" href={v.download_url} download>Tải</a>
                    </li>
                  ))}
                </ul>
              ) : <p className="muted small">Chưa xuất phiên bản nào.</p>}
              {!ro && (
                <div className="yt-set">
                  <h4>Đặt làm ảnh bìa video YouTube</h4>
                  {yt?.configured ? (
                    <div className="row">
                      <input value={ytVideo} onChange={(e) => setYtVideo(e.target.value)} placeholder="Link hoặc mã video" />
                      <button disabled={!!busy || !rec?.versions.length} onClick={setYoutube}>{busy === 'yt' ? 'Đang gửi…' : 'Đặt (bản mới nhất)'}</button>
                    </div>
                  ) : <p className="muted small">{yt?.status || 'Chưa cấu hình OAuth YouTube'} — tải JPG lên YouTube Studio bằng tay.</p>}
                  {rec?.youtube?.length ? <p className="muted small">Đã đặt: {rec.youtube.slice(-3).map((y) => `${y.video_id} (v${y.version})`).join(', ')}</p> : null}
                </div>
              )}
            </div>
          </aside>
        )}
      </main>
    </div>
  )
}


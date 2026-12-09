/** Mục "Ảnh & ca sĩ" của trình sửa, chia rõ 4 việc:
 *  1. Ảnh gốc: thay ảnh gốc (không hoàn tác được), phóng / dời phần ảnh đang thấy.
 *  2. Tách nền ca sĩ (máy chủ chạy nền, vài giây): trạng thái, "Xem vùng đã tách", giữ ca sĩ sáng, chữ sau ca sĩ,
 *     làm tối nền, viền sáng.
 *  3. Đổi nền phía sau ca sĩ: ảnh tải lên hoặc nền có sẵn.
 *  4. Chỉnh vị trí ca sĩ (khi đã ghép lên nền mới): cỡ, kéo trên ảnh, lật ngang, về chỗ cũ. */
import { useMemo, useRef, useState } from 'react'
import { useToast } from '../util'
import type { Design, PersonFx } from './engine/design'
import { SCENES, sceneCanvas } from './engine/scenes'
import Slider, { pct } from './Slider'
import { thumbApi } from './thumbApi'
import type { SegStatus, ThumbRecord } from './thumbApi'

export type Update = (fn: (d: Design) => Design, group?: string) => void

/** Prompt tạo ảnh nền KHÔNG có người, cùng phong cách ảnh bìa kênh (dán vào Google Flow / Gemini). */
export const BG_PROMPT = 'Empty concert stage at night with no people, purple and violet stage lights shining through light haze, '
  + 'soft bokeh light orbs, a blurred black grand piano in the background, out-of-focus purple hydrangea flowers in the bottom '
  + 'corners, glossy reflective stage floor, shallow depth of field, cinematic, elegant, 16:9, no text, no letters, no logo, no watermark'

interface Props {
  rec: ThumbRecord
  d: Design
  seg: SegStatus | null
  ro: boolean
  update: Update
  /** bản ghi mới từ máy chủ (đổi nền mới tăng rev) */
  onRec: (r: ThumbRecord) => void
  /** chạy sau các lần lưu thiết kế đang dở, gửi kèm rev hiện tại (tránh báo xung đột giả / ghi đè) */
  serialRec: (fn: (rev: number) => Promise<ThumbRecord>) => Promise<ThumbRecord>
  /** chỉ cập nhật trạng thái tách nền (tách nền không đổi rev) */
  onCut: (r: ThumbRecord) => void
  /** ảnh nền gốc + mặt nạ ca sĩ (để vẽ ô "Ảnh gốc làm mờ") */
  source: { bg: HTMLImageElement; mask: HTMLImageElement } | null
  /** bật chế độ kéo trên khung xem trước: 'person' ca sĩ, 'bg' phần ảnh gốc */
  onMoveMode: (m: 'person' | 'bg') => void
  /** "Xem vùng đã tách" */
  guides: boolean
  setGuides: (v: boolean) => void
  /** thay ảnh gốc (đã hỏi lại ở đây) */
  onReplaceBg: (f: File) => void
  bgBusy: boolean
  /** ảnh nguồn (ảnh gốc / nền tải lên) vừa đổi: lịch sử hoàn tác cũ không còn đúng */
  onSourceChanged: (what: string) => void
}

export default function PersonCard(props: Props) {
  const { rec, d, seg, ro, update, onRec, serialRec, onCut, source, onMoveMode, guides, setGuides, onReplaceBg, bgBusy, onSourceChanged } = props
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const bgFile = useRef<HTMLInputElement>(null)
  const c = rec.cutout ?? {}
  const ready = c.status === 'done' && !!c.url
  const working = c.status === 'pending' || c.status === 'running'
  const p = d.person
  const set = <K extends keyof PersonFx>(k: K, v: PersonFx[K], group?: string) => update((x) => ({ ...x, person: { ...x.person, [k]: v } }), group)
  const pick = (scene: string) => update((x) => ({ ...x, person: { ...x.person, swap: true, scene } }))
  // ảnh nhỏ của các nền có sẵn
  const tiles = useMemo(() => SCENES.map((sc) => {
    const cv = sceneCanvas(sc.id, 320, 180, sc.needsSource ? source : null)
    return { ...sc, url: cv ? cv.toDataURL('image/jpeg', 0.8) : null }
  }), [source])
  const moved = p.x !== 0 || p.y !== 0 || p.scale !== 1 || p.flip

  const run = async () => {
    setBusy('cut')
    try {
      onCut(await thumbApi.cutout(rec.id))
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
    }
  }
  const upload = async (f: File) => {
    // đã có ảnh tải lên: tệp cũ bị thay -> các bước hoàn tác cũ không còn trỏ đúng ảnh
    if (rec.backdrop && !window.confirm('Thay ảnh nền tải lên? Ảnh cũ bị thay hẳn — các bước hoàn tác trước đó sẽ được xóa.')) return
    setBusy('bd')
    try {
      onRec(await serialRec((rev) => thumbApi.backdrop(rec.id, f, rev)))
      if (rec.backdrop) onSourceChanged('ảnh nền tải lên')
      pick('upload')
      toast('Đã tải nền mới — ca sĩ được ghép lên nền này', 'ok')
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
      if (file.current) file.current.value = ''
    }
  }
  const remove = async () => {
    if (!window.confirm('Bỏ ảnh nền tải lên? Không hoàn tác được — các bước hoàn tác trước đó sẽ được xóa.')) return
    setBusy('bd')
    try {
      onRec(await serialRec((rev) => thumbApi.removeBackdrop(rec.id, rev)))
      onSourceChanged('ảnh nền tải lên')
      if (p.scene === 'upload') set('swap', false)
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
    }
  }

  let line: React.ReactNode
  if (seg && !seg.enabled) line = <p className="muted small">Tách nền đang tắt — quản trị bật ở mục [segment] của config.toml.</p>
  else if (working) line = <p className="small seg-working">⏳ Đang tách nền ca sĩ… <span className="muted">(vài giây; lần đầu máy chủ tải model nên lâu hơn)</span></p>
  else if (c.status === 'error') line = (
    <div className="row"><span className="error small">Tách nền lỗi: {c.error}</span>
      <button className="small" disabled={!!busy || ro} onClick={run}>Thử lại</button></div>)
  else if (ready) line = (
    <div className="row"><span className="small seg-done">✓ Đã tách ca sĩ khỏi nền{c.seconds !== undefined ? ` · ${c.seconds} giây` : ''}</span>
      <span className="grow" />
      <button className="ghost small" disabled={!!busy || ro} onClick={run} title="Chạy lại tách nền trên ảnh gốc này">Tách lại</button></div>)
  else line = (
    <div className="row"><span className="muted small">Chưa tách nền.</span>
      <button className="small" disabled={!!busy || ro || (seg !== null && !seg.ready)} onClick={run}>{busy === 'cut' ? 'Đang gửi…' : 'Tách nền ca sĩ'}</button></div>)

  return (
    <div className="image-tab">
      <section className="card" aria-labelledby="sec-goc">
        <h3 id="sec-goc">1. Ảnh gốc</h3>
        <div className="row">
          <button disabled={bgBusy || ro} onClick={() => bgFile.current?.click()}
            title="Đổi sang ảnh khác (cả ca sĩ và nền). Không hoàn tác được.">{bgBusy ? 'Đang tải ảnh…' : 'Thay ảnh gốc…'}</button>
          <input ref={bgFile} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => {
            const f = e.target.files?.[0]
            e.target.value = ''
            if (f && window.confirm('Thay ảnh gốc? Ảnh cũ bị thay hẳn trên máy chủ: không hoàn tác được, các bước hoàn tác trước đó sẽ được xóa. Ca sĩ sẽ được tách nền lại.')) onReplaceBg(f)
          }} />
          <span className="muted small">{rec.background.width}×{rec.background.height}</span>
        </div>
        <fieldset disabled={ro} className="plain">
          <label className="slider"><span>Phóng ảnh gốc</span>
            <input type="range" min={1} max={3} step={0.01} value={d.bg.zoom}
              onChange={(e) => update((x) => ({ ...x, bg: { ...x.bg, zoom: Number(e.target.value) } }), 'slider:zoom')} />
            <span className="val">{pct(d.bg.zoom)}</span></label>
          <div className="row">
            <button className="small" onClick={() => onMoveMode('bg')} title="Kéo trên khung xem trước để chọn phần ảnh gốc hiện ra (cần phóng > 100%)">🖼 Dời phần ảnh đang thấy</button>
            <button className="ghost small" disabled={d.bg.zoom === 1 && !d.bg.x && !d.bg.y} onClick={() => update((x) => ({ ...x, bg: { zoom: 1, x: 0, y: 0 } }))}>Vừa khung</button>
          </div>
        </fieldset>
      </section>

      <section className="card person-card" aria-labelledby="sec-tach">
        <h3 id="sec-tach">2. Tách nền ca sĩ</h3>
        {line}
        <label className="inline toggle-mask" title="Phủ màu xanh lên vùng máy đã tách là ca sĩ, khung mặt và ô thời lượng video (chỉ để xem, không có trong ảnh xuất)">
          <input type="checkbox" checked={guides} onChange={(e) => setGuides(e.target.checked)} /> Xem vùng đã tách
          <span className="muted small"> (chỉ để xem, không có trong JPG)</span></label>
        <fieldset disabled={!ready || ro} className="person-fx">
          <label className="inline" title="Lớp làm tối nền sau chữ không phủ lên ca sĩ">
            <input type="checkbox" checked={p.keep} onChange={(e) => set('keep', e.target.checked)} /> Giữ ca sĩ sáng khi làm tối nền sau chữ</label>
          <label className="inline" title="Ca sĩ vẽ đè lên chữ: tóc / vai che nhẹ mép chữ, kiểu bìa tạp chí. Kéo khối chữ chạm vào ca sĩ để thấy rõ.">
            <input type="checkbox" checked={p.behind} onChange={(e) => set('behind', e.target.checked)} /> Chữ nằm sau ca sĩ (tóc / vai che nhẹ chữ)</label>
          <Slider label="Làm tối nền (trừ ca sĩ)" min={0} max={0.7} value={p.dim} onChange={(v) => set('dim', v, 'slider:dim')} />
          <Slider label="Viền sáng quanh ca sĩ" min={0} max={1} value={p.rim} onChange={(v) => set('rim', v, 'slider:rim')} />
        </fieldset>
      </section>

      <section className="card person-card" aria-labelledby="sec-nen">
        <h3 id="sec-nen">3. Đổi nền phía sau ca sĩ</h3>
        <fieldset disabled={!ready || ro} className="person-fx">
          <label className="inline"><input type="checkbox" checked={p.swap} onChange={(e) => set('swap', e.target.checked)} /> Ghép ca sĩ lên nền mới
            <span className="muted small"> — chọn nền bên dưới</span></label>
          <div className="scene-grid" role="listbox" aria-label="Nền để ghép ca sĩ">
            <div className={`scene ${p.swap && p.scene === 'upload' ? 'on' : ''}`}>
              {rec.backdrop ? (
                <button role="option" aria-selected={p.swap && p.scene === 'upload'} onClick={() => pick('upload')} title="Ảnh nền tải lên">
                  <img src={rec.backdrop.url} alt="" /><span>Ảnh tải lên</span></button>
              ) : (
                <button className="scene-add" disabled={!!busy} onClick={() => file.current?.click()} title="Tải ảnh nền 16:9 (JPG / PNG, rộng từ 1280 px)">
                  <b>＋</b><span>{busy === 'bd' ? 'Đang tải…' : 'Tải ảnh nền…'}</span></button>
              )}
            </div>
            {tiles.map((t) => (
              <div key={t.id} className={`scene ${p.swap && p.scene === t.id ? 'on' : ''}`}>
                <button role="option" aria-selected={p.swap && p.scene === t.id} disabled={!t.url} onClick={() => pick(t.id)} title={t.label}>
                  {t.url ? <img src={t.url} alt="" /> : <i />}<span>{t.label}</span></button>
              </div>
            ))}
          </div>
          {rec.backdrop && (
            <div className="row">
              <button className="ghost small" disabled={!!busy} onClick={() => file.current?.click()}>{busy === 'bd' ? 'Đang tải…' : 'Đổi ảnh tải lên…'}</button>
              <button className="ghost small" disabled={!!busy} onClick={remove}>Bỏ ảnh tải lên</button>
            </div>
          )}
          <p className="muted small">
            Muốn nền giống ảnh kênh hơn nữa: tạo ảnh <b>không có người</b> bằng Flow / Gemini rồi bấm "Tải ảnh nền…".{' '}
            <button type="button" className="ghost small" onClick={() => {
              navigator.clipboard?.writeText(BG_PROMPT).then(() => toast('Đã chép prompt ảnh nền', 'ok'), () => toast(BG_PROMPT))
            }} title={BG_PROMPT}>Chép prompt</button>
          </p>
          <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        </fieldset>
        {!ready && <p className="muted small">Cần tách nền ca sĩ xong (mục 2) mới ghép lên nền mới được.</p>}
      </section>

      <section className="card person-card" aria-labelledby="sec-vitri">
        <h3 id="sec-vitri">4. Chỉnh vị trí ca sĩ</h3>
        {p.swap && ready ? (
          <fieldset disabled={ro} className="person-move">
            <Slider label="Cỡ ca sĩ" min={0.5} max={2} value={p.scale} onChange={(v) => set('scale', v, 'slider:pscale')} />
            <div className="row">
              <button className="small" onClick={() => onMoveMode('person')} title="Kéo ca sĩ trên khung xem trước (hoặc phím mũi tên; + / − đổi cỡ)">👤 Kéo ca sĩ trên ảnh</button>
              <label className="inline"><input type="checkbox" checked={p.flip} onChange={(e) => set('flip', e.target.checked)} /> Lật ngang</label>
              <button className="ghost small" disabled={!moved} onClick={() => update((x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1, flip: false } }))}>Về chỗ cũ</button>
            </div>
          </fieldset>
        ) : (
          <p className="muted small">Ghép ca sĩ lên nền mới (mục 3) thì dời, phóng, lật được ca sĩ. Trên ảnh gốc, chỗ cũ vẫn còn ca sĩ nên không dời được.</p>
        )}
      </section>
    </div>
  )
}

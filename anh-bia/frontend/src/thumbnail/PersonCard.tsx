/** Thẻ "Ca sĩ (tách nền)": máy chủ tách ca sĩ khỏi ảnh nền (chạy nền, vài giây), trình sửa dùng mặt nạ để
 *  giữ ca sĩ sáng khi làm tối nền, viền sáng quanh ca sĩ, đặt chữ SAU ca sĩ, ghép ca sĩ lên nền mới (ảnh tải lên hoặc
 *  nền có sẵn) rồi dời / phóng / lật ca sĩ. */
import { useMemo, useRef, useState } from 'react'
import { useToast } from '../util'
import type { Design, PersonFx } from './engine/design'
import { SCENES, sceneCanvas } from './engine/scenes'
import Slider from './Slider'
import { thumbApi } from './thumbApi'
import type { SegStatus, ThumbRecord } from './thumbApi'

interface Props {
  rec: ThumbRecord
  d: Design
  seg: SegStatus | null
  update: (fn: (d: Design) => Design) => void
  /** bản ghi mới từ máy chủ (đổi nền mới tăng rev) */
  onRec: (r: ThumbRecord) => void
  /** chạy sau các lần lưu thiết kế đang dở, gửi kèm rev hiện tại (tránh báo xung đột giả / ghi đè) */
  serialRec: (fn: (rev: number) => Promise<ThumbRecord>) => Promise<ThumbRecord>
  /** chỉ cập nhật trạng thái tách nền (tách nền không đổi rev) */
  onCut: (r: ThumbRecord) => void
  /** ảnh nền gốc + mặt nạ ca sĩ (để vẽ ô "Ảnh gốc làm mờ") */
  source: { bg: HTMLImageElement; mask: HTMLImageElement } | null
  /** bật chế độ kéo ca sĩ trên khung xem trước */
  onMoveMode: () => void
}

export default function PersonCard({ rec, d, seg, update, onRec, serialRec, onCut, source, onMoveMode }: Props) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const c = rec.cutout ?? {}
  const ready = c.status === 'done' && !!c.url
  const working = c.status === 'pending' || c.status === 'running'
  const p = d.person
  const set = <K extends keyof PersonFx>(k: K, v: PersonFx[K]) => update((x) => ({ ...x, person: { ...x.person, [k]: v } }))
  const pick = (scene: string) => update((x) => ({ ...x, person: { ...x.person, swap: true, scene } }))
  // ảnh nhỏ của các nền có sẵn
  const tiles = useMemo(() => SCENES.map((sc) => {
    const cv = sceneCanvas(sc.id, 192, 108, sc.needsSource ? source : null)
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
    setBusy('bd')
    try {
      onRec(await serialRec((rev) => thumbApi.backdrop(rec.id, f, rev)))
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
    setBusy('bd')
    try {
      onRec(await serialRec((rev) => thumbApi.removeBackdrop(rec.id, rev)))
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
      <button className="small" disabled={!!busy} onClick={run}>Thử lại</button></div>)
  else if (ready) line = (
    <div className="row"><span className="small seg-done">✓ Đã tách ca sĩ khỏi nền{c.seconds !== undefined ? ` · ${c.seconds} giây` : ''}</span>
      <span className="grow" />
      <button className="ghost small" disabled={!!busy} onClick={run} title="Chạy lại tách nền trên ảnh nền này">Tách lại</button></div>)
  else line = (
    <div className="row"><span className="muted small">Chưa tách nền.</span>
      <button className="small" disabled={!!busy || (seg !== null && !seg.ready)} onClick={run}>{busy === 'cut' ? 'Đang gửi…' : 'Tách nền ca sĩ'}</button></div>)

  return (
    <div className="card person-card">
      <h3>Ca sĩ (tách nền)</h3>
      {line}
      <fieldset disabled={!ready} className="person-fx">
        <label className="inline" title="Lớp làm tối nền sau chữ không phủ lên ca sĩ">
          <input type="checkbox" checked={p.keep} onChange={(e) => set('keep', e.target.checked)} /> Giữ ca sĩ sáng khi làm tối nền sau chữ</label>
        <label className="inline" title="Ca sĩ vẽ đè lên chữ: tóc / vai che nhẹ mép chữ, kiểu bìa tạp chí. Kéo khối chữ chạm vào ca sĩ để thấy rõ.">
          <input type="checkbox" checked={p.behind} onChange={(e) => set('behind', e.target.checked)} /> Chữ nằm sau ca sĩ (tóc / vai che nhẹ chữ)</label>
        <Slider label="Làm tối nền (trừ ca sĩ)" min={0} max={0.7} value={p.dim} onChange={(v) => set('dim', v)} />
        <Slider label="Viền sáng quanh ca sĩ" min={0} max={1} value={p.rim} onChange={(v) => set('rim', v)} />
        <div className="backdrop-head">
          <label className="inline"><input type="checkbox" checked={p.swap} onChange={(e) => set('swap', e.target.checked)} /> Ghép ca sĩ lên nền mới</label>
          <span className="muted small">chọn nền bên dưới</span>
        </div>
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
        <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        {p.swap ? (
          <div className="person-move">
            <Slider label="Cỡ ca sĩ" min={0.5} max={2} value={p.scale} onChange={(v) => set('scale', v)} />
            <div className="row">
              <button className="small" onClick={onMoveMode} title="Kéo ca sĩ trên khung xem trước (hoặc phím mũi tên; + / − đổi cỡ)">👤 Kéo ca sĩ trên ảnh</button>
              <label className="inline"><input type="checkbox" checked={p.flip} onChange={(e) => set('flip', e.target.checked)} /> Lật ngang</label>
              <button className="ghost small" disabled={!moved} onClick={() => update((x) => ({ ...x, person: { ...x.person, x: 0, y: 0, scale: 1, flip: false } }))}>Về chỗ cũ</button>
            </div>
          </div>
        ) : (
          <p className="muted small">Ghép lên nền mới thì dời, phóng, lật được ca sĩ (trên ảnh gốc, chỗ cũ vẫn còn ca sĩ nên không dời được).</p>
        )}
      </fieldset>
    </div>
  )
}

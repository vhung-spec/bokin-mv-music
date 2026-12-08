/** Thẻ "Ca sĩ (tách nền)": máy chủ tách ca sĩ khỏi ảnh nền (chạy nền, vài giây), trình sửa dùng mặt nạ để
 *  giữ ca sĩ sáng khi làm tối nền, viền sáng quanh ca sĩ, đặt chữ SAU ca sĩ, ghép ca sĩ lên nền mới. */
import { useRef, useState } from 'react'
import { useToast } from '../util'
import type { Design, PersonFx } from './engine/design'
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
}

export default function PersonCard({ rec, d, seg, update, onRec, serialRec, onCut }: Props) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const c = rec.cutout ?? {}
  const ready = c.status === 'done' && !!c.url
  const working = c.status === 'pending' || c.status === 'running'
  const p = d.person
  const set = <K extends keyof PersonFx>(k: K, v: PersonFx[K]) => update((x) => ({ ...x, person: { ...x.person, [k]: v } }))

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
      set('swap', true)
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
      set('swap', false)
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
        <div className="backdrop-row">
          {rec.backdrop ? (
            <>
              <img src={rec.backdrop.url} alt="Nền mới" />
              <div>
                <label className="inline"><input type="checkbox" checked={p.swap} onChange={(e) => set('swap', e.target.checked)} /> Ghép ca sĩ lên nền mới</label>
                <div className="row">
                  <button className="ghost small" disabled={!!busy} onClick={() => file.current?.click()}>Đổi nền mới…</button>
                  <button className="ghost small" disabled={!!busy} onClick={remove}>Bỏ nền mới</button>
                </div>
              </div>
            </>
          ) : (
            <div>
              <button className="small" disabled={!!busy} onClick={() => file.current?.click()}>{busy === 'bd' ? 'Đang tải…' : 'Ghép ca sĩ lên nền khác…'}</button>
              <div className="muted small">Ca sĩ giữ nguyên chỗ, chỉ thay phần nền phía sau (JPG / PNG 16:9, rộng từ 1280 px).</div>
            </div>
          )}
          <input ref={file} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        </div>
      </fieldset>
    </div>
  )
}

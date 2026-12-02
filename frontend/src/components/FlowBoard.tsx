import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useProject } from '../project'
import type { FlowBoardData, FlowRow } from '../types'
import { Modal, fmt } from '../util'

/**
 * Bảng Google Flow: làm ảnh / video trong Google Flow bằng credit gói (Flow không có API).
 * App đưa prompt + ảnh tham chiếu (ảnh) hoặc ảnh khung đầu (video); kéo tệp tải về từ Flow vào là tự gắn đúng cảnh.
 */
export default function FlowBoard({ mode, sceneIds, onClose }: { mode: 'image' | 'video'; sceneIds?: string[]; onClose: () => void }) {
  const ctx = useProject()
  const [data, setData] = useState<FlowBoardData | null>(null)
  const [err, setErr] = useState('')
  const [onlyTodo, setOnlyTodo] = useState(!sceneIds?.length)
  const [copied, setCopied] = useState('')
  const [queue, setQueue] = useState<{ file: File; sid: string; state: string }[]>([])
  const [busy, setBusy] = useState(false)
  const [autoApprove, setAutoApprove] = useState(true)
  const [drag, setDrag] = useState(false)
  const bulkRef = useRef<HTMLInputElement>(null)
  const rowRef = useRef<HTMLInputElement>(null)
  const rowTarget = useRef<string>('')
  const load = useCallback(() => api.flowBoard(ctx.pid, mode).then(setData).catch((e) => setErr(e.message)), [ctx.pid, mode])
  useEffect(() => {
    load()
  }, [load, ctx.state.project.rev])

  const isImg = mode === 'image'
  const accept = isImg ? 'image/png,image/jpeg,image/webp' : 'video/*'
  const rows = (data?.rows ?? []).filter((r) => {
    if (sceneIds?.length) return sceneIds.includes(r.scene_id)
    if (!onlyTodo) return true
    return isImg ? !r.approved_image_id : !!r.image_id && !r.approved_clip_id
  })
  const all = data?.rows ?? []

  const copy = async (r: FlowRow) => {
    try {
      await navigator.clipboard.writeText(r.prompt)
    } catch {
      const t = document.createElement('textarea')
      t.value = r.prompt
      document.body.appendChild(t)
      t.select()
      document.execCommand('copy')
      t.remove()
    }
    setCopied(r.scene_id)
    setTimeout(() => setCopied(''), 1500)
  }

  // ---- gắn tệp vào cảnh theo tên: mã cảnh sc_..., hoặc C05 / canh_05 ở đầu tên
  const guess = (name: string, i: number, pool: FlowRow[]) => {
    const n = name.toLowerCase()
    const byId = all.find((r) => n.includes(r.scene_id.toLowerCase()))
    if (byId) return byId.scene_id
    const m = n.match(/(?:^|[^a-z0-9])c(?:anh)?[ _-]?0*(\d{1,3})(?!\d)/)
    if (m) return all.find((r) => r.number === +m[1])?.scene_id ?? ''
    return pool[i]?.scene_id ?? ''
  }
  const addFiles = (files: File[]) => {
    const ok = files.filter((f) => (isImg ? f.type.startsWith('image/') : f.type.startsWith('video/') || /\.(mp4|mov|webm|mkv)$/i.test(f.name)))
    const sorted = ok.sort((a, b) => a.name.localeCompare(b.name, 'vi', { numeric: true }))
    const pool = rows.length ? rows : all
    setQueue((q) => [...q, ...sorted.map((f, i) => ({ file: f, sid: guess(f.name, i, pool), state: '' }))])
    if (files.length > ok.length) setErr(`Bỏ qua ${files.length - ok.length} tệp không phải ${isImg ? 'ảnh' : 'video'}.`)
  }

  const upload = async (file: File, sid: string) => {
    const row = all.find((r) => r.scene_id === sid)
    if (isImg) {
      const hadApproved = !!row?.approved_image_id
      const st = await api.uploadImage(ctx.pid, sid, file, 'flow')
      ctx.setState(st)
      if (autoApprove && !hadApproved) {
        const sc = st.scenes.find((s) => s.id === sid)
        const newest = sc?.images.reduce((a, b) => (b.version > (a?.version ?? 0) ? b : a), sc.images[0])
        if (newest) ctx.setState(await api.approveImage(ctx.pid, sid, newest.id))
      }
    } else {
      const sc = ctx.state.scenes.find((s) => s.id === sid)
      ctx.setState(await api.uploadClip(ctx.pid, sid, file, sc?.approved_image_id ?? row?.image_id ?? null, 'flow'))
    }
  }

  const runQueue = async () => {
    setBusy(true)
    for (let i = 0; i < queue.length; i++) {
      const q = queue[i]
      if (!q.sid || q.state.startsWith('✓')) continue
      setQueue((x) => x.map((y, k) => (k === i ? { ...y, state: 'Đang tải lên…' } : y)))
      try {
        await upload(q.file, q.sid)
        setQueue((x) => x.map((y, k) => (k === i ? { ...y, state: '✓ Đã nhập' } : y)))
      } catch (e: any) {
        setQueue((x) => x.map((y, k) => (k === i ? { ...y, state: `✗ ${e.message}` } : y)))
      }
    }
    setBusy(false)
    load()
  }

  const rowUpload = async (file: File) => {
    const sid = rowTarget.current
    setBusy(true)
    try {
      await upload(file, sid)
      load()
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  const pending = queue.filter((q) => q.sid && !q.state.startsWith('✓')).length
  return (
    <Modal title={isImg ? 'Làm ảnh bằng Google Flow (credit gói)' : 'Làm video bằng Google Flow (credit gói)'} onClose={onClose} wide>
      <div className={`flow-board ${drag ? 'drag' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(Array.from(e.dataTransfer.files)) }}>
        <div className="flow-head">
          <a className="btn primary" href={data?.flow_url ?? 'https://labs.google/fx/tools/flow'} target="_blank" rel="noreferrer">Mở Google Flow ↗</a>
          <a className="btn" href={api.flowPackUrl(ctx.pid, rows.map((r) => r.scene_id), mode)} download>Tải gói .zip ({rows.length} cảnh)</a>
          <button onClick={() => bulkRef.current?.click()}>Chọn tệp tải từ Flow…</button>
          <input ref={bulkRef} type="file" accept={accept} multiple hidden onChange={(e) => { addFiles(Array.from(e.target.files ?? [])); e.target.value = '' }} />
          {!sceneIds?.length && (
            <label className="inline small"><input type="checkbox" checked={onlyTodo} onChange={(e) => setOnlyTodo(e.target.checked)} /> Chỉ cảnh còn thiếu {isImg ? 'ảnh duyệt' : 'clip'}</label>
          )}
          {isImg && <label className="inline small"><input type="checkbox" checked={autoApprove} onChange={(e) => setAutoApprove(e.target.checked)} /> Tự duyệt ảnh nhập về nếu cảnh chưa có ảnh duyệt</label>}
        </div>
        <p className="muted small">
          {isImg
            ? <>Trong Flow: tải ảnh tham chiếu làm <b>Ingredients</b>, chọn tỷ lệ <b>16:9</b>, dán prompt từng cảnh, tải ảnh về. Đặt tên tệp bắt đầu bằng mã cảnh (<code>C05.png</code>) rồi <b>kéo thả vào bảng này</b> — app tự gắn đúng cảnh.</>
            : <>Trong Flow: <b>Frames to Video</b>, tải ảnh khung đầu, dán prompt, 16:9, 8 giây (cảnh dài hơn: dùng <b>Extend</b>). Đặt tên tệp bắt đầu bằng mã cảnh (<code>C05.mp4</code>) rồi <b>kéo thả vào bảng này</b> — clip gắn đúng cảnh và đúng ảnh đã duyệt.</>}
          {' '}Tạo trong Flow dùng credit của gói Google AI, không tốn tiền API.
        </p>
        {err && <p className="error small" onClick={() => setErr('')}>{err}</p>}

        {queue.length > 0 && (
          <div className="export-card">
            <b>Tệp chờ nhập ({queue.length})</b>
            <table className="table small">
              <tbody>
                {queue.map((q, i) => (
                  <tr key={i}>
                    <td>{q.file.name} <span className="muted">({(q.file.size / 1e6).toFixed(1)} MB)</span></td>
                    <td>
                      <select value={q.sid} disabled={busy || q.state.startsWith('✓')} onChange={(e) => setQueue((x) => x.map((y, k) => (k === i ? { ...y, sid: e.target.value } : y)))}>
                        <option value="">— bỏ qua —</option>
                        {all.map((r) => <option key={r.scene_id} value={r.scene_id}>{r.code} · {r.label}</option>)}
                      </select>
                    </td>
                    <td className={q.state.startsWith('✗') ? 'error' : q.state.startsWith('✓') ? 'ok' : ''}>{q.state}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="row-end">
              <button className="ghost" disabled={busy} onClick={() => setQueue([])}>Xóa danh sách</button>
              <button className="primary" disabled={busy || !pending} onClick={runQueue}>{busy ? 'Đang nhập…' : `Nhập ${pending} tệp`}</button>
            </div>
          </div>
        )}

        {isImg && (data?.refs.length ?? 0) > 0 && (
          <div className="flow-refs small">
            <b>Ảnh tham chiếu (Ingredients):</b>
            {data!.refs.map((r) => (
              <a key={r.id} className="flow-ref" href={r.url} download={r.filename} title={`Tải ${r.filename}`}>
                <img src={r.url} alt="" /> {r.label}
              </a>
            ))}
          </div>
        )}

        {!data && !err && <p className="muted">Đang chuẩn bị…</p>}
        {data && rows.length === 0 && <p className="muted">Không còn cảnh nào cần làm. Bỏ chọn "Chỉ cảnh còn thiếu" để xem tất cả.</p>}
        <table className="table small flow-table">
          <tbody>
            {rows.map((r) => (
              <tr key={r.scene_id}>
                <td className="flow-code">
                  <b>{r.code}</b>
                  <div className="muted">{r.label}</div>
                  <div className="muted">{fmt(r.start, false)}–{fmt(r.end, false)} · {r.seconds.toFixed(1)}s</div>
                  {!isImg && r.needs_extend && <div className="warn">dài hơn 8s → Extend</div>}
                </td>
                <td className="flow-media">
                  {isImg
                    ? (r.refs?.length ? r.refs.map((f) => <a key={f.id} href={f.url} download={f.filename} title={f.label}><img src={f.url} alt="" /></a>) : <span className="muted">không có tham chiếu</span>)
                    : r.image_url ? <a href={r.image_url} download={r.frame_filename} title="Tải ảnh khung đầu"><img src={r.image_url} alt="" /><div>⤓ khung đầu</div></a> : <span className="warn">chưa duyệt ảnh</span>}
                </td>
                <td className="flow-prompt">
                  {r.lyrics && <div className="muted">♪ {r.lyrics}</div>}
                  {isImg && r.action_vi && <div>{r.action_vi}</div>}
                  <div className="prompt-preview">{r.prompt}</div>
                </td>
                <td className="flow-actions">
                  <button className="small" onClick={() => copy(r)}>{copied === r.scene_id ? '✓ Đã chép' : 'Chép prompt'}</button>
                  <button className="small" disabled={busy || (!isImg && !r.image_url)} onClick={() => { rowTarget.current = r.scene_id; rowRef.current?.click() }}>
                    Tải {isImg ? 'ảnh' : 'clip'} lên…
                  </button>
                  <div className="small">
                    {isImg
                      ? <>{r.images ? `${r.images} ảnh` : 'chưa có ảnh'}{r.flow_images ? ` (${r.flow_images} từ Flow)` : ''}{r.approved_image_id ? ' · ✓ đã duyệt' : ''}</>
                      : <>{r.clips ? `${r.clips} clip` : 'chưa có clip'}{r.flow_clips ? ` (${r.flow_clips} từ Flow)` : ''}{r.approved_clip_id ? ' · ✓ đã chọn' : ''}</>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <input ref={rowRef} type="file" accept={accept} hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) rowUpload(f); e.target.value = '' }} />
        <div className="drop-hint">Kéo thả {isImg ? 'ảnh' : 'video'} tải từ Flow vào bất kỳ đâu trong bảng này</div>
      </div>
    </Modal>
  )
}

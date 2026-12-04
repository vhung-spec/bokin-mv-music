import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useProject } from '../project'
import { Modal, fmt } from '../util'
import {
  MOTION_TOOLS, NEEDS_PICK, STATUS_LABEL, copyText, firstFrame, flowApi, saveTool, savedTool,
  type FlowBoardT, type MotionTool, type FlowImportResult, type FlowSceneBrief, type FlowTakeRow, type MatchFile, type MatchStatus, type RankRow,
} from '../flowApi'

/**
 * Bảng giao việc làm tay:
 *  - ảnh: làm trong Google Flow bằng credit gói (Flow không có API);
 *  - chuyển động: nhân viên TỰ LÀM bằng công cụ của mình (Google Flow, Kling, Runway, Hedra…) từ ảnh đã duyệt + đoạn
 *    nhạc / giọng đúng mốc của cảnh, rồi nhập clip về (ghi công cụ; cảnh hát nhép được ghi lượt hát nhép thủ công).
 * Mỗi lần làm có MÃ LƯỢT (MV023_C14_imgV03_take02): đặt tên tệp đúng mã này, kéo vào bảng là app gắn đúng
 * dự án/cảnh/phiên bản ảnh. Tệp đã đổi tên: app so khung hình đầu với ảnh các cảnh để người dựng chọn.
 */

interface QItem {
  key: number
  file: File
  sid: string
  imageId: string | null
  takeCode: string | null
  match: MatchFile | null
  confirmed: boolean
  override: boolean
  frameUrl: string | null
  ranking: RankRow[] | null
  rankMsg: string
  state: string
  /** null = theo cảnh (cảnh hát nhép -> ghi lượt hát nhép) */
  lip: boolean | null
}

let qkey = 0

function Badge({ status, isImg }: { status: MatchStatus; isImg: boolean }) {
  const s = STATUS_LABEL[status]
  const text = status === 'anh_cu' ? (isImg ? 'Ảnh duyệt đã đổi' : 'Ảnh cũ — cảnh cần cập nhật') : s.text
  return <span className="tag" style={{ color: s.color, background: s.bg, whiteSpace: 'nowrap' }}>{text}</span>
}

const pct = (v: number | null | undefined) => (v == null ? '' : `${Math.round(v * 100)}%`)

export default function FlowBoard({ mode, sceneIds, onClose }: { mode: 'image' | 'video'; sceneIds?: string[]; onClose: () => void }) {
  const ctx = useProject()
  const [data, setData] = useState<FlowBoardT | null>(null)
  const [err, setErr] = useState('')
  const [notice, setNotice] = useState('')
  const [onlyTodo, setOnlyTodo] = useState(!sceneIds?.length)
  const [copied, setCopied] = useState('')
  const [queue, setQueue] = useState<QItem[]>([])
  const [sceneList, setSceneList] = useState<FlowSceneBrief[]>([])
  const [busy, setBusy] = useState(false)
  const [autoApprove, setAutoApprove] = useState(true)
  const [drag, setDrag] = useState(false)
  const [tool, setToolState] = useState<MotionTool>(savedTool)
  const setTool = (t: MotionTool) => {
    setToolState(t)
    saveTool(t)
  }
  const bulkRef = useRef<HTMLInputElement>(null)
  const rowRef = useRef<HTMLInputElement>(null)
  const rowTarget = useRef<string>('')
  const urls = useRef<string[]>([])
  const work = useRef<Promise<void>>(Promise.resolve())
  const load = useCallback(() => flowApi.board(ctx.pid, mode).then(setData).catch((e) => setErr(e.message)), [ctx.pid, mode])
  useEffect(() => {
    load()
  }, [load, ctx.state.project.rev])
  useEffect(() => () => urls.current.forEach((u) => URL.revokeObjectURL(u)), [])

  const isImg = mode === 'image'
  const accept = isImg ? 'image/png,image/jpeg,image/webp' : 'video/*'
  const rows = (data?.rows ?? []).filter((r) => {
    if (sceneIds?.length) return sceneIds.includes(r.scene_id)
    if (!onlyTodo) return true
    return isImg ? !r.approved_image_id : !!r.image_id && !r.approved_clip_id
  })
  const all = data?.rows ?? []
  const scenesForPick: FlowSceneBrief[] = sceneList.length
    ? sceneList
    : all.map((r) => ({ scene_id: r.scene_id, code: r.code, number: r.number, label: r.label, image_id: r.image_id ?? r.approved_image_id ?? null,
      image_version: r.image_version ?? null, image_url: r.image_url ?? null, thumb_url: r.image_url ?? null }))
  const sceneCode = (sid: string) => scenesForPick.find((s) => s.scene_id === sid)?.code ?? ''

  const flash = (key: string) => {
    setCopied(key)
    setTimeout(() => setCopied(''), 1500)
  }
  const copyPrompt = async (r: FlowTakeRow) => {
    await copyText(r.prompt)
    flash(`p:${r.scene_id}`)
  }
  const copyName = async (r: FlowTakeRow) => {
    if (!r.suggested_filename) return
    await copyText(r.suggested_filename)
    flash(`f:${r.scene_id}`)
  }

  // ---------------------------------------------------------------- hàng chờ nhập
  const patch = (key: number, p: Partial<QItem> | ((q: QItem) => Partial<QItem>)) =>
    setQueue((x) => x.map((y) => (y.key === key ? { ...y, ...(typeof p === 'function' ? p(y) : p) } : y)))

  /** Ảnh khung đầu gắn clip khi chọn theo so sánh: ảnh đang duyệt, trừ khi một phiên bản cũ giống RÕ RỆT hơn. */
  const rankImage = (c: FlowSceneBrief & Partial<RankRow>): string | null => {
    if (isImg) return null
    if (c.match_image_id && !c.match_is_approved && (c.approved_score == null || (c.score ?? 0) - c.approved_score >= 0.05)) return c.match_image_id
    return c.image_id ?? null
  }
  const needsPick = (q: QItem) => !!q.match && NEEDS_PICK.includes(q.match.status)
  const ready = (q: QItem) =>
    !!q.match && !!q.sid && !q.state.startsWith('✓') &&
    (!needsPick(q) || (q.confirmed && (q.match.status !== 'sai_du_an' || q.override)))

  const pickWork = (q: QItem, m: MatchFile) => {
    work.current = work.current.then(async () => {
      patch(q.key, { rankMsg: 'Đang so khung hình…' })
      try {
        const frame = await firstFrame(q.file)
        const u = URL.createObjectURL(frame)
        urls.current.push(u)
        patch(q.key, { frameUrl: u })
        const scope = m.status === 'nhieu_kha_nang' && m.candidates.length > 1 ? m.candidates.map((c) => c.scene_id) : []
        const r = await flowApi.rank(ctx.pid, frame, scope)
        patch(q.key, (y) => ({
          ranking: r.ranking, rankMsg: r.ranking.length ? '' : 'Chưa có cảnh nào có ảnh để so.',
          // chưa đoán được cảnh: đặt sẵn cảnh giống nhất (vẫn phải bấm xác nhận)
          ...(!y.sid && r.ranking[0] && m.status !== 'sai_du_an'
            ? { sid: r.ranking[0].scene_id, imageId: rankImage(r.ranking[0]) } : {}),
        }))
      } catch (e: any) {
        patch(q.key, { rankMsg: `Không so được khung hình (${e.message}). Chọn cảnh bằng tay.` })
      }
    })
  }

  const addFiles = async (files: File[]) => {
    const ok = files.filter((f) => (isImg ? f.type.startsWith('image/') : f.type.startsWith('video/') || /\.(mp4|mov|webm|mkv)$/i.test(f.name)))
    if (files.length > ok.length) setErr(`Bỏ qua ${files.length - ok.length} tệp không phải ${isImg ? 'ảnh' : 'video'}.`)
    if (!ok.length) return
    const items: QItem[] = ok.sort((a, b) => a.name.localeCompare(b.name, 'vi', { numeric: true })).map((file) => ({
      key: ++qkey, file, sid: '', imageId: null, takeCode: null, match: null, confirmed: false, override: false,
      frameUrl: null, ranking: null, rankMsg: '', state: 'Đang đọc mã…', lip: null,
    }))
    setQueue((q) => [...q, ...items])
    try {
      const res = await flowApi.match(ctx.pid, mode, items.map((q) => q.file.name))
      setSceneList(res.scenes)
      items.forEach((q, i) => {
        const m = res.files[i]
        patch(q.key, { match: m, sid: m.scene_id ?? '', imageId: m.image_id, takeCode: m.parts ? m.take_code : null, state: '' })
        if (NEEDS_PICK.includes(m.status)) pickWork(q, m)
      })
    } catch (e: any) {
      items.forEach((q) => patch(q.key, { state: `✗ ${e.message}` }))
    }
  }

  /** Người dựng chọn cảnh (từ ô chọn hoặc từ ảnh so sánh): bỏ mã take của cảnh cũ, server tự cấp mã đúng. */
  const choose = (q: QItem, sid: string, imageId: string | null = null) => {
    const same = !!q.match && sid === q.match.scene_id
    patch(q.key, { sid, confirmed: !!sid, imageId: same && !imageId ? q.match!.image_id : imageId, takeCode: same && q.match!.parts ? q.match!.take_code : null })
  }

  const importOne = async (file: File, sid: string, imageId: string | null, takeCode: string | null, approvedNow: Set<string>,
    lip: boolean | null = null) => {
    const row = all.find((r) => r.scene_id === sid)
    const res: FlowImportResult = await flowApi.importFile(ctx.pid, file, sid, mode, isImg ? null : imageId, takeCode,
      isImg ? null : tool, isImg ? null : lip)
    const { flow_import: info, ...st } = res
    ctx.setState(st)
    if (isImg && autoApprove && !row?.approved_image_id && !approvedNow.has(sid)) {
      approvedNow.add(sid)
      ctx.setState(await api.approveImage(ctx.pid, sid, info.record_id))
    }
    return info
  }

  const runQueue = async () => {
    setBusy(true)
    const approvedNow = new Set<string>()
    const warns: string[] = []
    for (const q of queue) {
      if (!ready(q)) continue
      patch(q.key, { state: 'Đang tải lên…' })
      try {
        const info = await importOne(q.file, q.sid, q.imageId, q.takeCode, approvedNow, q.lip)
        patch(q.key, { state: `✓ Đã nhập · ${info.take_code}${info.warnings.length ? ' · ⚠ ' + info.warnings.join(' ') : ''}` })
        if (info.needs_update) warns.push(`${sceneCode(q.sid)}: clip gắn ảnh v${String(info.image_version).padStart(2, '0')} (ảnh cũ) — cảnh cần cập nhật.`)
      } catch (e: any) {
        patch(q.key, { state: `✗ ${e.message}` })
      }
    }
    setBusy(false)
    if (warns.length) setNotice(warns.join(' '))
    load()
  }

  const confirmSuggestions = () =>
    setQueue((x) => x.map((q) => (needsPick(q) && !q.confirmed && q.match!.status !== 'sai_du_an' && q.sid && q.ranking?.[0]?.scene_id === q.sid
      ? { ...q, confirmed: true, imageId: rankImage(q.ranking[0]) } : q)))

  const clearQueue = () => {
    setQueue([])
    urls.current.forEach((u) => URL.revokeObjectURL(u))
    urls.current = []
  }

  // ---------------------------------------------------------------- tải lên theo từng hàng (dùng mã take của hàng)
  const rowUpload = async (file: File) => {
    const sid = rowTarget.current
    const row = all.find((r) => r.scene_id === sid)
    if (!row) return
    setBusy(true)
    setNotice('')
    try {
      const m = (await flowApi.match(ctx.pid, mode, [file.name])).files[0]
      if (m.parts && (m.status === 'sai_du_an' || (m.scene_id && m.scene_id !== sid)) &&
          !window.confirm(`Tên tệp mang mã ${m.parts.text.toUpperCase()} (${m.status === 'sai_du_an' ? 'của dự án khác' : `cảnh ${sceneCode(m.scene_id!)}`}). Vẫn nhập vào cảnh ${row.code}?`)) return
      const info = await importOne(file, sid, isImg ? null : row.image_id ?? null, row.take_code, new Set())
      setNotice(`Đã nhập ${row.code} · ${info.take_code}${info.warnings.length ? ' · ⚠ ' + info.warnings.join(' ') : ''}`)
      load()
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy(false)
    }
  }

  const pending = queue.filter(ready).length
  const waitingPick = queue.filter((q) => needsPick(q) && !q.state.startsWith('✓') && !ready(q)).length
  const suggestable = queue.filter((q) => needsPick(q) && !q.confirmed && q.match!.status !== 'sai_du_an' && q.sid && q.ranking?.[0]?.scene_id === q.sid).length

  const picker = (q: QItem) => {
    const m = q.match!
    const cands: (FlowSceneBrief & Partial<RankRow>)[] = q.ranking ? q.ranking.slice(0, 3) : m.candidates
    return (
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-start', padding: '4px 0 6px' }}>
        <div style={{ width: 200 }}>
          <div className="muted small">Khung hình tệp tải lên</div>
          {q.frameUrl
            ? <img src={q.frameUrl} alt="" style={{ width: 200, aspectRatio: '16/9', objectFit: 'cover', borderRadius: 4, border: '2px solid var(--accent2)' }} />
            : <div className="muted small" style={{ width: 200, aspectRatio: '16/9', display: 'grid', placeItems: 'center', border: '1px dashed var(--line)', borderRadius: 4 }}>{q.rankMsg || '…'}</div>}
        </div>
        {cands.map((c) => {
          const on = q.sid === c.scene_id && q.confirmed
          const img = c.match_thumb_url ?? c.thumb_url ?? c.image_url
          const useId = rankImage(c)
          const old = !isImg && !!useId && useId === c.match_image_id && !c.match_is_approved
          return (
            <button key={c.scene_id} type="button" disabled={busy || q.state.startsWith('✓')}
              onClick={() => choose(q, c.scene_id, useId)}
              style={{ width: 200, padding: 4, display: 'flex', flexDirection: 'column', alignItems: 'stretch', gap: 2, textAlign: 'left',
                borderColor: on ? 'var(--green)' : undefined, boxShadow: on ? '0 0 0 1px var(--green) inset' : undefined }}>
              {img
                ? <img src={img} alt="" style={{ width: '100%', aspectRatio: '16/9', objectFit: 'cover', borderRadius: 4 }} />
                : <div className="muted small" style={{ aspectRatio: '16/9', display: 'grid', placeItems: 'center' }}>chưa có ảnh</div>}
              <span className="small"><b>{c.code}</b> · {c.label || '—'} {c.score != null && <span className="muted">· giống {pct(c.score)}</span>}</span>
              {old && <span className="small warn">khớp ảnh cũ v{String(c.match_image_version).padStart(2, '0')} → clip gắn ảnh này, cảnh cần cập nhật</span>}
              <span className="small" style={{ color: on ? 'var(--green)' : 'var(--accent2)' }}>{on ? '✓ Đã chọn cảnh này' : 'Chọn cảnh này'}</span>
            </button>
          )
        })}
        <div className="small" style={{ minWidth: 180, flex: 1 }}>
          {q.rankMsg && q.frameUrl && <div className="muted">{q.rankMsg}</div>}
          {q.ranking && <div className="muted">Gợi ý theo độ giống hình ảnh — chỉ để tham khảo, hãy nhìn kỹ trước khi chọn.</div>}
          {m.status === 'sai_du_an' && (
            <label className="inline small" style={{ marginTop: 6 }}>
              <input type="checkbox" checked={q.override} disabled={busy} onChange={(e) => patch(q.key, { override: e.target.checked })} />
              Vẫn nhập vào dự án này ({data?.project_code}) — tệp được cấp mã take mới
            </label>
          )}
          {!q.confirmed && q.sid && <div className="warn" style={{ marginTop: 6 }}>Bấm vào ảnh cảnh đúng (hoặc chọn ở ô bên trên) để xác nhận.</div>}
        </div>
      </div>
    )
  }

  return (
    <Modal title={isImg ? 'Làm ảnh bằng Google Flow (credit gói)' : 'Làm chuyển động bằng công cụ của bạn — giao việc & nhập clip'} onClose={onClose} wide>
      <div className={`flow-board ${drag ? 'drag' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(Array.from(e.dataTransfer.files)) }}>
        <div className="flow-head">
          {(isImg || tool === 'flow') && (
            <a className={`btn ${isImg ? 'primary' : ''}`} href={data?.flow_url ?? 'https://labs.google/fx/tools/flow'} target="_blank" rel="noreferrer">Mở Google Flow ↗</a>
          )}
          <a className={`btn ${isImg ? '' : 'primary'}`} href={api.flowPackUrl(ctx.pid, rows.map((r) => r.scene_id), mode)} download
            title={isImg ? undefined : 'Ảnh khung đầu + đoạn nhạc / giọng đúng mốc từng cảnh + chỉ dẫn chuyển động + bảng Excel'}>
            {isImg ? `Tải gói .zip (${rows.length} cảnh)` : `Tải gói làm chuyển động (${rows.filter((r) => r.image_url).length} cảnh)`}
          </a>
          <button onClick={() => bulkRef.current?.click()}>{isImg ? 'Chọn tệp tải từ Flow…' : 'Chọn clip đã làm…'}</button>
          {!isImg && (
            <label className="inline small" title="Ghi trên clip nhập về — để thống kê và biết làm lại bằng gì">
              Công cụ đã dùng:
              <select value={tool} onChange={(e) => setTool(e.target.value as MotionTool)} disabled={busy}>
                {MOTION_TOOLS.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
              </select>
            </label>
          )}
          <input ref={bulkRef} type="file" accept={accept} multiple hidden onChange={(e) => { addFiles(Array.from(e.target.files ?? [])); e.target.value = '' }} />
          {data?.project_code && <span className="tag" title="Mã dự án — đứng đầu mọi mã take">Mã dự án {data.project_code}</span>}
          {!sceneIds?.length && (
            <label className="inline small"><input type="checkbox" checked={onlyTodo} onChange={(e) => setOnlyTodo(e.target.checked)} /> Chỉ cảnh còn thiếu {isImg ? 'ảnh duyệt' : 'clip'}</label>
          )}
          {isImg && <label className="inline small"><input type="checkbox" checked={autoApprove} onChange={(e) => setAutoApprove(e.target.checked)} /> Tự duyệt ảnh nhập về nếu cảnh chưa có ảnh duyệt</label>}
        </div>
        <p className="muted small">
          {isImg
            ? <>Trong Flow: tải ảnh tham chiếu làm <b>Ingredients</b>, chọn tỷ lệ <b>16:9</b>, dán prompt từng cảnh, tải ảnh về.</>
            : <>App đã lo kịch bản, cảnh, nhân vật, ảnh. <b>Chuyển động bạn tự làm</b> bằng công cụ quen dùng và tự chỉnh tới khi ưng:
              lấy <b>ảnh khung đầu</b> của cảnh (image-to-video), làm đủ <b>số giây / số khung</b> ghi ở mỗi hàng, theo chỉ dẫn chủ thể /
              môi trường / máy quay. Cảnh <b>HÁT NHÉP</b>: dùng đúng tệp <b>⤓ giọng</b> (không có thì <b>⤓ nhạc</b>) của cảnh, tốc độ 1×,
              clip bắt đầu ở đầu cảnh.{tool === 'flow' && <> Flow: <b>Frames to Video</b>, 16:9, 8 giây (dài hơn: <b>Extend</b>) — dùng credit gói, không tốn tiền API.</>}</>}
          {' '}Đặt tên tệp <b>đúng mã lượt</b> của cảnh (bấm <b>Chép tên tệp</b>, vd <code>{all[0]?.suggested_filename ?? `${data?.project_code ?? 'MV001'}_C01_imgV01_take01.${isImg ? 'png' : 'mp4'}`}</code>;
          bản thứ hai: <code>…_take02</code>) rồi <b>kéo thả vào bảng này</b> — app gắn đúng cảnh{isImg ? '' : ' và đúng phiên bản ảnh khung đầu'}.
          Tệp lỡ đổi tên: app so khung hình với ảnh các cảnh để bạn chọn.
          {!isImg && <> Muốn dựng thẳng trong Premiere: xuất <b>bộ Premiere</b> ở bước Xuất (cảnh chưa có clip là ảnh tĩnh, kèm ảnh gốc + chỉ dẫn) rồi thay bằng clip của bạn.</>}
        </p>
        {err && <p className="error small" onClick={() => setErr('')}>{err}</p>}
        {notice && <p className="warn small" onClick={() => setNotice('')}>{notice}</p>}

        {queue.length > 0 && (
          <div className="export-card">
            <b>Tệp chờ nhập ({queue.length})</b>
            <table className="table small">
              <tbody>
                {queue.flatMap((q) => {
                  const m = q.match
                  const done = q.state.startsWith('✓')
                  const out = [
                    <tr key={q.key}>
                      <td style={{ wordBreak: 'break-all' }}>{q.file.name} <span className="muted">({(q.file.size / 1e6).toFixed(1)} MB)</span></td>
                      <td style={{ minWidth: 200 }}>
                        {m ? <><Badge status={m.status} isImg={isImg} />{m.take_code && m.status !== 'sai_du_an' && <code className="small" style={{ marginLeft: 6 }}>{m.take_code}</code>}
                          {m.message && m.status !== 'ok' && <div className={m.status === 'sai_du_an' || m.status === 'khong_khop' ? 'error' : 'muted'}>{m.message}</div>}</>
                          : <span className="muted">…</span>}
                      </td>
                      <td>
                        <select value={q.sid} disabled={busy || done || !m} onChange={(e) => choose(q, e.target.value)}>
                          <option value="">— bỏ qua —</option>
                          {scenesForPick.map((r) => <option key={r.scene_id} value={r.scene_id}>{r.code} · {r.label}</option>)}
                        </select>
                      </td>
                      {!isImg && (() => {
                        const sr = all.find((r) => r.scene_id === q.sid)
                        const on = q.lip ?? !!sr?.lipsync
                        return (
                          <td>
                            <label className="inline small" title="Clip hát nhép: khi xuất phát đúng tốc độ 1× từ đầu cảnh, dịch khung được, kiểm tra khẩu hình được">
                              <input type="checkbox" checked={on} disabled={busy || done || !q.sid} onChange={(e) => patch(q.key, { lip: e.target.checked })} /> hát nhép
                            </label>
                          </td>
                        )
                      })()}
                      <td className={q.state.startsWith('✗') ? 'error' : done ? 'ok' : ''} style={{ maxWidth: 260 }}>
                        {q.state || (m && !q.sid ? <span className="muted">bỏ qua</span> : m && needsPick(q) && !ready(q) ? <span className="warn">Cần xác nhận cảnh</span> : m ? <span className="ok">Sẵn sàng</span> : '')}
                      </td>
                    </tr>,
                  ]
                  if (m && needsPick(q) && !done) out.push(<tr key={`${q.key}-pick`}><td colSpan={isImg ? 4 : 5} style={{ borderTop: 'none' }}>{picker(q)}</td></tr>)
                  return out
                })}
              </tbody>
            </table>
            <div className="row-end">
              {waitingPick > 0 && <span className="small warn">{waitingPick} tệp chờ xác nhận cảnh</span>}
              {suggestable > 0 && <button disabled={busy} onClick={confirmSuggestions} title="Chỉ các tệp mà tên đoán được cảnh VÀ khung hình giống nhất cũng là cảnh đó">Xác nhận {suggestable} gợi ý trùng khớp</button>}
              <button className="ghost" disabled={busy} onClick={clearQueue}>Xóa danh sách</button>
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
                  {!isImg && r.frames != null && <div className="muted" title="Số khung cần ở fps xuất (khung bắt đầu trên timeline)">{r.frames} khung · từ khung {r.frame_start}</div>}
                  {!isImg && r.lipsync && <div><span className="tag" style={{ color: 'var(--accent2)' }}>HÁT NHÉP</span></div>}
                  {!isImg && r.needs_extend && tool === 'flow' && <div className="warn">dài hơn 8s → Extend</div>}
                  {!isImg && r.needs_update && <div className="warn">cần cập nhật (có clip từ ảnh cũ)</div>}
                </td>
                <td className="flow-media">
                  {isImg
                    ? (r.refs?.length ? r.refs.map((f) => <a key={f.id} href={f.url} download={f.filename} title={f.label}><img src={f.url} alt="" /></a>) : <span className="muted">không có tham chiếu</span>)
                    : r.image_url ? <>
                      <a href={r.image_url} download={r.frame_filename} title="Tải ảnh khung đầu (tên tệp = mã lượt)"><img src={r.image_url} alt="" /><div>⤓ khung đầu v{String(r.image_version ?? 0).padStart(2, '0')}</div></a>
                      {ctx.state.project.audio?.path && (
                        <div className="small">
                          <a href={flowApi.audioSliceUrl(ctx.pid, r.scene_id, 'mix')} download title="Đoạn nhạc đúng mốc của cảnh (WAV 48 kHz)">⤓ nhạc</a>
                          {r.audio_vocal && <> · <a href={flowApi.audioSliceUrl(ctx.pid, r.scene_id, 'vocal')} download title="Đoạn giọng tách đúng mốc — dùng cho hát nhép">⤓ giọng</a></>}
                        </div>
                      )}
                    </> : <span className="warn">chưa duyệt ảnh</span>}
                </td>
                <td className="flow-prompt">
                  {r.lyrics && <div className="muted">♪ {r.lyrics}</div>}
                  {isImg && r.action_vi && <div>{r.action_vi}</div>}
                  {!isImg && r.motion_vi && (r.motion_vi.subject || r.motion_vi.environment || r.motion_vi.camera || r.motion_vi.action) && (
                    <div className="motion-notes">
                      {r.motion_vi.action && <div><b>Nội dung:</b> {r.motion_vi.action}</div>}
                      {r.motion_vi.subject && <div><b>Chủ thể:</b> {r.motion_vi.subject}</div>}
                      {r.motion_vi.environment && <div><b>Môi trường:</b> {r.motion_vi.environment}</div>}
                      {r.motion_vi.camera && <div><b>Máy quay:</b> {r.motion_vi.camera}</div>}
                    </div>
                  )}
                  <div className="prompt-preview">{r.prompt}</div>
                </td>
                <td className="flow-actions">
                  <button className="small" onClick={() => copyPrompt(r)}>{copied === `p:${r.scene_id}` ? '✓ Đã chép' : 'Chép prompt'}</button>
                  {r.suggested_filename && (
                    <>
                      <div className="small muted">{isImg ? 'Tên tệp tải về:' : 'Đặt tên clip:'}</div>
                      <code className="small" style={{ display: 'block', wordBreak: 'break-all', marginBottom: 4 }} title="Mã take tiếp theo: dự án_cảnh_phiên bản ảnh_lần làm">{r.suggested_filename}</code>
                      <button className="small" onClick={() => copyName(r)}>{copied === `f:${r.scene_id}` ? '✓ Đã chép tên' : 'Chép tên tệp'}</button>
                    </>
                  )}
                  <button className="small" disabled={busy || (!isImg && !r.image_url)} onClick={() => { rowTarget.current = r.scene_id; rowRef.current?.click() }}>
                    Tải {isImg ? 'ảnh' : 'clip'} lên…
                  </button>
                  <div className="small">
                    {isImg
                      ? <>{r.images ? `${r.images} ảnh` : 'chưa có ảnh'}{r.flow_images ? ` (${r.flow_images} từ Flow)` : ''}{r.approved_image_id ? ' · ✓ đã duyệt' : ''}</>
                      : <>{r.clips ? `${r.clips} clip` : 'chưa có clip'}{r.approved_clip_id ? ' · ✓ đã chọn' : ''}</>}
                    {r.flow_takes.length > 0 && <div className="muted" title={r.flow_takes.map((t) => t.code).join('\n')}>đã nhập {r.flow_takes.length} take</div>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <input ref={rowRef} type="file" accept={accept} hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) rowUpload(f); e.target.value = '' }} />
        <div className="drop-hint">{isImg ? 'Kéo thả ảnh tải từ Flow vào bất kỳ đâu trong bảng này' : 'Kéo thả clip đã làm (mọi công cụ) vào bất kỳ đâu trong bảng này'}</div>
      </div>
    </Modal>
  )
}

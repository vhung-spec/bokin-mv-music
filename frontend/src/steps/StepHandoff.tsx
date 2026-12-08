import { useEffect, useState } from 'react'
import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import type { FlowBoardData, FlowRow } from '../types'
import { fmt, useToast } from '../util'
import { copyText, flowApi } from '../flowApi'
import OpsCard from '../components/OpsCard'
import { STATE_TEXT } from '../editor/ReviewArea'
import { BudgetCard, ExportCard } from './StepExport'
import HandoffThumbCard from '../thumbnail/HandoffThumbCard'

/** 1.5 — khu 4 "Bàn giao": app dừng ở ảnh. Tải gói bàn giao (ảnh + prompt + nhạc từng cảnh) và bộ Premiere ảnh tĩnh
 *  cho người làm chuyển động / dựng MV ngoài app. App không nhận clip về, không hát nhép, không xuất MV hoàn chỉnh. */
export default function StepHandoff() {
  const ctx = useProject()
  const toast = useToast()
  const pid = ctx.pid
  const p = ctx.state.project
  const [board, setBoard] = useState<FlowBoardData | null>(null)
  const [err, setErr] = useState('')
  const [aspect, setAspect] = useState('16:9')
  const kar = { enabled: false, size: 64, sung: '#FFD23F', unsung: '#FFFFFF', position: 'bottom', ...((p.settings as any)?.karaoke ?? {}) }
  const setKar = (patch: object) => ctx.run(api.patchProject(pid, { settings: { karaoke: { ...kar, ...patch } } }))
  useEffect(() => {
    api.flowBoard(pid, 'video').then((b) => { setBoard(b); setErr('') }).catch((e) => { setBoard(null); setErr(e.message) })
  }, [pid, p.rev, ctx.state.scenes.length])

  const scenes = ctx.state.scenes
  const approved = scenes.filter((s) => s.approved_image_id)
  const missing = scenes.filter((s) => !s.approved_image_id)
  const still = scenes.filter((s) => s.approved_image_id && s.data.hold_still)
  const rv = ctx.state.review
  const rvState = rv?.state ?? 'chua_duyet'
  const openFixes = (ctx.state.comments ?? []).filter((c) => c.status === 'open' && c.kind === 'fix').length
  const running = ctx.jobsFor(null, ['export']).filter((j) => ACTIVE.includes(j.status))
  const start = (kind: string, msg: string) => ctx.run(api.exportJob(pid, kind, newKey(), aspect, kar.enabled), msg)
  const canPack = approved.length > approved.filter((s) => s.data.hold_still).length
  const copy = async (text: string, what: string) => { await copyText(text); toast(`Đã chép ${what}`, 'ok') }
  const thumbOf = (r: FlowRow) => scenes.find((s) => s.id === r.scene_id)?.images.find((i) => i.approved)?.thumb ?? r.image_url ?? null
  const allPrompts = (board?.rows ?? []).filter((r) => r.image_url)
    .map((r) => `${r.code} · ${fmt(r.start)}–${fmt(r.end)} (${r.seconds.toFixed(1)}s)\n${r.prompt}`).join('\n\n')

  return (
    <div className="step-export step-handoff">
      <section className="card">
        <h3>Bàn giao cho người làm chuyển động & dựng MV</h3>
        <p className="muted small">
          App dừng ở bước ảnh: không hát nhép, không nhận clip về, không xuất MV hoàn chỉnh. Người làm tải gói bàn giao, tự làm chuyển động bằng công cụ
          của mình, rồi dựng MV trong Premiere bằng bộ dựng ảnh tĩnh (thay từng ảnh bằng clip tự làm, giữ đúng mốc cảnh).
        </p>
        <div className="handoff-summary">
          <span className={`rv-state st-${rvState}`}>{STATE_TEXT[rvState]}</span>
          <span><b>{approved.length}</b>/{scenes.length} cảnh đã duyệt ảnh</span>
          {still.length > 0 && <span className="muted">{still.length} cảnh giữ ảnh tĩnh chủ đích (không cần làm chuyển động)</span>}
          {openFixes > 0 && <span className="warn">{openFixes} ghi chú cần sửa chưa xong</span>}
        </div>
        {(missing.length > 0 || rvState !== 'da_duyet') && (
          <ul className="warn small">
            {missing.length > 0 && <li>{missing.length} cảnh chưa duyệt ảnh ({missing.map((s) => `C${String(s.number).padStart(2, '0')}`).join(', ')}) — gói bàn giao chỉ gồm cảnh đã duyệt ảnh; bộ Premiere để màn đen ở các cảnh này.</li>}
            {rvState !== 'da_duyet' && <li>Nên duyệt toàn bài trước khi bàn giao (<a href={`#/p/${pid}/duyet/ca-bai`}>nghe cả bài & duyệt</a>).</li>}
          </ul>
        )}
        <div className="gen-row">
          {canPack ? (
            <a className="btn primary big" href={api.flowPackUrl(pid, [], 'video')} download
              title="Ảnh đã duyệt (khung đầu), prompt chuyển động tiếng Anh + chỉ dẫn tiếng Việt, nhạc cắt đúng mốc từng cảnh, bảng cảnh .csv, HUONG_DAN.txt">
              ⤓ Tải gói bàn giao (.zip)
            </a>
          ) : <button className="primary big" disabled title="Cần ít nhất một cảnh đã duyệt ảnh">⤓ Tải gói bàn giao (.zip)</button>}
          <button disabled={running.length > 0} onClick={() => start('premiere', 'Đang gom bộ dựng Premiere…')}
            title="Ảnh tĩnh từng cảnh + nhạc gốc + XML timeline 24 fps; người dựng thay ảnh bằng clip tự làm">Xuất bộ dựng Premiere (ảnh tĩnh)</button>
          <button disabled={running.length > 0} onClick={() => start('draft', 'Đang xuất bản xem thử…')}
            title="MP4 720p dựng bằng ảnh đã duyệt theo đúng nhạc — để nghe / xem lại cả bài, không phải MV hoàn chỉnh">Xuất bản xem thử (ảnh tĩnh, 720p)</button>
          {allPrompts && <button className="ghost" onClick={() => copy(allPrompts, `prompt ${board!.rows.filter((r) => r.image_url).length} cảnh`)}>Chép tất cả prompt</button>}
        </div>
        <div className="gen-row small">
          <span>Tỷ lệ khung (bộ Premiere / bản xem thử)</span>
          <div className="seg">
            {[['16:9', '16:9'], ['9:16', '9:16 dọc'], ['1:1', '1:1 vuông']].map(([k, l]) => (
              <button key={k} className={aspect === k ? 'on' : ''} onClick={() => setAspect(k)}>{l}</button>
            ))}
          </div>
          <label className="inline"><input type="checkbox" checked={!!kar.enabled} onChange={(e) => setKar({ enabled: e.target.checked })} /> Chữ karaoke trong bản xem thử</label>
        </div>
        {running.map((j) => (
          <div key={j.id} className="job-inline"><span className="spinner" /> {j.message} <progress value={j.progress} max={1} /></div>
        ))}
        <details className="small">
          <summary>Trong gói bàn giao có gì</summary>
          <ul>
            <li><code>frames/</code> — ảnh đã duyệt của từng cảnh, dùng làm khung đầu khi làm chuyển động.</li>
            <li><code>audio/</code> — đoạn nhạc cắt đúng mốc của từng cảnh (để canh nhịp).</li>
            <li><code>chuyen_dong.csv</code> / <code>prompts.txt</code> — mã cảnh, mốc trong bài, số giây và số khung (24 fps), chỉ dẫn chuyển động tiếng Việt, prompt tiếng Anh.</li>
            <li><code>HUONG_DAN.txt</code> — cách đặt tên tệp và cách thay ảnh bằng clip trong bộ Premiere.</li>
          </ul>
        </details>
      </section>

      <section className="card">
        <div className="gen-row">
          <h3 style={{ margin: 0 }}>Từng cảnh</h3>
          <span className="muted small">mốc theo nhạc gốc · {board ? board.rows.length : '…'} cảnh cần làm chuyển động</span>
        </div>
        {err && <p className="muted small">{err}</p>}
        {board && board.rows.length === 0 && <p className="muted">Chưa có cảnh nào.</p>}
        {board && board.rows.length > 0 && (
          <div className="handoff-table-wrap">
            <table className="table small handoff-table">
              <thead><tr><th>Ảnh</th><th>Cảnh</th><th>Mốc</th><th>Chuyển động (tiếng Việt)</th><th>Prompt (EN)</th><th>Tải</th></tr></thead>
              <tbody>
                {board.rows.map((r) => {
                  const th = thumbOf(r)
                  const mv = r.motion_vi
                  return (
                    <tr key={r.scene_id}>
                      <td className="ho-thumb">{th ? <img src={th} alt="" /> : <span className="muted">chưa duyệt ảnh</span>}</td>
                      <td><b>{r.code}</b><div>{r.label}</div>{r.lyrics && <div className="muted">“{r.lyrics}”</div>}</td>
                      <td className="nowrap">{fmt(r.start)} – {fmt(r.end)}<div className="muted">{r.seconds.toFixed(2)}s{r.frames ? ` · ${r.frames} khung` : ''}</div></td>
                      <td>{mv ? <>
                        {mv.action && <div>{mv.action}</div>}
                        {mv.subject && <div className="muted">Chủ thể: {mv.subject}</div>}
                        {mv.camera && <div className="muted">Máy quay: {mv.camera}</div>}
                      </> : <span className="muted">—</span>}</td>
                      <td className="ho-prompt">
                        <div className="ho-prompt-text">{r.prompt || <span className="muted">—</span>}</div>
                        {r.prompt && <button className="ghost small" onClick={() => copy(r.prompt, `prompt ${r.code}`)}>Chép</button>}
                      </td>
                      <td className="nowrap">
                        {r.image_url && <a className="btn small ghost" href={r.image_url} download={r.frame_filename || undefined}>⤓ Ảnh</a>}
                        {p.audio && <a className="btn small ghost" href={flowApi.audioSliceUrl(pid, r.scene_id, 'mix')} download>⤓ Nhạc</a>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <HandoffThumbCard pid={pid} scenes={scenes} />

      <section className="card">
        <h3>Các bản đã xuất</h3>
        {ctx.state.exports.length === 0 && <p className="muted">Chưa có bản xuất nào.</p>}
        {ctx.state.exports.map((e) => <ExportCard key={e.id} e={e} />)}
      </section>
      <BudgetCard />
      <OpsCard imagesOnly />
    </div>
  )
}

import { useEffect, useState } from 'react'
import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import type { ExportItem } from '../types'
import { fmt, timeAgo } from '../util'

export default function StepExport() {
  const ctx = useProject()
  const [plan, setPlan] = useState<{ snapshot: any[]; warnings: string[] } | null>(null)
  useEffect(() => {
    api.exportPlan(ctx.pid, 'final').then(setPlan).catch(() => setPlan(null))
  }, [ctx.state.project.rev, ctx.state.scenes.length])
  const running = ctx.jobsFor(null, ['export']).filter((j) => ACTIVE.includes(j.status))
  const start = (kind: string, msg: string) => ctx.run(api.exportJob(ctx.pid, kind, newKey()), msg)
  const scenes = ctx.state.scenes
  return (
    <div className="step-export">
      <section className="card">
        <h3>Xuất MV</h3>
        <p className="muted small">
          MP4 1920×1080, 16:9, 24 fps, H.264/AAC. Nhạc gốc chạy liên tục từ đầu đến cuối; âm thanh do model video tự sinh bị loại bỏ. Xuất lại chỉ dựng
          lại các cảnh đã thay đổi.
        </p>
        <div className="gen-row">
          <button className="primary big" disabled={running.length > 0} onClick={() => start('final', 'Đang xuất MV…')}>Xuất MV 1080p</button>
          <button disabled={running.length > 0} onClick={() => start('draft', 'Đang xuất bản nháp…')}>Xuất bản nháp (ảnh tĩnh, 720p)</button>
          <button disabled={running.length > 0} onClick={() => start('premiere', 'Đang gom bộ dựng Premiere…')}>Xuất bộ dựng Premiere</button>
        </div>
        {running.map((j) => (
          <div key={j.id} className="job-inline"><span className="spinner" /> {j.message} <progress value={j.progress} max={1} /></div>
        ))}
        {plan && plan.warnings.length > 0 && (
          <ul className="warn small">{plan.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        )}
        {plan && (
          <table className="table small">
            <thead><tr><th>Cảnh</th><th>Thời gian</th><th>Khung hình</th><th>Dùng</th><th>Xử lý độ dài</th></tr></thead>
            <tbody>
              {plan.snapshot.map((r) => {
                const s = scenes.find((x) => x.id === r.scene_id)
                return (
                  <tr key={r.scene_id}>
                    <td><b>{String(r.index).padStart(2, '0')}</b> {s?.label}</td>
                    <td>{s && `${fmt(s.start)} – ${fmt(s.end)}`}</td>
                    <td>{r.start_frame}–{r.end_frame} ({r.frames})</td>
                    <td>{r.kind === 'clip' ? `Clip v${r.clip_version} (ảnh v${r.image_version})` : r.kind === 'image' ? `Ảnh tĩnh v${r.image_version}` : 'Màn đen'}</td>
                    <td className="muted">{r.fit_note || (r.kind === 'clip' && r.source_in ? `trích từ ${r.source_in.toFixed(2)}s` : '')}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </section>
      <section className="card">
        <h3>Các bản đã xuất</h3>
        {ctx.state.exports.length === 0 && <p className="muted">Chưa có bản xuất nào.</p>}
        {ctx.state.exports.map((e) => <ExportCard key={e.id} e={e} />)}
      </section>
    </div>
  )
}

function ExportCard({ e }: { e: ExportItem }) {
  const r = e.report || {}
  const name = { draft: 'Bản nháp', final: 'MV hoàn chỉnh', premiere: 'Bộ dựng Premiere' }[e.kind]
  const dl = e.path ? `/download/${e.path}` : '#'
  return (
    <div className="export-card">
      <div className="ex-head">
        <b>{name}</b> <span className="muted small">{timeAgo(e.created_at)}</span>
        {e.kind !== 'premiere' && <span className={r.ok ? 'ok' : 'warn'}>{r.ok ? '✓ Đạt kiểm tra kỹ thuật' : '⚠ Cần xem lại'}</span>}
        <a className="btn small" href={dl}>Tải về</a>
      </div>
      <div className="muted small"><code>{e.path}</code></div>
      {e.kind !== 'premiere' ? (
        <div className="ex-body">
          <video src={e.url} controls preload="metadata" />
          <div>
            <ul className="checks">
              {(r.checks || []).map((c: any) => (
                <li key={c.name} className={c.ok ? 'ok' : 'warn'}>{c.ok ? '✓' : '✗'} {c.name}: <span className="muted">{c.detail}</span></li>
              ))}
            </ul>
            {r.timing && (
              <p className="small muted">
                Thời gian dựng {r.timing.seconds_total}s · dựng lại {r.timing.rendered}/{r.timing.segments} đoạn (dùng lại {r.timing.reused}) · {r.size_mb} MB
              </p>
            )}
            {(r.warnings || []).length > 0 && <ul className="warn small">{r.warnings.map((w: string) => <li key={w}>{w}</li>)}</ul>}
          </div>
        </div>
      ) : (
        <div className="small">
          Thư mục <code>{r.folder}</code>: {(r.files || []).join(', ')}
        </div>
      )}
    </div>
  )
}

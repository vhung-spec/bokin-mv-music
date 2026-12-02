import { useEffect, useState } from 'react'
import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import type { ExportItem } from '../types'
import { fmt, timeAgo } from '../util'
import { MetricsTable, ProviderTable } from '../pages/MetricsPage'

export default function StepExport() {
  const ctx = useProject()
  const [plan, setPlan] = useState<{ snapshot: any[]; warnings: string[]; size?: number[] } | null>(null)
  const [metrics, setMetrics] = useState<any>(null)
  const [aspect, setAspect] = useState('16:9')
  const kar = { enabled: false, size: 64, sung: '#FFD23F', unsung: '#FFFFFF', position: 'bottom', ...((ctx.state.project.settings as any)?.karaoke ?? {}) }
  const setKar = (patch: object) => ctx.run(api.patchProject(ctx.pid, { settings: { karaoke: { ...kar, ...patch } } }))
  useEffect(() => {
    fetch(`/api/projects/${ctx.pid}/metrics`).then((r) => r.json()).then(setMetrics).catch(() => {})
  }, [ctx.state.project.rev, ctx.state.jobs.length])
  useEffect(() => {
    api.exportPlan(ctx.pid, 'final', aspect).then(setPlan).catch(() => setPlan(null))
  }, [ctx.state.project.rev, ctx.state.scenes.length, aspect])
  const running = ctx.jobsFor(null, ['export']).filter((j) => ACTIVE.includes(j.status))
  const start = (kind: string, msg: string) => ctx.run(api.exportJob(ctx.pid, kind, newKey(), aspect, kar.enabled), msg)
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
          <span className="small">Tỷ lệ khung</span>
          <div className="seg">
            {[['16:9', '16:9 YouTube'], ['9:16', '9:16 dọc (Shorts/TikTok)'], ['1:1', '1:1 vuông']].map(([k, l]) => (
              <button key={k} className={aspect === k ? 'on' : ''} onClick={() => setAspect(k)}>{l}</button>
            ))}
          </div>
          <label className="inline"><input type="checkbox" checked={!!kar.enabled} onChange={(e) => setKar({ enabled: e.target.checked })} /> In chữ karaoke từng chữ</label>
        </div>
        {kar.enabled && (
          <div className="gen-row small">
            <label className="inline">Cỡ chữ <input type="number" min={24} max={140} value={kar.size} style={{ width: 70 }} onChange={(e) => setKar({ size: +e.target.value })} /></label>
            <label className="inline">Màu đã hát <input type="color" value={kar.sung} onChange={(e) => setKar({ sung: e.target.value })} /></label>
            <label className="inline">Màu chưa hát <input type="color" value={kar.unsung} onChange={(e) => setKar({ unsung: e.target.value })} /></label>
            <label className="inline">Vị trí <select value={kar.position} onChange={(e) => setKar({ position: e.target.value })}>
              <option value="bottom">Dưới</option><option value="middle">Giữa</option><option value="top">Trên</option></select></label>
            <span className="muted">Mốc từng chữ chỉnh ở bước 1 (chạm nhịp từng chữ). Bản xuất luôn kèm file .srt để đăng phụ đề YouTube.</span>
          </div>
        )}
        <div className="gen-row">
          <button className="primary big" disabled={running.length > 0} onClick={() => start('final', 'Đang xuất MV…')}>Xuất MV {plan?.size ? `${plan.size[0]}×${plan.size[1]}` : ''}</button>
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
                    <td className="muted">
                      {r.chain ? `nối ${r.chain.length} clip · ` : ''}{r.fit_note || (r.kind === 'clip' && r.source_in ? `trích từ ${r.source_in.toFixed(2)}s` : '')}
                      {r.fade?.[0] ? ' · mờ vào' : ''}{r.fade?.[1] ? ' · mờ ra' : ''}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </section>
      {metrics && (
        <section className="card">
          <h3>Số liệu dự án</h3>
          <MetricsTable m={metrics} />
          <details>
            <summary className="small">Chi tiết theo dịch vụ</summary>
            <ProviderTable rows={metrics.theo_dich_vu} />
          </details>
        </section>
      )}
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
        <b>{name}</b> {r.aspect && r.aspect !== '16:9' && <span className="tag">{r.aspect}</span>} {r.karaoke && <span className="tag">karaoke</span>}
        <span className="muted small">{timeAgo(e.created_at)}</span>
        {r.srt && <a className="btn small ghost" href={`/download/${r.srt}`}>Phụ đề .srt</a>}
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

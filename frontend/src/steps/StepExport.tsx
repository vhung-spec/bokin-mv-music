import { useEffect, useMemo, useState } from 'react'
import { api, newKey } from '../api'
import { useAuth } from '../auth'
import { ACTIVE, useProject } from '../project'
import type { ExportItem } from '../types'
import { Modal, fmt, money, statusText, timeAgo } from '../util'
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
          <button disabled={running.length > 0} onClick={() => start('premiere', 'Đang gom bộ dựng Premiere…')}
            title="Media từng cảnh + nhạc gốc + XML timeline; kèm ảnh gốc đã duyệt (anh_goc/) và chỉ dẫn chuyển động (chuyen_dong.csv)">Xuất bộ dựng Premiere</button>
        </div>
        {plan && plan.snapshot.some((r) => r.kind === 'image') && (
          <p className="muted small">
            {plan.snapshot.filter((r) => r.kind === 'image').length} cảnh chưa có clip được dựng bằng <b>ảnh tĩnh</b>. Nhân viên có thể làm
            chuyển động rồi nhập clip ở bước 6, hoặc xuất <b>bộ dựng Premiere</b> và thay ảnh tĩnh bằng clip tự làm (bộ dựng có ảnh gốc
            đã duyệt trong <code>anh_goc/</code> và chỉ dẫn từng cảnh, cảnh nào hát nhép, trong <code>chuyen_dong.csv</code>).
          </p>
        )}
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
      <BudgetCard />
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

function BudgetCard() {
  const ctx = useProject()
  const auth = useAuth()
  const b = ctx.state.budget
  const [val, setVal] = useState<string>(b?.budget != null ? String(b.budget) : '')
  useEffect(() => setVal(b?.budget != null ? String(b.budget) : ''), [b?.budget])
  if (!b) return null
  const pct = b.budget ? Math.min(100, (b.spent / b.budget) * 100) : 0
  const save = () => ctx.run(api.patchProject(ctx.pid, { settings: { budget: val.trim() === '' ? null : Number(val) } }), 'Đã lưu ngân sách')
  return (
    <section className="card">
      <h3>Ngân sách dự án</h3>
      <p className="small">
        Tiền API đã dùng (ước tính theo đơn giá, gồm cả lượt lỗi{b.spent_verified ? `; đã xác minh ${money(b.spent_verified, b.currency)}` : ''}): <b>{money(b.spent, b.currency)}</b>
        {b.budget != null ? <> / {money(b.budget, b.currency)} · còn <b className={b.remaining! < 0 ? 'warn' : 'ok'}>{money(b.remaining, b.currency)}</b></> : ' · chưa đặt ngân sách (không giới hạn)'}
      </p>
      {b.budget != null && <div className={`budget-bar ${b.spent > b.budget ? 'over' : ''}`}><div style={{ width: `${pct}%` }} /></div>}
      {b.flow && (
        <p className="small">
          Credit Flow (gói Google AI, tính riêng): ~<b>{b.flow.credits_used}</b> credit cho {b.flow.takes_video} video + {b.flow.takes_image} ảnh
          {b.flow.credits_budget != null ? <> / {b.flow.credits_budget} · còn <b className={(b.flow.credits_remaining ?? 0) < 0 ? 'warn' : 'ok'}>{b.flow.credits_remaining}</b></> : ' · chưa đặt ngân sách credit'}
          {' '}<span className="muted">(ước tính theo [pricing.flow_credits])</span>
        </p>
      )}
      <p className="muted small">Khi đặt ngân sách, yêu cầu tạo ảnh/chuyển động tính phí vượt phần còn lại sẽ bị chặn trước khi gửi đi.</p>
      {auth.isAdmin ? (
        <div className="gen-row">
          <label className="inline">Ngân sách ({b.currency}) <input type="number" min={0} step="0.5" value={val} placeholder="không giới hạn" style={{ width: 120 }} onChange={(e) => setVal(e.target.value)} /></label>
          <button onClick={save}>Lưu ngân sách</button>
          <label className="inline">Credit Flow <input type="number" min={0} step="10" defaultValue={b.flow?.credits_budget ?? ''} placeholder="không giới hạn" style={{ width: 110 }}
            onBlur={(e) => ctx.run(api.patchProject(ctx.pid, { settings: { budget_flow_credits: e.target.value.trim() === '' ? null : Number(e.target.value) } }), 'Đã lưu ngân sách credit')} /></label>
        </div>
      ) : <p className="muted small">Chỉ quản trị đặt/sửa ngân sách.</p>}
    </section>
  )
}

function YoutubeDialog({ e, onClose }: { e: ExportItem; onClose: () => void }) {
  const ctx = useProject()
  const [cfg, setCfg] = useState<{ configured: boolean; status: string } | null>(null)
  const [f, setF] = useState({ title: '', description: '', tags: '', privacy: 'private' })
  const [captions, setCaptions] = useState(true)
  const [thumbScene, setThumbScene] = useState<string>('')
  const [thumb, setThumb] = useState<{ path: string; url: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const key = useMemo(() => newKey(), [])
  const approved = ctx.state.scenes.filter((s) => s.approved_image_id)
  useEffect(() => {
    api.ytDefaults(ctx.pid).then((d) => {
      setCfg(d)
      setF({ title: d.meta.title, description: d.meta.description, tags: d.meta.tags.join(', '), privacy: d.meta.privacy })
    }).catch(() => {})
    if (approved.length) setThumbScene(approved[0].id)
  }, [])
  const makeThumb = async () => {
    const r = await ctx.run(api.ytThumbnail(ctx.pid, thumbScene || null, f.title))
    if (r) setThumb(r)
  }
  const go = async () => {
    setBusy(true)
    const r = await ctx.run(api.ytUpload(ctx.pid, {
      export_id: e.id, title: f.title, description: f.description, privacy: f.privacy, captions,
      tags: f.tags.split(',').map((t) => t.trim()).filter(Boolean), thumbnail: thumb?.path ?? null, idempotency_key: key,
    }), 'Đã đưa vào hàng đợi đăng YouTube')
    setBusy(false)
    if (r) onClose()
  }
  return (
    <Modal title="Đăng MV lên YouTube" onClose={onClose} wide>
      {cfg && !cfg.configured && <p className="error small">{cfg.status}. Quản trị cần cấp OAuth của kênh (xem docs/VAN_HANH.md, mục YouTube).</p>}
      <div className="grid2 yt-form">
        <div>
          <label>Tiêu đề (≤ 100 ký tự)<input type="text" maxLength={100} value={f.title} onChange={(x) => setF({ ...f, title: x.target.value })} /></label>
          <label>Mô tả<textarea rows={9} value={f.description} onChange={(x) => setF({ ...f, description: x.target.value })} /></label>
          <label>Thẻ (cách nhau dấu phẩy)<input type="text" value={f.tags} onChange={(x) => setF({ ...f, tags: x.target.value })} /></label>
          <label>Chế độ hiển thị
            <select value={f.privacy} onChange={(x) => setF({ ...f, privacy: x.target.value })}>
              <option value="private">Riêng tư (khuyên dùng: duyệt lại trên YouTube rồi mới công khai)</option>
              <option value="unlisted">Không công khai (ai có link mới xem)</option>
              <option value="public">Công khai</option>
            </select>
          </label>
          <label className="inline small"><input type="checkbox" checked={captions} onChange={(x) => setCaptions(x.target.checked)} /> Tải kèm phụ đề tiếng Việt (.srt từ lời bài hát)</label>
        </div>
        <div>
          <label>Thumbnail từ ảnh cảnh
            <select value={thumbScene} onChange={(x) => { setThumbScene(x.target.value); setThumb(null) }}>
              {approved.map((s) => <option key={s.id} value={s.id}>Cảnh {s.number} · {s.label}</option>)}
            </select>
          </label>
          <button onClick={makeThumb} disabled={!approved.length || !f.title}>Tạo thumbnail 1280×720</button>
          {thumb && <p><img className="yt-thumb" src={thumb.url + '?v=' + encodeURIComponent(f.title)} alt="thumbnail" /></p>}
          <p className="muted small">Thumbnail tùy chỉnh chỉ dùng được khi kênh đã xác minh số điện thoại. Không có thumbnail thì YouTube tự chọn khung hình.</p>
        </div>
      </div>
      <div className="row-end">
        <button className="ghost" onClick={onClose}>Hủy</button>
        <button className="primary big" disabled={busy || !cfg?.configured || !f.title.trim()} onClick={go}>Đăng lên YouTube</button>
      </div>
    </Modal>
  )
}

function ExportCard({ e }: { e: ExportItem }) {
  const ctx = useProject()
  const auth = useAuth()
  const [yt, setYt] = useState(false)
  const ytJobs = ctx.state.jobs.filter((j) => j.kind === 'youtube' && j.request?.export_id === e.id)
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
        {e.kind === 'final' && auth.canEdit && <button className="small" onClick={() => setYt(true)}>Đăng YouTube…</button>}
      </div>
      {ytJobs.map((j) => (
        <div key={j.id} className="small">
          YouTube: <span className={`status s-${j.status}`}>{statusText(j.status, j)}</span>{' '}
          {j.result?.url ? <a href={j.result.url} target="_blank" rel="noreferrer">{j.result.url}</a> : j.message}{' '}
          {j.result?.privacy && <span className="tag">{j.result.privacy}</span>} {j.error && <span className="error">{j.error}</span>}
          {(j.result?.notes || []).map((n: string) => <span key={n} className="muted"> · {n}</span>)}
        </div>
      ))}
      {yt && <YoutubeDialog e={e} onClose={() => setYt(false)} />}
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

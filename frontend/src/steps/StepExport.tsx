import { useEffect, useMemo, useState } from 'react'
import { api, newKey } from '../api'
import { useAuth } from '../auth'
import { ACTIVE, useProject } from '../project'
import type { CheckItem, ExportCheck, ExportItem } from '../types'
import { Modal, fmt, money, statusText, timeAgo } from '../util'
import { MetricsTable, ProviderTable } from '../pages/MetricsPage'
import OpsCard from '../components/OpsCard'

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
  const start = (kind: string, msg: string, ack?: string[]) => ctx.run(api.exportJob(ctx.pid, kind, newKey(), aspect, kar.enabled, ack), msg)
  const scenes = ctx.state.scenes
  const [check, setCheck] = useState<ExportCheck | null>(null)
  const [tempDlg, setTempDlg] = useState(false)
  useEffect(() => {
    api.exportCheck(ctx.pid).then(setCheck).catch(() => setCheck(null))
  }, [ctx.state.project.rev, ctx.state.scenes.length, ctx.state.comments?.length])
  const startFinal = () => {
    if (check && check.counts.still_temp > 0) setTempDlg(true)
    else start('final', 'Đang xuất MV…', [])
  }
  return (
    <div className="step-export">
      {check && <CheckPanel check={check} />}
      {tempDlg && check && <TempStillDialog items={check.groups.still_temp} onClose={() => setTempDlg(false)}
        onGo={(ack) => { setTempDlg(false); start('final', 'Đang xuất MV…', ack) }} />}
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
          <button className="primary big" disabled={running.length > 0} onClick={startFinal}>Xuất bản chính {plan?.size ? `${plan.size[0]}×${plan.size[1]}` : ''}</button>
          <button disabled={running.length > 0} onClick={() => start('draft', 'Đang xuất bản nháp…')} title="Luôn xuất được, kể cả khi còn thiếu clip">Xuất nháp (ảnh tĩnh, 720p)</button>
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
      <OpsCard />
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

const GROUPS: { key: keyof ExportCheck['counts']; label: string; hint: string; cls: string }[] = [
  { key: 'clip', label: 'Dùng clip', hint: 'Cảnh đã có clip được chọn', cls: 'ok' },
  { key: 'still_intent', label: 'Ảnh tĩnh chủ đích', hint: 'Người dựng chọn giữ ảnh tĩnh', cls: '' },
  { key: 'still_temp', label: 'Ảnh tạm (thiếu clip)', hint: 'Chưa có clip — đang dùng ảnh tĩnh tạm', cls: 'amber' },
  { key: 'recheck', label: 'Cần duyệt lại', hint: 'Đổi sau lần duyệt, còn ghi chú cần sửa, clip từ ảnh cũ, clip hát ngắn…', cls: 'red' },
]

/** Bốn nhóm cảnh trước khi xuất; bấm số lượng để mở đúng danh sách. */
function CheckPanel({ check }: { check: ExportCheck }) {
  const ctx = useProject()
  const [open, setOpen] = useState<keyof ExportCheck['counts'] | null>(null)
  const list: CheckItem[] = open ? check.groups[open] : []
  const go = (sid: string, area: string) => {
    ctx.select(sid)
    window.location.hash = `#/p/${ctx.pid}/${area}`
  }
  return (
    <section className="card check-panel">
      <h3>Kiểm tra trước khi xuất</h3>
      <div className="check-tiles">
        {GROUPS.map((g) => (
          <button key={g.key} className={`tile ${g.cls} ${open === g.key ? 'on' : ''}`} onClick={() => setOpen(open === g.key ? null : g.key)} title={g.hint}>
            <b>{check.counts[g.key]}</b><span>{g.label}</span>
          </button>
        ))}
        {check.counts.black > 0 && (
          <button className={`tile red ${open === 'black' ? 'on' : ''}`} onClick={() => setOpen(open === 'black' ? null : 'black')}><b>{check.counts.black}</b><span>Chưa có ảnh (màn đen)</span></button>
        )}
      </div>
      {open && (
        <table className="table small">
          <thead><tr><th>Cảnh</th><th>Thời gian</th><th>Đang dùng</th><th>{open === 'recheck' ? 'Lý do' : ''}</th><th /></tr></thead>
          <tbody>
            {list.length === 0 && <tr><td colSpan={5} className="muted">Không có cảnh nào.</td></tr>}
            {list.map((x) => (
              <tr key={x.scene_id}>
                <td><b>{x.number}</b> {x.label}</td>
                <td>{fmt(x.start)} – {fmt(x.end)}</td>
                <td>{x.clip_version ? `clip v${x.clip_version}` : x.image_version ? `ảnh v${x.image_version}` : '—'}</td>
                <td>{x.reasons.map((r) => r.text).join(' · ')}</td>
                <td>
                  <button className="small ghost" onClick={() => go(x.scene_id, open === 'still_temp' ? 'giao-viec' : 'duyet')}>
                    {open === 'still_temp' ? 'Giao / nhập clip' : 'Mở cảnh'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted small">
        {check.review.state === 'da_duyet' ? '✓ Đã duyệt toàn bài, không cảnh nào đổi sau đó.' : check.review.state === 'chua_duyet' ? 'Chưa duyệt toàn bài (khu vực 3).' : 'Có thay đổi / ghi chú sau lần duyệt toàn bài — xem nhóm "Cần duyệt lại".'}
        {' '}Bản nháp luôn xuất được kể cả khi còn thiếu clip.
      </p>
    </section>
  )
}

/** Xuất bản chính khi còn ảnh tạm: hiện danh sách để người dựng quyết định từng cảnh. */
function TempStillDialog({ items, onClose, onGo }: { items: CheckItem[]; onClose: () => void; onGo: (ack: string[]) => void }) {
  const ctx = useProject()
  const [keep, setKeep] = useState<string[]>([])
  const go = async () => {
    for (const sid of keep) await ctx.run(api.patchScene(ctx.pid, sid, { data: { hold_still: true } }))
    onGo(items.filter((x) => !keep.includes(x.scene_id)).map((x) => x.scene_id))
  }
  return (
    <Modal title={`Còn ${items.length} cảnh dùng ảnh tạm (thiếu clip)`} onClose={onClose}>
      <p className="small">Với mỗi cảnh: tích <b>Giữ ảnh tĩnh chủ đích</b> nếu cảnh này nên là ảnh tĩnh; để trống nếu chỉ tạm dùng ảnh và sẽ thay clip sau. Danh sách được ghi vào báo cáo bản xuất.</p>
      <table className="table small">
        <tbody>
          {items.map((x) => (
            <tr key={x.scene_id}>
              <td><b>{x.number}</b> {x.label}</td>
              <td>{fmt(x.start)} – {fmt(x.end)}</td>
              <td><label className="inline"><input type="checkbox" checked={keep.includes(x.scene_id)}
                onChange={(e) => setKeep(e.target.checked ? [...keep, x.scene_id] : keep.filter((k) => k !== x.scene_id))} /> Giữ ảnh tĩnh chủ đích</label></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row-end">
        <button className="ghost" onClick={() => { onClose(); window.location.hash = `#/p/${ctx.pid}/giao-viec` }}>Quay lại giao / nhập clip</button>
        <button className="primary" onClick={go}>Xuất bản chính{items.length - keep.length ? ` với ${items.length - keep.length} ảnh tạm` : ''}</button>
      </div>
    </Modal>
  )
}

export function BudgetCard() {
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

export function ExportCard({ e }: { e: ExportItem }) {
  const ctx = useProject()
  const auth = useAuth()
  const [yt, setYt] = useState(false)
  const ytJobs = ctx.state.jobs.filter((j) => j.kind === 'youtube' && j.request?.export_id === e.id)
  const r = e.report || {}
  const clipFlow = ctx.settings?.clip_workflow === true
  const name = { draft: clipFlow ? 'Bản nháp' : 'Bản xem thử (ảnh tĩnh)', final: 'MV hoàn chỉnh', premiere: clipFlow ? 'Bộ dựng Premiere' : 'Bộ dựng Premiere (ảnh tĩnh)' }[e.kind]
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
            {r.counts && (
              <p className="small">
                {r.counts.clip} cảnh clip · {r.counts.still - r.counts.temp} ảnh tĩnh chủ đích ·{' '}
                <span className={r.counts.temp ? 'warn' : ''}>{r.counts.temp} ảnh tạm</span>
                {r.temp_ack?.by ? <span className="muted"> (đồng ý xuất: {r.temp_ack.by}, {new Date(r.temp_ack.at).toLocaleString('vi-VN')})</span> : null}
              </p>
            )}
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

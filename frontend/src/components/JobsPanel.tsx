import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import { kindText, money, statusText, timeAgo } from '../util'

export default function JobsPanel({ onClose }: { onClose: () => void }) {
  const ctx = useProject()
  const jobs = ctx.state.jobs
  const scenes = ctx.state.scenes
  const num = (sid: string | null) => scenes.find((s) => s.id === sid)?.number
  return (
    <div className="drawer">
      <div className="drawer-head">
        <h3>Hàng đợi tác vụ</h3>
        <button className="ghost" onClick={onClose}>✕</button>
      </div>
      <p className="muted small">Trạng thái và mã yêu cầu phía dịch vụ được lưu lại; tải lại trang vẫn theo dõi tiếp, không gửi trùng.</p>
      <div className="jobs">
        {jobs.length === 0 && <p className="muted">Chưa có tác vụ.</p>}
        {jobs.map((j) => (
          <div key={j.id} className={`job st-${j.status}`}>
            <div className="job-top">
              <b>{kindText(j.kind)}</b> {j.scene_id && <span className="tag">Cảnh {num(j.scene_id) ?? j.scene_id}</span>}
              <span className={`status s-${j.status}`}>{statusText(j.status)}</span>
            </div>
            <div className="small muted">
              {j.provider} {j.paid ? '· tính phí' : ''} {j.cost_estimate ? `· ước tính ${money(j.cost_estimate)}` : ''} · {timeAgo(j.created_at)}
              {j.provider_job_id && <> · mã dịch vụ <code>{j.provider_job_id}</code></>}
            </div>
            {ACTIVE.includes(j.status) && <progress value={j.progress} max={1} />}
            <div className="small">{j.message}</div>
            {j.error && j.status === 'failed' && <div className="small error">{j.error}</div>}
            <div className="job-actions">
              {(ACTIVE.includes(j.status) || j.status === 'unknown') && (
                <button className="small ghost" onClick={() => ctx.run(api.cancelJob(j.id)).then(() => ctx.refresh())}>Hủy</button>
              )}
              {j.status === 'unknown' && (
                <button className="small" onClick={async () => {
                  const r = await ctx.run(api.checkJob(j.id))
                  if (r) alert(r.message)
                  ctx.refresh()
                  ctx.watchJobs()
                }}>Kiểm tra trạng thái</button>
              )}
              {['failed', 'cancelled'].includes(j.status) && ['image', 'video', 'export'].includes(j.kind) && (
                <button className="small" onClick={() => {
                  if (j.paid && !confirm('Gửi lại sẽ tạo một lượt tính phí mới. Tiếp tục?')) return
                  ctx.run(api.retryJob(j.id, newKey()), 'Đã gửi lại').then(() => ctx.refresh())
                }}>Gửi lại</button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

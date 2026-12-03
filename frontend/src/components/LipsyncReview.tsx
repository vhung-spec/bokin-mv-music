import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import { Modal, fmt, usePlayback } from '../util'
import { CHECKS } from './LipsyncBox'

/** Tổng quan hát nhép: mọi câu có lời, lượt đang dùng, dịch khung, kết quả tự động, checklist; lệch đầu/giữa/cuối bài. */
export default function LipsyncReview({ onClose }: { onClose: () => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const sung = ctx.state.scenes.filter((s) => s.data.section === 'hat')
  const drift = (ctx.state.project.settings as any)?.lipsync_drift
  const running = ctx.jobsFor(null, ['lipsync_drift']).some((j) => ACTIVE.includes(j.status))
  const done = sung.filter((s) => (s.data.lipsync_review as any)?.approved).length
  return (
    <Modal title={`Duyệt hát nhép — ${done}/${sung.length} câu đã duyệt`} onClose={onClose} wide>
      <p className="muted small">
        Nghiệm thu ở tốc độ 1×: vào đúng chữ đầu, theo kịp âm tiết nhanh, ngân tự nhiên, ngừng khi giọng dứt. Lệch đều → dịch khung;
        môi sai giữa câu → tạo lại riêng câu đó. Một bản chỉ có chuyển động đầu / máy quay là chưa đạt.
      </p>
      <table className="table small">
        <thead><tr><th>Cảnh</th><th>Thời gian</th><th>Lời</th><th>Lượt</th><th>Dịch</th><th>Tự động</th><th>Checklist</th><th></th></tr></thead>
        <tbody>
          {sung.map((s) => {
            const c = s.approved_clip
            const lip = !!(c?.params as any)?.lipsync
            const rv = (s.data.lipsync_review || {}) as Record<string, any>
            const a = s.data.lipsync_auto
            return (
              <tr key={s.id}>
                <td><b>{s.number}</b></td>
                <td>{fmt(s.start, false)}–{fmt(s.end, false)}</td>
                <td className="muted">{s.lyrics.map((l) => l.text).join(' / ').slice(0, 60)}</td>
                <td>{c ? (lip ? `#${(c.params as any).lipsync_take?.take ?? '?'}` : <span className="warn">chỉ chuyển động</span>) : <span className="muted">chưa có</span>}</td>
                <td>{s.data.lipsync_offset_frames ?? 0}</td>
                <td className={a?.verdict === 'ok' ? 'ok' : a ? 'warn' : 'muted'}>{a ? `${a.verdict}${a.lag_frames ? ` (${a.lag_frames} khung)` : ''}` : '—'}</td>
                <td>{rv.approved ? <span className="ok">✓ đã duyệt</span> : `${CHECKS.filter(([k]) => rv[k]).length}/4`}</td>
                <td>
                  <button className="small" onClick={() => { ctx.select(s.id, false); pb.setLoop({ a: s.start, b: s.end }); pb.seek(s.start); pb.play() }}>⟲ Lặp</button>
                  <button className="small ghost" onClick={() => { ctx.select(s.id); onClose() }}>Mở</button>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <h4>Lệch tích lũy (đầu / giữa / cuối bài)</h4>
      <div className="gen-row">
        <button disabled={running} onClick={() => ctx.run(api.lipsyncDrift(ctx.pid, newKey()), 'Đang kiểm tra lệch đầu / giữa / cuối…')}>
          {running ? 'Đang kiểm tra…' : 'Kiểm tra lệch đầu / giữa / cuối'}
        </button>
        <span className="muted small">Đo trên bản MV cuối nếu đã xuất (đúng thứ khán giả xem), nếu chưa thì trên clip từng cảnh.</span>
      </div>
      {drift && (
        <div className="small">
          <p className={drift.ok ? 'ok' : 'warn'}>
            {drift.drift_frames != null ? `Chênh lệch giữa các vị trí: ${drift.drift_frames} khung ${drift.ok ? '— không thấy lệch tích lũy' : '— cần xem lại'}` : 'Chưa đủ cảnh đo được'}
            {' '}({new Date(drift.checked_at).toLocaleString('vi-VN')}, {drift.export_id ? 'trên bản xuất' : 'trên clip'})
          </p>
          <ul>{drift.rows.map((r: any) => <li key={r.position}>{r.position === 'dau' ? 'Đầu' : r.position === 'giua' ? 'Giữa' : 'Cuối'} ({fmt(r.start)}): {r.verdict} · lệch {r.lag_frames ?? '—'} khung · tương quan {r.corr != null ? r.corr.toFixed(2) : '—'}</li>)}</ul>
        </div>
      )}
    </Modal>
  )
}

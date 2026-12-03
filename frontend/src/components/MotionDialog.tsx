import { useEffect, useMemo, useState } from 'react'
import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import type { MotionPlan } from '../types'
import { Modal, ProviderSelect, money } from '../util'
import FlowBoard from './FlowBoard'
import { PinnedModel } from '../editor/SceneImages'

/** Xác nhận trước khi gửi: số cảnh, số giây cần tạo, chi phí ước tính. Chỉ gửi khi bấm "Tạo". */
export default function MotionDialog({ sceneIds, onClose }: { sceneIds: string[]; onClose: () => void }) {
  const ctx = useProject()
  const providers = ctx.settings?.providers.video ?? []
  const [prov, setProv] = useState('')
  const [variants, setVariants] = useState(1)
  const [plan, setPlan] = useState<MotionPlan | null>(null)
  const [sent, setSent] = useState(false)
  // một khóa cho mỗi lần mở hộp thoại + cấu hình: bấm hai lần không tạo hai lượt
  const key = useMemo(() => newKey(), [prov, variants])
  useEffect(() => {
    if (!prov && providers.length) setProv((providers.find((p) => p.default && p.available) ?? providers.find((p) => p.available) ?? providers[0]).name)
  }, [providers.length])
  useEffect(() => {
    if (!prov) return
    api.motionEstimate(ctx.pid, sceneIds, prov, variants).then(setPlan).catch(() => setPlan(null))
  }, [prov, variants, sceneIds.join(',')])
  const scenes = ctx.state.scenes
  const manual = providers.find((p) => p.name === prov)?.manual
  const [board, setBoard] = useState(false)
  if (board) return <FlowBoard mode="video" sceneIds={sceneIds} onClose={onClose} />
  const go = async () => {
    setSent(true)
    const r = await ctx.run(api.motionGenerate(ctx.pid, sceneIds, prov, variants, key), 'Đã gửi yêu cầu tạo chuyển động')
    if (r) onClose()
    else setSent(false)
  }
  return (
    <Modal title="Tạo chuyển động" onClose={onClose} wide>
      <div className="gen-row">
        <ProviderSelect list={providers} value={prov} onChange={setProv} />
        {!manual && <label className="inline">Số phiên bản mỗi cảnh <select value={variants} onChange={(e) => setVariants(+e.target.value)}>{[1, 2, 3].map((x) => <option key={x}>{x}</option>)}</select></label>}
      </div>
      {manual && (
        <div className="notice">
          <span>Google Flow không có API: video được tạo <b>trong Flow</b> bằng credit gói Google AI. App đưa ảnh đã duyệt làm
            khung đầu + prompt cho {sceneIds.length} cảnh; tải clip về rồi kéo vào bảng là xong.</span>
          <button className="primary" onClick={() => setBoard(true)}>Mở Bảng Google Flow ({sceneIds.length} cảnh)</button>
        </div>
      )}
      {plan && !manual && (
        <>
          <div className="summary">
            <div><b>{plan.scenes}</b><span>cảnh</span></div>
            <div><b>{plan.clips}</b><span>clip sẽ tạo</span></div>
            <div><b>{plan.seconds_total.toFixed(1)}s</b><span>video cần tạo</span></div>
            <div><b>{plan.unit_price ? money(plan.cost_total, plan.currency) : plan.paid ? 'chưa cấu hình đơn giá' : 'miễn phí'}</b><span>chi phí ước tính</span></div>
          </div>
          {plan.budget?.budget != null && (
            <p className={`small ${plan.cost_total > (plan.budget.remaining ?? 0) ? 'error' : 'muted'}`}>
              Ngân sách dự án còn {money(plan.budget.remaining, plan.currency)} / {money(plan.budget.budget, plan.currency)}
              {plan.cost_total > (plan.budget.remaining ?? 0) ? ' — yêu cầu này VƯỢT ngân sách, máy chủ sẽ từ chối. Nhờ quản trị nâng ngân sách ở bước 7.' : ''}
            </p>
          )}
          {plan.paid && <p className="small">Số lượt: <b>{plan.clips}</b> · thời lượng yêu cầu <b>{plan.seconds_total.toFixed(1)}s</b> · chi phí dự kiến <b>{money(plan.cost_total, plan.currency)}</b> (ước tính theo đơn giá)<PinnedModel service="video" provider={plan.provider} /></p>}
          {!plan.is_ai && <p className="notice small">Dịch vụ này là chuyển động máy quay mô phỏng, KHÔNG phải AI: nhân vật không cử động.</p>}
          {!plan.available && <p className="error small">Dịch vụ chưa sẵn sàng: {plan.status}</p>}
          {plan.missing_image.length > 0 && <p className="warn small">{plan.missing_image.length} cảnh chưa duyệt ảnh sẽ không được gửi.</p>}
          <table className="table small">
            <thead><tr><th>Cảnh</th><th>Thời lượng cảnh</th><th>Clip tạo</th><th>Hướng chuyển động</th><th>Ghi chú</th></tr></thead>
            <tbody>
              {plan.rows.map((r) => {
                const s = scenes.find((x) => x.id === r.scene_id)
                return (
                  <tr key={r.scene_id}>
                    <td>{s?.number}</td>
                    <td>{r.scene_seconds.toFixed(2)}s</td>
                    <td>{r.generate_seconds.toFixed(2)}s × {r.variants}</td>
                    <td>{[s?.data.motion.subject, s?.data.motion.environment, s?.data.motion.camera].filter(Boolean).join(' · ') || <span className="muted">(theo mô tả cảnh)</span>}</td>
                    <td className="muted">
                      {r.note}
                      {ctx.jobsFor(r.scene_id, ['video']).some((j) => ACTIVE.includes(j.status) || j.status === 'unknown') && (
                        <div className="warn">Cảnh này đang có tác vụ tạo chuyển động chưa xong — gửi tiếp sẽ tạo thêm lượt mới.</div>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </>
      )}
      <div className="row-end">
        <button className="ghost" onClick={onClose}>Hủy</button>
        {!manual && <button className="primary big" disabled={!plan || !plan.rows.length || !plan.available || sent} onClick={go}>
          {sent ? 'Đang gửi…' : `Tạo ${plan?.clips ?? ''} clip`}
        </button>}
      </div>
    </Modal>
  )
}

import { useEffect, useRef, useState } from 'react'
import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import type { ImageVersion, Scene } from '../types'
import { AutoField, Modal, ProviderSelect, money, timeAgo } from '../util'
import CropEditor from '../components/CropEditor'
import FlowBoard from '../components/FlowBoard'

export default function SceneImages({ scene }: { scene: Scene }) {
  const ctx = useProject()
  const providers = ctx.settings?.providers.image ?? []
  const [prov, setProv] = useState('')
  const [count, setCount] = useState(1)
  const [seed, setSeed] = useState('')
  const [cmp, setCmp] = useState<string[]>([])
  const [showCmp, setShowCmp] = useState(false)
  const [showCrop, setShowCrop] = useState(false)
  const [busyClick, setBusyClick] = useState(false)
  const [board, setBoard] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (!prov && providers.length) setProv((providers.find((p) => p.default && p.available) ?? providers.find((p) => p.available) ?? providers[0]).name)
  }, [providers.length])
  const d = scene.data
  const pinfo = providers.find((p) => p.name === prov)
  const jobs = ctx.jobsFor(scene.id, ['image']).filter((j) => ACTIVE.includes(j.status))
  const approved = scene.images.find((i) => i.approved)
  const refs = ctx.state.refs
  const selRefs = d.ref_ids
  const cur = scene.current_image

  const generate = async () => {
    setBusyClick(true)
    await ctx.run(api.genImages(ctx.pid, scene.id, { provider: prov, count, idempotency_key: newKey(), seed: seed ? +seed : null, ref_ids: selRefs }))
    ctx.watchJobs()
    setBusyClick(false)
  }
  const toggleRef = (rid: string) => {
    const base = selRefs ?? []
    const next = base.includes(rid) ? base.filter((x) => x !== rid) : [...base, rid]
    ctx.run(api.patchScene(ctx.pid, scene.id, { data: { ref_ids: next } }))
  }
  const cmpImgs = scene.images.filter((i) => cmp.includes(i.id))

  return (
    <div className="images">
      <div className="approved-box">
        {cur ? (
          <img src={cur.url} alt="" onClick={() => window.open(cur.url, '_blank')} />
        ) : (
          <div className="placeholder">Chưa có ảnh</div>
        )}
        <div className="approved-meta">
          {approved ? (
            <>
              <b className="ok">✓ Đã duyệt ảnh v{approved.version}</b> {scene.image_locked ? <span className="tag">🔒 đã khóa</span> : <span className="tag">đang mở khóa</span>}
              <div className="small muted">{approved.provider} · {approved.model} · seed {approved.seed ?? '—'}</div>
              {scene.image_locked ? (
                <button className="ghost" onClick={() => ctx.run(api.unlock(ctx.pid, scene.id))}>Mở khóa để đổi ảnh</button>
              ) : null}
            </>
          ) : cur ? (
            <b className="warn">Ảnh v{cur.version} chưa duyệt</b>
          ) : null}
          <button className="ghost" onClick={() => setShowCrop(true)} disabled={!cur}>Vùng cắt (16:9 / dọc / vuông){d.crop || (d.crops && Object.keys(d.crops).length) ? ' (đã chỉnh)' : ''}</button>
        </div>
      </div>

      <h4>Prompt ảnh (mô tả một khung hình)</h4>
      {d.prompt_stale && (
        <div className="notice">
          Mô tả cảnh đã đổi sau khi tạo prompt.
          <button onClick={() => ctx.run(api.composePrompt(ctx.pid, scene.id))}>Ghép lại từ mô tả</button>
          <button onClick={() => ctx.run(api.script(ctx.pid, 'image_prompt', { scene_id: scene.id, idempotency_key: newKey() }), 'Đang viết lại prompt…')}>Viết lại bằng AI</button>
        </div>
      )}
      <AutoField value={d.image_prompt} multiline rows={5} onSave={(v) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { image_prompt: v } }))} />
      <details>
        <summary className="small">Prompt loại trừ</summary>
        <AutoField value={d.negative_prompt} multiline rows={2} onSave={(v) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { negative_prompt: v } }))} />
      </details>

      <h4>Ảnh tham chiếu gửi kèm</h4>
      {refs.length === 0 ? (
        <p className="muted small">Chưa có ảnh tham chiếu. Tải ở bước 2 (hồ sơ hình ảnh).</p>
      ) : (
        <div className="ref-chips">
          {refs.map((r) => (
            <label key={r.id} className={`ref-chip ${selRefs === null ? 'auto' : selRefs.includes(r.id) ? 'on' : ''}`}>
              <input type="checkbox" checked={selRefs === null ? false : selRefs.includes(r.id)} onChange={() => toggleRef(r.id)} />
              <img src={r.url} alt="" /> {r.entity_key}
            </label>
          ))}
          {selRefs !== null && <button className="ghost small" onClick={() => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { ref_ids: null } }))}>Tự chọn theo nhân vật/địa điểm</button>}
          {selRefs === null && <span className="muted small">Đang tự chọn theo nhân vật/địa điểm trong mô tả.</span>}
        </div>
      )}
      {pinfo && !pinfo.supports_refs && refs.length > 0 && <p className="warn small">Dịch vụ này không nhận ảnh tham chiếu.</p>}

      <div className="gen-row">
        <ProviderSelect list={providers} value={prov} onChange={setProv} />
        {!pinfo?.manual && <label className="inline small">Số ảnh <select value={count} onChange={(e) => setCount(+e.target.value)}>{[1, 2, 3, 4].map((x) => <option key={x}>{x}</option>)}</select></label>}
        {!pinfo?.manual && <input className="seed" placeholder="seed (tùy chọn)" value={seed} onChange={(e) => setSeed(e.target.value.replace(/\D/g, ''))} />}
        {pinfo?.manual ? (
          <button className="primary" onClick={() => setBoard(true)}>Làm ảnh này trong Google Flow…</button>
        ) : (
          <button className="primary" onClick={generate} disabled={busyClick || !pinfo?.available}>
            {scene.images.length ? 'Tạo thêm phương án ảnh' : 'Tạo ảnh'}
          </button>
        )}
        <button onClick={() => fileRef.current?.click()}>Tải ảnh có sẵn…</button>
        <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && ctx.run(api.uploadImage(ctx.pid, scene.id, e.target.files[0]), 'Đã tải ảnh lên')} />
      </div>
      {board && <FlowBoard mode="image" sceneIds={[scene.id]} onClose={() => setBoard(false)} />}
      {pinfo && <div className="small muted">{pinfo.description} {pinfo.price ? `Đơn giá ước tính ${money(pinfo.price)}/ảnh.` : ''}</div>}
      {jobs.map((j) => (
        <div key={j.id} className="job-inline">
          <span className="spinner" /> {j.message} <progress value={j.progress} max={1} />
        </div>
      ))}

      <h4>
        Các phiên bản ({scene.images.length})
        {cmp.length >= 2 && <button className="small" onClick={() => setShowCmp(true)}>So sánh {cmp.length} ảnh</button>}
      </h4>
      <div className="versions">
        {scene.images.map((im) => (
          <Version key={im.id} im={im} locked={scene.image_locked} checked={cmp.includes(im.id)}
            onCheck={(v) => setCmp(v ? [...cmp, im.id] : cmp.filter((x) => x !== im.id))}
            onApprove={() => ctx.run(api.approveImage(ctx.pid, scene.id, im.id), `Đã duyệt và khóa ảnh v${im.version}`)} />
        ))}
      </div>
      {showCmp && (
        <Modal title="So sánh ảnh" wide onClose={() => setShowCmp(false)}>
          <div className="compare" style={{ gridTemplateColumns: `repeat(${Math.min(cmpImgs.length, 3)}, 1fr)` }}>
            {cmpImgs.map((im) => (
              <div key={im.id}>
                <img src={im.url} alt="" />
                <div className="small"><b>v{im.version}</b> · {im.provider} · seed {im.seed ?? '—'} {im.approved && <span className="ok">✓ đang duyệt</span>}</div>
                {!im.approved && <button disabled={scene.image_locked} title={scene.image_locked ? 'Mở khóa trước khi đổi ảnh' : ''} onClick={() => { ctx.run(api.approveImage(ctx.pid, scene.id, im.id)); setShowCmp(false) }}>Duyệt ảnh này</button>}
              </div>
            ))}
          </div>
        </Modal>
      )}
      {showCrop && cur && <CropEditor scene={scene} image={cur} onClose={() => setShowCrop(false)} />}
    </div>
  )
}

function Version({ im, locked, checked, onCheck, onApprove }: { im: ImageVersion; locked: boolean; checked: boolean; onCheck: (v: boolean) => void; onApprove: () => void }) {
  return (
    <div className={`version ${im.approved ? 'approved' : ''}`}>
      <img src={im.thumb} alt="" onClick={() => window.open(im.url, '_blank')} />
      <div className="v-meta">
        <label className="small inline"><input type="checkbox" checked={checked} onChange={(e) => onCheck(e.target.checked)} /> <b>v{im.version}</b></label>
        <span className="small muted" title={im.prompt ?? ''}>{im.source === 'upload' ? 'tải lên' : im.source === 'copy' ? 'sao chép' : im.provider} · {timeAgo(im.created_at)}</span>
        {im.approved ? <span className="ok small">✓ Đã duyệt</span> : <button className="small" onClick={onApprove} disabled={locked} title={locked ? 'Ảnh duyệt đang khóa — bấm Mở khóa trước' : ''}>Duyệt ảnh</button>}
      </div>
    </div>
  )
}

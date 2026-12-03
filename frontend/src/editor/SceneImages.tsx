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

      <Neighbors scene={scene} />
      <CastPicker scene={scene} />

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
      {pinfo && <div className="small muted">{pinfo.description} {pinfo.price ? `Đơn giá ước tính ${money(pinfo.price)}/ảnh.` : ''}
        {pinfo.paid && <PinnedModel service="image" provider={pinfo.name} />}</div>}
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
            onApprove={() => ctx.run(api.approveImage(ctx.pid, scene.id, im.id, scene.approved_image_id), `Đã duyệt và khóa ảnh v${im.version}`)} />
        ))}
      </div>
      {showCmp && (
        <Modal title="So sánh ảnh" wide onClose={() => setShowCmp(false)}>
          <div className="compare" style={{ gridTemplateColumns: `repeat(${Math.min(cmpImgs.length, 3)}, 1fr)` }}>
            {cmpImgs.map((im) => (
              <div key={im.id}>
                <img src={im.url} alt="" />
                <div className="small"><b>v{im.version}</b> · {im.provider} · seed {im.seed ?? '—'} {im.approved && <span className="ok">✓ đang duyệt</span>}</div>
                {!im.approved && <button disabled={scene.image_locked} title={scene.image_locked ? 'Mở khóa trước khi đổi ảnh' : ''} onClick={() => { ctx.run(api.approveImage(ctx.pid, scene.id, im.id, scene.approved_image_id)); setShowCmp(false) }}>Duyệt ảnh này</button>}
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

/** Cảnh trước / hiện tại / sau cạnh nhau: phát hiện đổi mặt, đổi áo, sai hướng nhìn. Điểm giống chỉ là gợi ý. */
function Neighbors({ scene }: { scene: Scene }) {
  const ctx = useProject()
  const sc = ctx.state.scenes
  const i = sc.findIndex((x) => x.id === scene.id)
  const trio = [sc[i - 1], sc[i], sc[i + 1]]
  return (
    <div className="neighbors">
      {trio.map((x, k) => (
        <div key={k} className={`nb ${k === 1 ? 'cur' : ''}`} onClick={() => x && k !== 1 && ctx.select(x.id, false)}>
          {x?.current_image ? <img src={x.current_image.thumb} alt="" /> : <div className="placeholder small">{x ? 'chưa có ảnh' : '—'}</div>}
          <div className="small">{x ? `${k === 0 ? 'Trước' : k === 1 ? 'Cảnh này' : 'Sau'} · ${x.number}${x.data.section === 'hat' ? ' ♪' : ''}` : ''}</div>
          {x?.data.qa?.similarity?.some((v) => v != null) && (
            <div className="small muted">giống tham chiếu: {x.data.qa.similarity.filter((v) => v != null).map((v) => (v as number).toFixed(2)).join(', ')} (gợi ý)</div>
          )}
        </div>
      ))}
    </div>
  )
}

/** Mỗi cảnh: nhân vật, bộ trang phục theo phân đoạn, ảnh chủ bối cảnh -> tự gửi kèm khi tạo ảnh mới. */
function CastPicker({ scene }: { scene: Scene }) {
  const ctx = useProject()
  const cast = scene.data.cast || {}
  const chars = (ctx.state.project.bible?.characters ?? []) as { key: string; name: string }[]
  const costumes = ctx.state.refs.filter((r) => r.entity_type === 'costume')
  const locs = ctx.state.refs.filter((r) => r.entity_type === 'location')
  const set = (patch: object) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { cast: patch } }))
  const sameSection = ctx.state.scenes.filter((x) => x.label === scene.label && x.id !== scene.id)
  const upRef = useRef<HTMLInputElement>(null)
  const kind = useRef<'costume' | 'location'>('costume')
  const addRef = (k: 'costume' | 'location') => { kind.current = k; upRef.current?.click() }
  return (
    <div className="cast-picker small">
      <b>Phân vai cảnh:</b>
      <input ref={upRef} type="file" accept="image/*" hidden onChange={async (e) => {
        const f = e.target.files?.[0]
        e.target.value = ''
        if (!f) return
        const name = prompt(kind.current === 'costume' ? 'Tên bộ trang phục (vd: Áo dài trắng — điệp khúc)' : 'Tên bối cảnh (vd: Hiên nhà gỗ)')
        if (!name) return
        const key = name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/gi, 'd').toLowerCase().replace(/[^a-z0-9]+/g, '_').slice(0, 30)
        const st = await ctx.run(api.addRef(ctx.pid, f, kind.current, key, name))
        const ref = st?.refs?.find((r: any) => r.entity_key === key && r.entity_type === kind.current)
        if (ref) set(kind.current === 'costume' ? { costume_ref_id: ref.id } : { location_ref_id: ref.id })
      }} />
      {chars.map((c) => (
        <label key={c.key} className="inline">
          <input type="checkbox" checked={(cast.characters ?? []).includes(c.key)}
            onChange={(e) => set({ characters: e.target.checked ? [...(cast.characters ?? []), c.key] : (cast.characters ?? []).filter((k) => k !== c.key) })} />
          {c.name || c.key}
        </label>
      ))}
      {costumes.length > 0 && (
        <label className="inline">Trang phục
          <select value={cast.costume_ref_id ?? ''} onChange={(e) => set({ costume_ref_id: e.target.value || null })}>
            <option value="">—</option>{costumes.map((r) => <option key={r.id} value={r.id}>{r.label || r.entity_key}</option>)}
          </select>
        </label>
      )}
      {locs.length > 0 && (
        <label className="inline">Ảnh chủ bối cảnh
          <select value={cast.location_ref_id ?? ''} onChange={(e) => set({ location_ref_id: e.target.value || null })}>
            <option value="">—</option>{locs.map((r) => <option key={r.id} value={r.id}>{r.label || r.entity_key}</option>)}
          </select>
        </label>
      )}
      <button className="ghost small" onClick={() => addRef('costume')}>+ Ảnh trang phục</button>
      <button className="ghost small" onClick={() => addRef('location')}>+ Ảnh chủ bối cảnh</button>
      {cast.costume_ref_id && sameSection.length > 0 && (
        <button className="ghost small" onClick={async () => {
          for (const x of sameSection) await ctx.run(api.patchScene(ctx.pid, x.id, { data: { cast: { costume_ref_id: cast.costume_ref_id } } }))
        }}>Áp trang phục cho mọi cảnh "{scene.label}" ({sameSection.length})</button>
      )}
    </div>
  )
}

/** Model đã ghim cho dự án (ghim trước lần tạo có phí đầu tiên); đổi khi model ngừng hoặc muốn thử model khác. */
export function PinnedModel({ service, provider }: { service: string; provider: string }) {
  const ctx = useProject()
  const pins = ((ctx.state.project.settings as any)?.pinned_models ?? {}) as Record<string, string>
  const key = `${service}:${provider}`
  const [list, setList] = useState<string[] | null>(null)
  return (
    <span className="pinned">
      {' '}Model: {pins[key] ? <b>{pins[key]} (đã ghim)</b> : <i>sẽ ghim ở lần tạo đầu</i>}
      {list === null
        ? <button className="ghost small" onClick={() => api.providerModels(service, provider).then((r) => setList(r.models)).catch(() => setList([]))}>Đổi model…</button>
        : <select value={pins[key] ?? ''} onChange={(e) => e.target.value && confirm(`Ghim ${e.target.value} cho dự án? Các lượt tạo sau sẽ dùng model này.`) &&
            ctx.run(api.patchProject(ctx.pid, { settings: { pinned_models: { ...pins, [key]: e.target.value } } }), 'Đã đổi model ghim')}>
            <option value="">— chọn —</option>{list.map((m) => <option key={m}>{m}</option>)}
          </select>}
    </span>
  )
}

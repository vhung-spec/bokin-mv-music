import { useEffect, useState } from 'react'
import { api, newKey } from '../api'
import { useProject } from '../project'
import type { ArcItem, Scene, SceneDesc } from '../types'
import { AutoField, ProviderSelect, SHOT_SIZES } from '../util'

const FIELDS: [keyof SceneDesc, string, boolean][] = [
  ['title', 'Tên cảnh', false],
  ['purpose', 'Mục đích (trong mạch cảm xúc)', false],
  ['characters', 'Nhân vật', false],
  ['location', 'Địa điểm', false],
  ['action', 'Hành động nhìn thấy được', true],
  ['link_prev', 'Nối với cảnh trước', false],
  ['lyric_link', 'Quan hệ với lời', false],
  ['link_next', 'Gợi mở cho cảnh sau', false],
  ['mood', 'Cảm xúc', false],
]

export default function SceneIdea({ scene }: { scene: Scene }) {
  const ctx = useProject()
  const providers = ctx.settings?.providers.script ?? []
  const [prov, setProv] = useState('')
  const [feedback, setFeedback] = useState('')
  const [custom, setCustom] = useState(false)
  useEffect(() => {
    if (!prov && providers.length) setProv((providers.find((p) => p.default && p.available) ?? providers.find((p) => p.available) ?? providers[0]).name)
  }, [providers.length])
  const d = scene.data
  const desc = d.desc || {}
  const arcItems = ((ctx.state.project.story as any).arc?.items ?? []) as ArcItem[]
  const arc = arcItems.find((a) => scene.start >= a.start - 0.05 && scene.start < a.end + 0.05) ?? null
  const busy = ctx.jobsFor(scene.id, ['script_scenes']).some((j) => ['queued', 'running'].includes(j.status)) ||
    ctx.jobsFor(null, ['script_scenes']).some((j) => ['queued', 'running'].includes(j.status) && (!j.request?.params?.scene_ids || j.request.params.scene_ids.includes(scene.id)))
  const saveDesc = (k: string) => (v: string) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { desc: { [k]: v } } }))

  return (
    <div className="idea">
      <div className="regen">
        <ProviderSelect list={providers} value={prov} onChange={setProv} />
        <input placeholder="Yêu cầu thêm (vd: buồn hơn, có mưa, dùng cận cảnh)" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
        <button
          className="primary"
          disabled={busy}
          onClick={() => ctx.run(api.script(ctx.pid, 'scenes', { provider: prov, idempotency_key: newKey(), n: 3, feedback, scene_ids: [scene.id] }), 'Đang gợi ý phương án mới…')}
        >
          {busy ? 'Đang gợi ý…' : 'Gợi ý cảnh'}
        </button>
      </div>
      {arc && <div className="arc-hint small">Diễn biến đoạn <b>{arc.section}</b>: {arc.cam_xuc} · cường độ {'●'.repeat(arc.cuong_do)}{'○'.repeat(5 - arc.cuong_do)}{arc.hinh_anh ? ` · ${arc.hinh_anh}` : ''}</div>}
      <div className="options">
        {d.options.length === 0 && <p className="muted small">Chưa có phương án. Bấm "Gợi ý cảnh" hoặc tự viết cảnh.</p>}
        {d.options.map((o, i) => (
          <div key={o.id} className={`option ${d.chosen_option_id === o.id ? 'chosen' : ''}`}>
            <div className="opt-head">
              <b>Phương án {i + 1}: {o.title}</b>
              <span className="tag">{o.shot_size}</span>
              {o.source === 'user' && <span className="tag">tự viết</span>}
            </div>
            <div className="small"><span className="muted">Nhân vật:</span> {o.characters || '—'} · <span className="muted">Địa điểm:</span> {o.location}</div>
            {o.purpose && <div className="small"><span className="muted">Mục đích:</span> {o.purpose}</div>}
            <div className="opt-action"><span className="muted small">Thấy gì: </span>{o.action}</div>
            {o.link_prev && <div className="small"><span className="muted">Nối cảnh trước:</span> {o.link_prev}</div>}
            {o.lyric_link && <div className="small"><span className="muted">Với lời:</span> {o.lyric_link}</div>}
            {!!o.warnings?.length && <div className="small warn">⚠ {o.warnings.join(' · ')}</div>}
            {d.chosen_option_id === o.id ? (
              <span className="chosen-mark">✓ Đang dùng</span>
            ) : (
              <button onClick={() => ctx.run(api.chooseOption(ctx.pid, scene.id, o.id))}>Chọn phương án này</button>
            )}
          </div>
        ))}
        <button className="ghost" onClick={() => setCustom(!custom)}>{custom ? 'Đóng' : '+ Tự viết cảnh'}</button>
        {custom && <CustomOption onSave={(o) => { ctx.run(api.chooseOption(ctx.pid, scene.id, null, o)); setCustom(false) }} />}
      </div>
      <h4>Cảnh đã chọn (sửa trực tiếp bằng tiếng Việt)</h4>
      <div className="desc-form">
        {FIELDS.map(([k, label, multi]) => (
          <label key={k}>
            {label}
            <AutoField value={(desc as any)[k] ?? ''} onSave={saveDesc(k)} multiline={multi} rows={3} />
          </label>
        ))}
        <label>
          Cỡ cảnh
          <select value={desc.shot_size ?? ''} onChange={(e) => saveDesc('shot_size')(e.target.value)}>
            <option value="">—</option>
            {SHOT_SIZES.map((x) => <option key={x}>{x}</option>)}
          </select>
        </label>
        {scene.has_singer !== undefined && (ctx.state.project.settings as any)?.mode !== 'story' && (
          <label className="inline small" title="Cảnh có ca sĩ: gửi kèm bộ ảnh chuẩn + trang phục đoạn khi tạo ảnh. Cảnh minh họa không người: không gắn mặt ca sĩ.">
            <input type="checkbox" checked={!!scene.has_singer} onChange={(e) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { no_singer: !e.target.checked } }))} />
            Cảnh có ca sĩ {d.no_singer === undefined || d.no_singer === null ? <span className="muted">(tự nhận theo mô tả)</span> : null}
          </label>
        )}
        <label>
          Ghi chú
          <AutoField value={d.notes ?? ''} multiline rows={2} onSave={(v) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { notes: v } }))} />
        </label>
      </div>
    </div>
  )
}

function CustomOption({ onSave }: { onSave: (o: object) => void }) {
  const [o, setO] = useState({ title: '', characters: '', location: '', action: '', shot_size: 'trung cảnh', link_prev: '', link_next: '', mood: '' })
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setO({ ...o, [k]: e.target.value })
  return (
    <div className="option custom">
      <input placeholder="Tên cảnh" value={o.title} onChange={set('title')} />
      <input placeholder="Nhân vật" value={o.characters} onChange={set('characters')} />
      <input placeholder="Địa điểm" value={o.location} onChange={set('location')} />
      <textarea rows={3} placeholder="Hành động nhìn thấy được trong khung hình" value={o.action} onChange={set('action')} />
      <select value={o.shot_size} onChange={set('shot_size')}>{SHOT_SIZES.map((x) => <option key={x}>{x}</option>)}</select>
      <button className="primary" disabled={!o.action.trim()} onClick={() => onSave(o)}>Dùng cảnh này</button>
    </div>
  )
}

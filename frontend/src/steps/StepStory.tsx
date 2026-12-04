import { useEffect, useRef, useState } from 'react'
import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import type { Bible, StoryOption } from '../types'
import { AutoField, Modal, ProviderSelect } from '../util'

const STORY_FIELDS: [keyof StoryOption, string][] = [
  ['title', 'Tên cách kể'], ['angle', 'Kiểu kể'], ['protagonist', 'Nhân vật chính'], ['point_of_view', 'Điểm nhìn'],
  ['opening', 'Mở đầu'], ['development', 'Diễn biến'], ['ending', 'Kết thúc'], ['motif', 'Hình ảnh chủ đạo / motif'],
]

export default function StepStory() {
  const ctx = useProject()
  const p = ctx.state.project
  const providers = ctx.settings?.providers.script ?? []
  const [prov, setProv] = useState('')
  const [feedback, setFeedback] = useState('')
  useEffect(() => {
    if (!prov && providers.length) setProv((providers.find((x) => x.default && x.available) ?? providers.find((x) => x.available) ?? providers[0]).name)
  }, [providers.length])
  const storyBusy = ctx.jobsFor(null, ['script_story']).some((j) => ACTIVE.includes(j.status))
  const bibleBusy = ctx.jobsFor(null, ['script_bible']).some((j) => ACTIVE.includes(j.status))
  const chosen = p.story.chosen
  const saveChosen = (k: string) => (v: string) =>
    ctx.run(api.patchProject(ctx.pid, { story: { chosen: { ...chosen, [k]: k === 'key_images' ? v.split('\n').filter(Boolean) : v } } }))

  return (
    <div className="step-story">
      <section className="card">
        <h3>Gợi ý cách kể cho toàn MV</h3>
        <div className="gen-row">
          <ProviderSelect list={providers} value={prov} onChange={setProv} />
          <input className="grow" placeholder="Yêu cầu thêm (không bắt buộc)" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
          <button className="primary" disabled={storyBusy} onClick={() => ctx.run(api.script(ctx.pid, 'story', { provider: prov, idempotency_key: newKey(), n: 3, feedback }), 'Đang gợi ý cách kể…')}>
            {storyBusy ? 'Đang gợi ý…' : p.story.options.length ? 'Gợi ý 3 cách kể khác' : 'Gợi ý 3 cách kể'}
          </button>
          <button onClick={() => ctx.run(api.chooseStory(ctx.pid, null, { title: 'Cách kể tự viết', angle: '', protagonist: '', point_of_view: '', opening: '', development: '', ending: '', key_images: [], motif: '' }))}>
            Tự viết cách kể
          </button>
        </div>
        <div className="story-options">
          {p.story.options.map((o) => (
            <div key={o.id} className={`story-card ${p.story.chosen_id === o.id ? 'chosen' : ''}`}>
              <h4>{o.title}</h4>
              <div className="tag">{o.angle}</div>
              <dl>
                <dt>Nhân vật chính</dt><dd>{o.protagonist}</dd>
                <dt>Điểm nhìn</dt><dd>{o.point_of_view}</dd>
                <dt>Mở đầu</dt><dd>{o.opening}</dd>
                <dt>Diễn biến</dt><dd>{o.development}</dd>
                <dt>Kết thúc</dt><dd>{o.ending}</dd>
                <dt>Hình ảnh chủ đạo</dt><dd>{o.motif}</dd>
                {o.key_images?.length > 0 && (<><dt>Hình ảnh then chốt</dt><dd>{o.key_images.join(' · ')}</dd></>)}
              </dl>
              {p.story.chosen_id === o.id ? <span className="chosen-mark">✓ Đã chọn</span> : <button onClick={() => ctx.run(api.chooseStory(ctx.pid, o.id), 'Đã chọn cách kể')}>Chọn cách kể này</button>}
            </div>
          ))}
        </div>
      </section>

      {chosen && (
        <section className="card">
          <h3>Cách kể đã chốt (sửa trực tiếp)</h3>
          <div className="grid2">
            {STORY_FIELDS.map(([k, label]) => (
              <label key={k}>{label}<AutoField value={(chosen as any)[k] ?? ''} onSave={saveChosen(k)} multiline={['opening', 'development', 'ending'].includes(k)} rows={2} /></label>
            ))}
            <label>Hình ảnh then chốt (mỗi dòng một ý)<AutoField value={(chosen.key_images || []).join('\n')} onSave={saveChosen('key_images')} multiline rows={3} /></label>
          </div>
        </section>
      )}

      <section className="card">
        <h3>Hồ sơ hình ảnh chung</h3>
        <p className="muted small">Nhân vật, trang phục, địa điểm, đạo cụ, thời kỳ, bảng màu dùng chung cho mọi cảnh để AI không tự đổi kiến trúc, trang phục, đạo cụ giữa các cảnh.</p>
        <div className="gen-row">
          <button className="primary" disabled={!chosen || bibleBusy} onClick={() => ctx.run(api.script(ctx.pid, 'bible', { provider: prov, idempotency_key: newKey() }), 'Đang lập hồ sơ…')}>
            {bibleBusy ? 'Đang lập…' : p.bible.characters?.length ? 'Lập lại hồ sơ từ cách kể' : 'Lập hồ sơ từ cách kể'}
          </button>
          {!chosen && <span className="muted small">Chọn cách kể trước.</span>}
        </div>
        <BibleEditor />
      </section>
      <div className="row-end">
        <a className="btn primary big" href={`#/p/${ctx.pid}/kich-ban/canh`}>Tiếp: Chia cảnh →</a>
      </div>
    </div>
  )
}

function LibraryBar() {
  const ctx = useProject()
  const [lib, setLib] = useState<{ items: any[]; styles: any[] } | null>(null)
  const [open, setOpen] = useState(false)
  const load = () => api.library().then(setLib)
  useEffect(() => {
    load()
  }, [])
  const kindName: Record<string, string> = { character: 'Nhân vật', location: 'Địa điểm', prop: 'Đạo cụ' }
  return (
    <div className="gen-row">
      <label className="inline small">Phong cách mẫu
        <select value="" onChange={(e) => e.target.value && ctx.run(api.applyStyle(ctx.pid, e.target.value), 'Đã áp dụng phong cách mẫu')}>
          <option value="">— chọn —</option>
          {lib?.styles.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      </label>
      <button onClick={() => { load(); setOpen(true) }}>Thêm từ thư viện… ({lib?.items.length ?? 0})</button>
      {open && (
        <Modal title="Thư viện nhân vật / bối cảnh / đạo cụ" wide onClose={() => setOpen(false)}>
          {!lib?.items.length && <p className="muted">Thư viện trống. Bấm "Lưu vào thư viện" ở một nhân vật/địa điểm để dùng lại cho dự án sau.</p>}
          <div className="entities">
            {lib?.items.map((it) => (
              <div key={it.id} className="entity compact">
                <b>{kindName[it.kind] ?? it.kind}: {it.name}</b>
                <div className="small muted">{[it.data.age, it.data.face, it.data.costume, it.data.description].filter(Boolean).join(' · ')}</div>
                <div className="refs">{it.ref_urls.map((u: string) => <div key={u} className="ref"><img src={u} alt="" /></div>)}</div>
                <div className="gen-row">
                  <button className="primary small" onClick={() => { ctx.run(api.libraryUse(ctx.pid, it.id), `Đã thêm ${it.name} vào hồ sơ`); setOpen(false) }}>Dùng trong dự án này</button>
                  <button className="ghost small danger" onClick={() => confirm(`Xóa "${it.name}" khỏi thư viện?`) && api.libraryDelete(it.id).then(load)}>Xóa khỏi thư viện</button>
                </div>
              </div>
            ))}
          </div>
        </Modal>
      )}
    </div>
  )
}

function BibleEditor() {
  const ctx = useProject()
  const bible: Bible = ctx.state.project.bible || {}
  const saveLib = (kind: string, key: string) => ctx.run(api.librarySave(ctx.pid, kind, key), 'Đã lưu vào thư viện')
  const save = (b: Bible) => ctx.run(api.patchProject(ctx.pid, { bible: b }))
  const setList = <K extends 'characters' | 'locations' | 'props'>(k: K, i: number, field: string, v: string) => {
    const list = [...((bible[k] as any[]) || [])]
    list[i] = { ...list[i], [field]: v }
    save({ ...bible, [k]: list })
  }
  const add = (k: 'characters' | 'locations' | 'props') => {
    const n = ((bible[k] as any[]) || []).length + 1
    const base = k === 'characters' ? { key: `nv${n}`, name: '', role: '', age: '', face: '', hair: '', costume: '', notes: '' }
      : k === 'locations' ? { key: `dd${n}`, name: '', description: '', details: '' } : { key: `dc${n}`, name: '', description: '' }
    save({ ...bible, [k]: [...((bible[k] as any[]) || []), base] })
  }
  const remove = (k: 'characters' | 'locations' | 'props', i: number) => save({ ...bible, [k]: ((bible[k] as any[]) || []).filter((_, j) => j !== i) })

  return (
    <div className="bible">
      <LibraryBar />
      <div className="grid3">
        {(['era', 'region', 'palette', 'lighting', 'camera_style'] as const).map((k) => (
          <label key={k}>{({ era: 'Thời kỳ', region: 'Vùng miền', palette: 'Bảng màu', lighting: 'Ánh sáng', camera_style: 'Lối quay' } as any)[k]}
            <AutoField value={(bible as any)[k] ?? ''} onSave={(v) => save({ ...bible, [k]: v })} />
          </label>
        ))}
        <label>Quy tắc nhất quán (mỗi dòng một quy tắc)
          <AutoField value={(bible.consistency_rules || []).join('\n')} multiline rows={3} onSave={(v) => save({ ...bible, consistency_rules: v.split('\n').filter(Boolean) })} />
        </label>
      </div>
      <h4>Nhân vật <button className="small" onClick={() => add('characters')}>+ Thêm</button></h4>
      <div className="entities">
        {(bible.characters || []).map((c, i) => (
          <div key={i} className="entity">
            <div className="grid2">
              {(['name', 'role', 'age', 'face', 'hair', 'costume', 'notes'] as const).map((f) => (
                <label key={f} className="small">{({ name: 'Tên', role: 'Vai trò', age: 'Độ tuổi', face: 'Gương mặt', hair: 'Tóc', costume: 'Trang phục', notes: 'Ghi chú' } as any)[f]}
                  <AutoField value={(c as any)[f] ?? ''} onSave={(v) => setList('characters', i, f, v)} />
                </label>
              ))}
            </div>
            <Refs entityType="character" entityKey={c.key} />
            <div className="gen-row">
              <button className="ghost small" onClick={() => saveLib('character', c.key)}>Lưu vào thư viện</button>
              <button className="ghost small danger" onClick={() => remove('characters', i)}>Xóa nhân vật</button>
            </div>
          </div>
        ))}
      </div>
      <h4>Địa điểm <button className="small" onClick={() => add('locations')}>+ Thêm</button></h4>
      <div className="entities">
        {(bible.locations || []).map((l, i) => (
          <div key={i} className="entity">
            <div className="grid2">
              {(['name', 'description', 'details'] as const).map((f) => (
                <label key={f} className="small">{({ name: 'Tên', description: 'Mô tả', details: 'Chi tiết' } as any)[f]}
                  <AutoField value={(l as any)[f] ?? ''} onSave={(v) => setList('locations', i, f, v)} />
                </label>
              ))}
            </div>
            <Refs entityType="location" entityKey={l.key} />
            <div className="gen-row">
              <button className="ghost small" onClick={() => saveLib('location', l.key)}>Lưu vào thư viện</button>
              <button className="ghost small danger" onClick={() => remove('locations', i)}>Xóa địa điểm</button>
            </div>
          </div>
        ))}
      </div>
      <h4>Đạo cụ <button className="small" onClick={() => add('props')}>+ Thêm</button></h4>
      <div className="entities">
        {(bible.props || []).map((x, i) => (
          <div key={i} className="entity compact">
            <label className="small">Tên<AutoField value={x.name} onSave={(v) => setList('props', i, 'name', v)} /></label>
            <label className="small">Mô tả<AutoField value={x.description} onSave={(v) => setList('props', i, 'description', v)} /></label>
            <Refs entityType="prop" entityKey={x.key} />
            <button className="ghost small" onClick={() => saveLib('prop', x.key)}>Lưu vào thư viện</button>
            <button className="ghost small danger" onClick={() => remove('props', i)}>Xóa</button>
          </div>
        ))}
      </div>
      <h4>Ảnh tham chiếu phong cách</h4>
      <Refs entityType="style" entityKey="phong_cach" />
    </div>
  )
}

function Refs({ entityType, entityKey }: { entityType: string; entityKey: string }) {
  const ctx = useProject()
  const ref = useRef<HTMLInputElement>(null)
  const refs = ctx.state.refs.filter((r) => r.entity_key === entityKey)
  return (
    <div className="refs">
      {refs.map((r) => (
        <div key={r.id} className="ref">
          <img src={r.url} alt="" />
          <button className="ghost small" onClick={() => ctx.run(api.delRef(ctx.pid, r.id))}>✕</button>
        </div>
      ))}
      <button className="small" onClick={() => ref.current?.click()}>+ Ảnh tham chiếu</button>
      <input ref={ref} type="file" accept="image/*" hidden multiple onChange={async (e) => {
        for (const f of Array.from(e.target.files || [])) await ctx.run(api.addRef(ctx.pid, f, entityType, entityKey, f.name))
      }} />
    </div>
  )
}

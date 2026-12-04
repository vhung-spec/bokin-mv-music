import { useRef, useState } from 'react'
import { api } from '../api'
import { useProject } from '../project'
import type { LookPart, SingerInfo } from '../types'

/** Bộ ảnh chuẩn ca sĩ (chính diện + góc 3/4), trang phục theo đoạn, bối cảnh nền — dùng cho mọi ảnh cảnh có ca sĩ. */
export default function LookPanel({ singer }: { singer: SingerInfo }) {
  const ctx = useProject()
  const refs = ctx.state.refs
  const singerRefs = refs.filter((r) => r.entity_key === 'ca_si')
  const sections = [...new Set(ctx.state.scenes.map((s) => s.label || 'Đoạn'))]
  const costumes = singer.costumes ?? {}
  const base: LookPart = singer.base_location ?? { text: '' }
  const set = (body: object, ok?: string) => ctx.run(api.setLook(ctx.pid, body), ok)
  const saveCostume = (label: string, part: Partial<LookPart>) =>
    set({ costumes: { ...costumes, [label]: { ...(costumes[label] ?? { text: '' }), ...part } } })
  const missing = sections.filter((l) => !costumes[l]?.text && !costumes[l]?.ref_id)

  return (
    <div className="look-panel">
      <h4>Bộ ảnh chuẩn {singer.front_ref_id && singer.side_ref_id ? <span className="tag ok">đủ 2 góc</span> : <span className="tag amber">chọn ảnh chính diện + góc 3/4</span>}</h4>
      <p className="muted small">Hai ảnh này luôn gửi đầu tiên khi tạo ảnh cảnh có ca sĩ (giữ đúng mặt). Cảnh minh họa không người không bị gắn mặt ca sĩ.</p>
      <div className="look-std">
        {(['front_ref_id', 'side_ref_id'] as const).map((k) => {
          const r = singerRefs.find((x) => x.id === singer[k])
          return (
            <label key={k} className="look-slot">
              <span className="small">{k === 'front_ref_id' ? 'Chính diện' : 'Góc 3/4'}</span>
              {r ? <img src={(r as any).url} alt="" /> : <div className="look-empty muted small">chưa chọn</div>}
              <select value={singer[k] ?? ''} disabled={singer.locked} onChange={(e) => set({ [k]: e.target.value || null })}>
                <option value="">—</option>
                {singerRefs.map((x, i) => <option key={x.id} value={x.id}>Ảnh {i + 1}{x.id === singer.master_ref_id ? ' (ảnh chủ)' : ''}</option>)}
              </select>
            </label>
          )
        })}
      </div>
      <h4>Trang phục theo đoạn {missing.length ? <span className="muted small">— {missing.length} đoạn chưa ghi</span> : null}</h4>
      <table className="look-table">
        <tbody>
          {sections.map((label) => (
            <tr key={label}>
              <td className="small"><b>{label}</b></td>
              <td><PartInput part={costumes[label] ?? { text: '' }} placeholder="vd. áo dài lụa trắng, tóc búi thấp" onSave={(p) => saveCostume(label, p)} kind="costume" keyName={`trang_phuc_${label}`} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <h4>Bối cảnh nền</h4>
      <PartInput part={base} placeholder="vd. hiên nhà gỗ miền Tây, nắng chiều" onSave={(p) => set({ base_location: { ...base, ...p } })} kind="location" keyName="boi_canh_nen" />
      <p className="muted small">Dùng cho cảnh có ca sĩ mà phương án không ghi địa điểm riêng. Tiếng Anh (tùy chọn) đưa thẳng vào prompt ảnh; để trống thì dùng câu tiếng Việt.</p>
    </div>
  )
}

function PartInput({ part, placeholder, onSave, kind, keyName }: {
  part: LookPart; placeholder: string; onSave: (p: Partial<LookPart>) => void; kind: string; keyName: string
}) {
  const ctx = useProject()
  const file = useRef<HTMLInputElement>(null)
  const [text, setText] = useState(part.text ?? '')
  const [en, setEn] = useState(part.en ?? '')
  const ref = ctx.state.refs.find((r) => r.id === part.ref_id)
  return (
    <div className="part-input">
      <input value={text} placeholder={placeholder} onChange={(e) => setText(e.target.value)} onBlur={() => text !== (part.text ?? '') && onSave({ text })} />
      <input value={en} placeholder="English (tùy chọn)" onChange={(e) => setEn(e.target.value)} onBlur={() => en !== (part.en ?? '') && onSave({ en })} />
      {ref ? (
        <span className="part-ref"><img src={(ref as any).url} alt="" /><button className="ghost small" onClick={() => onSave({ ref_id: null })} title="Bỏ ảnh">✕</button></span>
      ) : (
        <button className="ghost small" onClick={() => file.current?.click()} title="Ảnh tham chiếu (tùy chọn)">+ Ảnh</button>
      )}
      <input ref={file} type="file" accept="image/*" hidden onChange={async (e) => {
        const f = e.target.files?.[0]
        e.target.value = ''
        if (!f) return
        const st = await ctx.run(api.addRef(ctx.pid, f, kind, keyName.toLowerCase().replace(/\s+/g, '_'), text || keyName))
        const added = st && (st as any).refs ? (st as any).refs.filter((r: any) => !ctx.state.refs.some((x) => x.id === r.id)) : []
        if (added.length) onSave({ ref_id: added[added.length - 1].id })
      }} />
    </div>
  )
}

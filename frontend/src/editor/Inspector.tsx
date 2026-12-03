import { useEffect, useState } from 'react'
import { api } from '../api'
import { useProject } from '../project'
import { AutoField, fmt, usePlayback } from '../util'
import SceneIdea from './SceneIdea'
import SceneImages from './SceneImages'
import SceneMotion from './SceneMotion'

const TAB_FOR: Record<string, string> = { canh: 'idea', anh: 'image', 'xem-thu': 'idea', 'chuyen-dong': 'motion' }

export default function Inspector({ mode, onMotion }: { mode: string; onMotion: (ids: string[]) => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const s = ctx.scene
  const [tab, setTab] = useState(TAB_FOR[mode] ?? 'idea')
  useEffect(() => setTab(TAB_FOR[mode] ?? 'idea'), [mode])
  if (!s) return <div className="inspector empty muted">Chọn một cảnh trên dải cảnh.</div>
  const idx = ctx.state.scenes.findIndex((x) => x.id === s.id)
  const scenes = ctx.state.scenes
  const move = (d: number) => {
    const order = scenes.map((x) => x.id)
    const j = idx + d
    if (j < 0 || j >= order.length) return
    ;[order[idx], order[j]] = [order[j], order[idx]]
    ctx.run(api.reorder(ctx.pid, order))
  }
  const inScene = pb.time > s.start + 0.5 && pb.time < s.end - 0.5
  return (
    <div className="inspector">
      <div className="insp-head">
        <div>
          <h2>Cảnh {s.number}</h2>
          <div className="muted small">
            ID <code>{s.id}</code> · {fmt(s.start)} – {fmt(s.end)} · {s.duration.toFixed(2)}s
          </div>
        </div>
        <AutoField className="label-input" value={s.label} onSave={(v) => ctx.run(api.patchScene(ctx.pid, s.id, { label: v }))} placeholder="Nhãn đoạn" />
      </div>
      <div className="lyric-box">
        {s.lyrics.length ? s.lyrics.map((l) => (
          <div key={l.id} className={`lyric ${l.draft ? 'draft' : ''}`} onClick={() => pb.seek(l.start!)}>
            <span className="muted small">{fmt(l.start)}</span> {l.text}
          </div>
        )) : <div className="muted small">{ctx.state.project.audio ? 'Đoạn nhạc không lời (intro / nhạc dạo / outro)' : 'Chưa có nhạc'}</div>}
      </div>
      {!!s.data.qa?.warnings?.length && (
        <div className="qa-box">
          <b>Cảnh báo chất lượng</b> <span className="muted">({new Date(s.data.qa.checked_at).toLocaleString('vi-VN')})</span>
          <ul>{s.data.qa.warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </div>
      )}
      <div className="insp-actions cut-row">
        <span className="small">Điểm cắt cuối cảnh {fmt(s.end)}:</span>
        <button className="small" disabled={idx === scenes.length - 1 || !ctx.state.project.audio}
          onClick={() => { pb.setLoop({ a: Math.max(0, s.end - 2), b: s.end + 2 }); pb.seek(Math.max(0, s.end - 2)); pb.play() }}
          title="Phát lặp 2 giây trước và sau điểm cắt để nghe chuyển cảnh">⟲ Nghe quanh điểm cắt</button>
        {pb.loop && <button className="small ghost" onClick={() => { pb.setLoop(null); pb.pause() }}>Dừng lặp</button>}
        <button className={`small ${s.data.cut_locked ? 'on' : ''}`} disabled={idx === scenes.length - 1}
          onClick={() => ctx.run(api.patchScene(ctx.pid, s.id, { data: { cut_locked: !s.data.cut_locked } }), s.data.cut_locked ? 'Đã mở khóa điểm cắt' : 'Đã khóa điểm cắt (gợi ý lại sẽ giữ nguyên)')}>
          {s.data.cut_locked ? '🔒 Đã khóa — mở' : 'Khóa điểm cắt'}
        </button>
        <label className="small inline">Loại cảnh
          <select value={s.data.section ?? ''} onChange={(e) => ctx.run(api.patchScene(ctx.pid, s.id, { data: { section: e.target.value } }))}>
            <option value="" disabled>—</option><option value="hat">Có lời (hát)</option><option value="dao">Nhạc dạo</option>
          </select>
        </label>
        {s.data.needs_update && <span className="warn small">⚠ Ảnh đã đổi sau khi tạo clip — cảnh cần cập nhật clip</span>}
      </div>
      <div className="insp-actions">
        <button onClick={() => pb.playRange(s.start, s.end)} disabled={!ctx.state.project.audio}>▶ Nghe đoạn này</button>
        <button onClick={() => ctx.run(api.split(ctx.pid, s.id, inScene ? pb.time : null), 'Đã tách cảnh')} title="Tách tại đầu phát (hoặc giữa cảnh)">Tách cảnh</button>
        <button onClick={() => ctx.run(api.mergeNext(ctx.pid, s.id), 'Đã gộp với cảnh sau')} disabled={idx === scenes.length - 1}>Gộp với cảnh sau</button>
        <button onClick={() => move(-1)} disabled={idx === 0} title="Đổi nội dung với cảnh trước">◀ Lên</button>
        <button onClick={() => move(1)} disabled={idx === scenes.length - 1} title="Đổi nội dung với cảnh sau">Xuống ▶</button>
        <button onClick={() => ctx.run(api.addScene(ctx.pid, s.id), 'Đã thêm cảnh')}>+ Thêm cảnh</button>
        <button className="danger ghost" onClick={() => confirm(`Xóa cảnh ${s.number}? Thời lượng sẽ nhập vào cảnh trước.`) && ctx.run(api.deleteScene(ctx.pid, s.id))}>Xóa</button>
      </div>
      <div className="tabs">
        <button className={tab === 'idea' ? 'on' : ''} onClick={() => setTab('idea')}>Ý tưởng</button>
        <button className={tab === 'image' ? 'on' : ''} onClick={() => setTab('image')}>Ảnh ({s.images.length})</button>
        <button className={tab === 'motion' ? 'on' : ''} onClick={() => setTab('motion')}>Chuyển động ({s.clips.length})</button>
      </div>
      <div className="tab-body">
        {tab === 'idea' && <SceneIdea scene={s} />}
        {tab === 'image' && <SceneImages scene={s} />}
        {tab === 'motion' && <SceneMotion scene={s} onMotion={onMotion} />}
      </div>
    </div>
  )
}

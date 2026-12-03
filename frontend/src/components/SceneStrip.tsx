import { useState } from 'react'
import { api } from '../api'
import { sceneAt, sceneStatus, useProject } from '../project'
import { fmt, usePlayback } from '../util'

export default function SceneStrip({ mode, checked, setChecked }: { mode: string; checked: string[]; setChecked: (x: string[]) => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const scenes = ctx.state.scenes
  const [dragId, setDragId] = useState<string | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const playing = sceneAt(scenes, pb.time)
  const big = mode === 'anh' || mode === 'xem-thu'

  const drop = (targetId: string) => {
    if (!dragId || dragId === targetId) return
    const order = scenes.map((s) => s.id).filter((id) => id !== dragId)
    const ti = order.indexOf(targetId)
    const from = scenes.findIndex((s) => s.id === dragId)
    const to = scenes.findIndex((s) => s.id === targetId)
    order.splice(from < to ? ti + 1 : ti, 0, dragId)
    ctx.run(api.reorder(ctx.pid, order), 'Đã đổi thứ tự nội dung cảnh (điểm cắt theo nhạc giữ nguyên)')
  }

  return (
    <div className={`strip ${big ? 'big' : ''}`}>
      {scenes.map((s) => {
        const st = sceneStatus(s)
        const img = s.current_image
        return (
          <div
            key={s.id}
            className={`card-scene st-${st.key} ${ctx.selected === s.id ? 'sel' : ''} ${playing?.id === s.id ? 'playing' : ''} ${over === s.id ? 'over' : ''}`}
            onClick={() => ctx.select(s.id)}
            draggable
            onDragStart={() => setDragId(s.id)}
            onDragEnd={() => {
              setDragId(null)
              setOver(null)
            }}
            onDragOver={(e) => {
              e.preventDefault()
              setOver(s.id)
            }}
            onDrop={() => drop(s.id)}
            title="Kéo thả để đổi thứ tự"
          >
            <div className="cs-thumb">
              {img ? <img src={img.thumb} alt="" draggable={false} /> : <span className="muted small">chưa có ảnh</span>}
              {s.approved_clip && !s.data.hold_still && <span className="cs-clip">▶ v{s.approved_clip.version}</span>}
              {!!s.data.qa?.warnings?.length && <span className="qa-badge" title={s.data.qa.warnings.join('\n')}>⚠ {s.data.qa.warnings.length}</span>}
              {s.data.needs_update && <span className="upd-badge" title="Ảnh duyệt đã đổi sau khi tạo clip — cần cập nhật clip">↻ cần cập nhật</span>}
              {s.data.section === 'hat' && <span className={`lip-badge ${lipClass(s)}`} title={lipTitle(s)}>♪{s.data.lipsync ? ' hát nhép' : ''}</span>}
              {mode === 'chuyen-dong' && (
                <input
                  type="checkbox"
                  className="cs-check"
                  checked={checked.includes(s.id)}
                  disabled={!s.approved_image_id || s.data.hold_still}
                  onClick={(e) => e.stopPropagation()}
                  onChange={(e) => setChecked(e.target.checked ? [...checked, s.id] : checked.filter((x) => x !== s.id))}
                />
              )}
            </div>
            <div className="cs-meta">
              <b>{s.number}</b> <span className="small">{s.label}</span>
              <div className="small muted">{fmt(s.start, false)} · {s.duration.toFixed(1)}s</div>
              <div className={`small st-text st-${st.key}`}>{st.text}</div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

function lipClass(s: any): string {
  const rv = s.data.lipsync_review || {}
  if (rv.approved) return 'ok'
  const v = s.data.lipsync_auto?.verdict
  if (v === 'ok') return 'ok'
  if (v && v !== 'ok') return 'warn'
  return ''
}

function lipTitle(s: any): string {
  const rv = s.data.lipsync_review || {}
  const a = s.data.lipsync_auto
  return [s.data.lipsync ? 'Cảnh có lời — hát nhép' : 'Cảnh có lời (chưa bật hát nhép)', a?.message, rv.approved ? 'Đã duyệt khẩu hình' : '']
    .filter(Boolean).join('\n')
}

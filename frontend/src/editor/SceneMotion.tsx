import { useRef } from 'react'
import { api } from '../api'
import { ACTIVE, useProject } from '../project'
import type { ClipVersion, Scene } from '../types'
import { AutoField, fmt, timeAgo, usePlayback } from '../util'

export default function SceneMotion({ scene, onMotion }: { scene: Scene; onMotion: (ids: string[]) => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const fileRef = useRef<HTMLInputElement>(null)
  const d = scene.data
  const m = d.motion || { subject: '', environment: '', camera: '' }
  const jobs = ctx.jobsFor(scene.id, ['video']).filter((j) => ACTIVE.includes(j.status) || j.status === 'unknown')
  const clip = scene.approved_clip
  const img = scene.images.find((i) => i.approved)
  const saveMotion = (k: string) => (v: string) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { motion: { [k]: v } } }))
  const avail = clip ? clip.duration - (d.fit?.source_in ?? 0) : 0

  return (
    <div className="motion">
      <div className="input-image">
        {img ? <img src={img.thumb} alt="" /> : <div className="placeholder small">Chưa duyệt ảnh</div>}
        <div className="small">
          <b>Ảnh đầu vào:</b> {img ? `v${img.version} (đã duyệt${scene.image_locked ? ', đã khóa' : ''})` : 'chưa có — hãy duyệt ảnh ở tab Ảnh'}
          <div className="muted">Sửa hướng chuyển động KHÔNG thay đổi ảnh. Clip mới luôn tạo từ đúng tệp ảnh này.</div>
        </div>
      </div>
      <label className="inline hold">
        <input type="checkbox" checked={d.hold_still} onChange={(e) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { hold_still: e.target.checked } }))} />
        Giữ ảnh tĩnh có chủ đích (không dùng clip cho cảnh này)
      </label>
      {d.hold_still && (
        <label className="inline small">
          Hiệu ứng khi xuất
          <select value={d.still_motion} onChange={(e) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { still_motion: e.target.value } }))}>
            <option value="none">Tĩnh hoàn toàn</option>
            <option value="zoom_in">Đẩy rất chậm vào</option>
            <option value="zoom_out">Kéo rất chậm ra</option>
          </select>
        </label>
      )}
      <h4>Chỉ dẫn chuyển động</h4>
      <div className="desc-form">
        <label>Chủ thể<AutoField value={m.subject} onSave={saveMotion('subject')} placeholder="người mẹ từ từ nhìn ra sân" /></label>
        <label>Môi trường<AutoField value={m.environment} onSave={saveMotion('environment')} placeholder="rèm cửa lay nhẹ, gió nhẹ" /></label>
        <label>Máy quay<AutoField value={m.camera} onSave={saveMotion('camera')} placeholder="máy cố định / đẩy chậm vào / lia trái" /></label>
      </div>
      <div className="gen-row">
        <button className="primary" disabled={!img || d.hold_still} onClick={() => onMotion([scene.id])}>Tạo chuyển động…</button>
        <button onClick={() => fileRef.current?.click()}>Tải clip có sẵn…</button>
        <input ref={fileRef} type="file" accept="video/*" hidden onChange={(e) => e.target.files?.[0] && ctx.run(api.uploadClip(ctx.pid, scene.id, e.target.files[0], img?.id ?? null), 'Đã tải clip lên')} />
        <button className="ghost" onClick={() => pb.playRange(scene.start, scene.end)}>▶ Xem lại đoạn này</button>
      </div>
      {jobs.map((j) => (
        <div key={j.id} className="job-inline">
          {j.status === 'unknown' ? '⚠' : <span className="spinner" />} {j.message} <progress value={j.progress} max={1} />
          {j.provider_job_id && <code className="small">{j.provider_job_id}</code>}
        </div>
      ))}

      {clip && !d.hold_still && (
        <div className="fit-box">
          <b>Khớp thời lượng:</b> clip v{clip.version} dài {clip.duration.toFixed(2)}s, cảnh {scene.duration.toFixed(2)}s.
          {clip.duration > scene.duration + 0.05 && (
            <label className="inline">
              Chọn đoạn trích bắt đầu từ
              <input type="range" min={0} max={Math.max(0, clip.duration - scene.duration)} step={0.04} value={d.fit.source_in}
                onChange={(e) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { fit: { source_in: +e.target.value } } }))} />
              <span>{fmt(d.fit.source_in)} → {fmt(d.fit.source_in + scene.duration)}</span>
            </label>
          )}
          {avail < scene.duration - 0.05 && (
            <div className="fit-short">
              <span className="warn">Clip ngắn hơn cảnh {(scene.duration - avail).toFixed(2)}s. Cách xử lý:</span>
              <label className="inline"><input type="radio" checked={d.fit.mode === 'freeze'} onChange={() => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { fit: { mode: 'freeze' } } }))} /> Giữ khung cuối</label>
              <label className="inline"><input type="radio" checked={d.fit.mode === 'slow'} onChange={() => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { fit: { mode: 'slow' } } }))} /> Làm chậm clip cho vừa</label>
              <button onClick={() => ctx.run(api.trimToClip(ctx.pid, scene.id), 'Đã chỉnh điểm cắt theo clip')}>Chỉnh điểm cắt theo clip</button>
              <button onClick={() => onMotion([scene.id])}>Tạo thêm (bản dài hơn)</button>
            </div>
          )}
        </div>
      )}

      <h4>Các phiên bản clip ({scene.clips.length})</h4>
      <div className="clips">
        {scene.clips.map((c) => <ClipCard key={c.id} c={c} scene={scene} />)}
        {scene.clips.length === 0 && <p className="muted small">Chưa có clip.</p>}
      </div>
    </div>
  )
}

function ClipCard({ c, scene }: { c: ClipVersion; scene: Scene }) {
  const ctx = useProject()
  return (
    <div className={`clip ${c.approved ? 'approved' : ''} ${c.from_current_image ? '' : 'old-image'}`}>
      <video src={c.url} poster={c.poster} controls muted preload="none" />
      <div className="v-meta">
        <b>Clip v{c.version}</b>
        <span className={`small ${c.from_current_image ? 'ok' : 'warn'}`}>
          {c.image_version ? (c.from_current_image ? `từ ảnh v${c.image_version} (ảnh hiện tại)` : `thuộc ảnh trước (v${c.image_version})`) : 'tải lên'}
        </span>
        <span className="small muted">{c.duration.toFixed(2)}s · {c.provider} · seed {c.seed ?? '—'} · {timeAgo(c.created_at)}</span>
        <span className="small" title={c.motion_prompt ?? ''}>{c.motion_prompt}</span>
        {c.has_audio && <span className="small muted">Có tiếng do model sinh — sẽ bị loại khi xuất</span>}
        {c.approved ? (
          <span className="ok">✓ Đang dùng <button className="ghost small" onClick={() => ctx.run(api.approveClip(ctx.pid, scene.id, null))}>Bỏ chọn</button></span>
        ) : (
          <button onClick={() => ctx.run(api.approveClip(ctx.pid, scene.id, c.id), `Đã chọn clip v${c.version}`)}>Chọn bản này</button>
        )}
      </div>
    </div>
  )
}

import { useRef, useState } from 'react'
import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import type { ClipVersion, Scene } from '../types'
import { AutoField, fmt, timeAgo, usePlayback } from '../util'
import FlowBoard from '../components/FlowBoard'
import { flowApi } from '../flowApi'
import LipsyncBox from '../components/LipsyncBox'

export default function SceneMotion({ scene, onMotion }: { scene: Scene; onMotion: (ids: string[]) => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const fileRef = useRef<HTMLInputElement>(null)
  const [board, setBoard] = useState(false)
  const d = scene.data
  const m = d.motion || { subject: '', environment: '', camera: '' }
  const jobs = ctx.jobsFor(scene.id, ['video']).filter((j) => ACTIVE.includes(j.status) || j.status === 'unknown')
  const clip = scene.approved_clip
  const img = scene.images.find((i) => i.approved)
  const saveMotion = (k: string) => (v: string) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { motion: { [k]: v } } }))
  const chain = (d.clip_chain && clip && d.clip_chain[d.clip_chain.length - 1] === clip.id ? d.clip_chain : clip ? [clip.id] : [])
  const chainClips = chain.map((id) => scene.clips.find((c) => c.id === id)).filter(Boolean) as ClipVersion[]
  const avail = chainClips.reduce((t, c, i) => t + Math.max(0, c.duration - (i === 0 ? d.fit?.source_in ?? 0 : 1 / 24)), 0)
  const vprov = ctx.settings?.providers.video ?? []
  const defVideo = (vprov.find((p) => p.default && p.available) ?? vprov.find((p) => p.available))?.name ?? 'local_motion'
  const lipProv = vprov.filter((p) => p.supports_lipsync && p.available)
  const appGen = ctx.settings?.video_generation === true
  const p = ctx.state.project
  const hasVocal = !!(p.audio?.vocal_filename && p.audio?.vocal_check?.ok)

  return (
    <div className="motion">
      <div className="input-image">
        {img ? <img src={img.thumb} alt="" /> : <div className="placeholder small">Chưa duyệt ảnh</div>}
        <div className="small">
          <b>Ảnh đầu vào:</b> {img ? `v${img.version} (đã duyệt${scene.image_locked ? ', đã khóa' : ''})` : 'chưa có — hãy duyệt ảnh ở tab Ảnh'}
          <div className="muted">{appGen ? 'Sửa hướng chuyển động KHÔNG thay đổi ảnh. Clip mới luôn tạo từ đúng tệp ảnh này.'
            : 'Người làm dùng đúng ảnh này làm khung đầu; clip nhập về được gắn với ảnh này (mã lượt ghi phiên bản ảnh).'}</div>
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
      <div className="gen-row">
        <label className="inline small" title={appGen ? 'Model hát nhép theo đúng đoạn nhạc của cảnh (cần dịch vụ hỗ trợ: ElevenLabs Creatify hoặc ComfyUI Wan2.2 S2V)'
          : 'Người làm dùng đoạn giọng / nhạc đúng mốc của cảnh; clip nhập về phát đúng 1× từ đầu cảnh, dịch khung và kiểm tra khẩu hình được'}>
          <input type="checkbox" checked={!!d.lipsync} onChange={(e) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { lipsync: e.target.checked } }))} />
          Cảnh hát nhép
        </label>
        {appGen && d.lipsync && !lipProv.length && <span className="warn small">Chưa có dịch vụ hát nhép sẵn sàng — sẽ tạo chuyển động thường.</span>}
        <label className="inline small">Vào cảnh
          <select value={d.transition_in ?? 'cut'} onChange={(e) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { transition_in: e.target.value } }))}>
            <option value="cut">Cắt thẳng</option><option value="fade">Mờ từ đen</option>
          </select>
        </label>
        <label className="inline small">Ra cảnh
          <select value={d.transition_out ?? 'cut'} onChange={(e) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { transition_out: e.target.value } }))}>
            <option value="cut">Cắt thẳng</option><option value="fade">Mờ về đen</option>
          </select>
        </label>
      </div>
      <h4>{appGen ? 'Chỉ dẫn chuyển động' : 'Chỉ dẫn chuyển động cho người làm'}</h4>
      {!appGen && <p className="muted small" style={{ marginTop: 0 }}>In vào gói làm chuyển động, bảng Excel và bộ Premiere. Người làm tự chỉnh trong công cụ của mình tới khi ưng.</p>}
      <div className="desc-form">
        <label>Chủ thể<AutoField value={m.subject} onSave={saveMotion('subject')} placeholder="người mẹ từ từ nhìn ra sân" /></label>
        <label>Môi trường<AutoField value={m.environment} onSave={saveMotion('environment')} placeholder="rèm cửa lay nhẹ, gió nhẹ" /></label>
        <label>Máy quay<AutoField value={m.camera} onSave={saveMotion('camera')} placeholder="máy cố định / đẩy chậm vào / lia trái" /></label>
      </div>
      {!appGen && img && !d.hold_still && (
        <div className="gen-row small">
          <b>Giao cho người làm:</b>
          <a href={img.url} download title="Ảnh đã duyệt — dùng làm khung đầu (image-to-video)">⤓ ảnh khung đầu v{img.version}</a>
          {p.audio?.path && <a href={flowApi.audioSliceUrl(ctx.pid, scene.id, 'mix')} download title="Đoạn nhạc đúng mốc cảnh (WAV 48 kHz)">⤓ nhạc cảnh</a>}
          {p.audio?.path && d.lipsync && hasVocal && <a href={flowApi.audioSliceUrl(ctx.pid, scene.id, 'vocal')} download title="Đoạn giọng tách đúng mốc — dùng cho hát nhép">⤓ giọng cảnh</a>}
          <a href={api.flowPackUrl(ctx.pid, [scene.id], 'video')} download>⤓ gói cảnh này (.zip)</a>
          <span className="muted">cần {scene.duration.toFixed(2)}s ≈ {Math.round(scene.duration * 24)} khung</span>
        </div>
      )}
      <div className="gen-row">
        {appGen
          ? <button className="primary" disabled={!img || d.hold_still} onClick={() => onMotion([scene.id])}>Tạo chuyển động…</button>
          : <button className="primary" disabled={!img || d.hold_still} onClick={() => setBoard(true)}
              title="Chọn công cụ đã dùng; tên tệp theo mã lượt để app gắn đúng ảnh">Nhập clip đã làm…</button>}
        <button onClick={() => fileRef.current?.click()}>Tải clip có sẵn…</button>
        <input ref={fileRef} type="file" accept="video/*" hidden onChange={(e) => e.target.files?.[0] && ctx.run(api.uploadClip(ctx.pid, scene.id, e.target.files[0], img?.id ?? null), 'Đã tải clip lên')} />
        <button className="ghost" onClick={() => pb.playRange(scene.start, scene.end)}>▶ Xem lại đoạn này</button>
      </div>
      {appGen && (
        <div className="flow-helper">
          <button className="ghost small" disabled={!img || d.hold_still} onClick={() => setBoard(true)}>Làm tay cảnh này (Google Flow, Kling, Runway…)…</button>
        </div>
      )}
      {board && <FlowBoard mode="video" sceneIds={[scene.id]} onClose={() => setBoard(false)} />}
      {jobs.map((j) => (
        <div key={j.id} className="job-inline">
          {j.status === 'unknown' ? '⚠' : <span className="spinner" />} {j.message} <progress value={j.progress} max={1} />
          {j.provider_job_id && <code className="small">{j.provider_job_id}</code>}
        </div>
      ))}

      {d.section === 'hat' && !d.hold_still && <LipsyncBox scene={scene} onMotion={appGen ? onMotion : () => setBoard(true)} />}

      {clip && !d.hold_still && !(clip.params as any)?.lipsync && (
        <div className="fit-box">
          <b>Khớp thời lượng:</b> {chainClips.length > 1 ? `chuỗi ${chainClips.map((c) => 'v' + c.version).join(' + ')} dài ${avail.toFixed(2)}s` : `clip v${clip.version} dài ${clip.duration.toFixed(2)}s`}, cảnh {scene.duration.toFixed(2)}s.
          {chainClips.length <= 1 && clip.duration > scene.duration + 0.05 && (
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
              {appGen ? <>
                <button onClick={() => ctx.run(api.extendClip(ctx.pid, scene.id, clip.id, defVideo, newKey()), 'Đang tạo clip nối tiếp từ khung cuối…')}
                  title="Tạo clip mới bắt đầu từ khung cuối của clip này, rồi nối liền khi xuất">Nối tiếp từ khung cuối</button>
                <button onClick={() => onMotion([scene.id])}>Tạo bản dài hơn</button>
              </> : <span className="muted small">hoặc làm bản dài hơn bằng công cụ của bạn rồi <button className="small" onClick={() => setBoard(true)}>nhập clip</button></span>}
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
          {c.params?.parent_clip_id ? `nối tiếp từ clip v${scene.clips.find((x) => x.id === c.params!.parent_clip_id)?.version ?? '?'} · ` : ''}
          {c.params?.lipsync ? `hát nhép #${(c.params as any).lipsync_take?.take ?? '?'} · ` : ''}
          {c.image_version ? (c.from_current_image ? `từ ảnh v${c.image_version} (ảnh hiện tại)` : `thuộc ảnh trước (v${c.image_version})`) : 'tải lên'}
        </span>
        <span className="small muted">{c.duration.toFixed(2)}s · {c.provider} · seed {c.seed ?? '—'} · {timeAgo(c.created_at)}</span>
        <span className="small" title={c.motion_prompt ?? ''}>{c.motion_prompt}</span>
        {c.has_audio && <span className="small muted">Có tiếng do model sinh — sẽ bị loại khi xuất</span>}
        {c.approved ? (
          <span className="ok">✓ Đang dùng <button className="ghost small" onClick={() => ctx.run(api.approveClip(ctx.pid, scene.id, null, scene.approved_clip_id))}>Bỏ chọn</button></span>
        ) : (
          <button onClick={() => ctx.run(api.approveClip(ctx.pid, scene.id, c.id, scene.approved_clip_id), `Đã chọn clip v${c.version}`)}>Chọn bản này</button>
        )}
      </div>
    </div>
  )
}


/** 1.5 (app chỉ ý tưởng + ảnh): tab Chuyển động chỉ còn chỉ dẫn cho người làm ngoài app — in vào gói bàn giao và bộ Premiere.
 *  Không nhập / duyệt clip, không hát nhép. */
export function MotionNotes({ scene }: { scene: Scene }) {
  const ctx = useProject()
  const pb = usePlayback()
  const d = scene.data
  const m = d.motion || { subject: '', environment: '', camera: '' }
  const img = scene.images.find((i) => i.approved)
  const p = ctx.state.project
  const patch = (data: object) => ctx.run(api.patchScene(ctx.pid, scene.id, { data }))
  const saveMotion = (k: string) => (v: string) => patch({ motion: { [k]: v } })
  return (
    <div className="motion">
      <div className="input-image">
        {img ? <img src={img.thumb} alt="" /> : <div className="placeholder small">Chưa duyệt ảnh</div>}
        <div className="small">
          <b>Ảnh bàn giao:</b> {img ? `v${img.version} (đã duyệt${scene.image_locked ? ', đã khóa' : ''})` : 'chưa có — hãy duyệt ảnh ở tab Ảnh'}
          <div className="muted">Người làm dùng đúng ảnh này làm khung đầu khi tự làm chuyển động ngoài app, rồi dựng trong Premiere theo mốc cảnh.</div>
        </div>
      </div>
      <label className="inline hold">
        <input type="checkbox" checked={d.hold_still} onChange={(e) => patch({ hold_still: e.target.checked })} />
        Giữ ảnh tĩnh có chủ đích (không cần làm chuyển động cho cảnh này)
      </label>
      {d.hold_still && (
        <label className="inline small">
          Hiệu ứng trong bộ Premiere / bản xem thử
          <select value={d.still_motion} onChange={(e) => patch({ still_motion: e.target.value })}>
            <option value="none">Tĩnh hoàn toàn</option>
            <option value="zoom_in">Đẩy rất chậm vào</option>
            <option value="zoom_out">Kéo rất chậm ra</option>
          </select>
        </label>
      )}
      <div className="gen-row">
        <label className="inline small">Vào cảnh
          <select value={d.transition_in ?? 'cut'} onChange={(e) => patch({ transition_in: e.target.value })}>
            <option value="cut">Cắt thẳng</option><option value="fade">Mờ từ đen</option>
          </select>
        </label>
        <label className="inline small">Ra cảnh
          <select value={d.transition_out ?? 'cut'} onChange={(e) => patch({ transition_out: e.target.value })}>
            <option value="cut">Cắt thẳng</option><option value="fade">Mờ về đen</option>
          </select>
        </label>
      </div>
      <h4>Chỉ dẫn chuyển động cho người làm</h4>
      <p className="muted small" style={{ marginTop: 0 }}>In vào gói bàn giao (kèm prompt tiếng Anh) và bộ Premiere. Người làm tự chỉnh trong công cụ của mình tới khi ưng.</p>
      <div className="desc-form">
        <label>Chủ thể<AutoField value={m.subject} onSave={saveMotion('subject')} placeholder="người mẹ từ từ nhìn ra sân" /></label>
        <label>Môi trường<AutoField value={m.environment} onSave={saveMotion('environment')} placeholder="rèm cửa lay nhẹ, gió nhẹ" /></label>
        <label>Máy quay<AutoField value={m.camera} onSave={saveMotion('camera')} placeholder="máy cố định / đẩy chậm vào / lia trái" /></label>
      </div>
      {img && !d.hold_still && (
        <div className="gen-row small">
          <b>Bàn giao cảnh này:</b>
          <a href={img.url} download title="Ảnh đã duyệt — dùng làm khung đầu">⤓ ảnh v{img.version}</a>
          {p.audio?.path && <a href={flowApi.audioSliceUrl(ctx.pid, scene.id, 'mix')} download title="Đoạn nhạc đúng mốc cảnh (WAV 48 kHz)">⤓ nhạc cảnh</a>}
          <a href={api.flowPackUrl(ctx.pid, [scene.id], 'video')} download>⤓ gói cảnh này (.zip)</a>
          <span className="muted">cần {scene.duration.toFixed(2)}s ≈ {Math.round(scene.duration * 24)} khung</span>
        </div>
      )}
      <div className="gen-row">
        <button className="ghost" onClick={() => pb.playRange(scene.start, scene.end)}>▶ Nghe lại đoạn này</button>
        <a className="btn ghost" href={`#/p/${ctx.pid}/ban-giao`}>Mở khu Bàn giao (cả bài)</a>
      </div>
    </div>
  )
}

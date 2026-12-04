import { api, newKey } from '../api'
import { ACTIVE, useProject } from '../project'
import type { LipsyncTake, Scene } from '../types'
import { fmt, usePlayback } from '../util'

export const CHECKS: [string, string][] = [
  ['vao_dung_chu_dau', 'Vào đúng chữ đầu'],
  ['theo_kip_am_nhanh', 'Khẩu hình theo kịp các âm tiết nhanh'],
  ['ngan_tu_nhien', 'Giữ miệng tự nhiên trong chữ ngân'],
  ['ngung_khi_dut', 'Ngừng hát khi giọng dứt'],
]

/** Duyệt hát nhép từng câu ở tốc độ 1x: nghe/xem lặp, dịch khẩu hình theo khung, kiểm tra tự động, checklist. */
export default function LipsyncBox({ scene, onMotion }: { scene: Scene; onMotion: (ids: string[]) => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const d = scene.data
  const clip = scene.approved_clip
  const take = (clip?.params as any)?.lipsync_take as LipsyncTake | undefined
  const isLip = !!(clip?.params as any)?.lipsync
  const off = d.lipsync_offset_frames ?? 0
  const rv = (d.lipsync_review || {}) as Record<string, any>
  const auto = d.lipsync_auto
  const p = ctx.state.project
  const src = p.audio?.vocal_filename && p.audio?.vocal_check?.ok ? 'stem giọng chính' : 'bản phối'
  const vprov = ctx.settings?.providers.video ?? []
  const lipProv = vprov.filter((x) => x.supports_lipsync && x.available)
  const clipLipProv = vprov.filter((x) => x.supports_video_lipsync && x.available)
  const appGen = ctx.settings?.video_generation === true
  const maxLen = Math.min(...lipProv.map((x) => x.lipsync_max_seconds ?? x.max_seconds ?? 8), 8)
  const checking = ctx.jobsFor(scene.id, ['lipsync_check']).some((j) => ACTIVE.includes(j.status))
  const setOff = (n: number) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { lipsync_offset_frames: n } }))
  const setRv = (patch: object) => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { lipsync_review: patch } }))
  const loop = () => { pb.setLoop({ a: scene.start, b: scene.end }); pb.seek(scene.start); pb.play() }
  const short = isLip && clip ? clip.duration + Math.max(0, off) / 24 < scene.duration - 0.05 : false

  return (
    <div className="lip-box">
      <h4>Hát nhép câu này <span className="muted small">({fmt(scene.start)}–{fmt(scene.end)}, môi bám theo {src})</span></h4>
      {scene.lyrics.length > 0 && <div className="small">♪ {scene.lyrics.map((l) => l.text).join(' / ')}</div>}
      {!d.lipsync && <p className="warn small">Cảnh có lời nhưng chưa bật hát nhép. <button className="small" onClick={() => ctx.run(api.patchScene(ctx.pid, scene.id, { data: { lipsync: true } }))}>Bật hát nhép</button></p>}
      {clip && !isLip && <p className="warn small">Clip đang chọn chỉ có chuyển động đầu / máy quay — <b>chưa đạt</b> tiêu chí hát nhép.</p>}
      {take && (
        <div className="small take-info">
          Lượt hát nhép <b>#{take.take}</b> · {take.tool_label || take.tool}{take.model ? ` · ${take.model}` : ''} · đầu vào: {take.base.kind === 'clip' ? 'clip nền' : `ảnh v${take.base.image_version ?? '?'}`}
          {' '}· audio {take.audio.source === 'vocal' ? 'stem giọng' : 'bản phối'} {fmt(take.audio.start)}–{fmt(take.audio.end)} · khung {take.frames.start}–{take.frames.end} @{take.frames.fps}fps
        </div>
      )}
      <div className="gen-row">
        <button className="primary small" onClick={loop}>⟲ Nghe + xem lặp câu (1×)</button>
        {pb.loop && <button className="small ghost" onClick={() => { pb.setLoop(null); pb.pause() }}>Dừng lặp</button>}
        <span className="small"><b>Căn khẩu hình</b> (±1 khung, phát 1×):</span>
        <button className="small" onClick={() => setOff(off - 1)} title="Hình sớm lên 1 khung">−1</button>
        <b className="small">{off > 0 ? `+${off}` : off} khung</b>
        <button className="small" onClick={() => setOff(off + 1)} title="Hình chậm lại 1 khung">+1</button>
        {off !== 0 && <button className="small ghost" onClick={() => setOff(0)}>về 0</button>}
      </div>
      <div className="gen-row">
        <button className="small" disabled={!clip || checking} onClick={() => ctx.run(api.lipsyncCheck(ctx.pid, scene.id, newKey()), 'Đang phân tích khẩu hình…')}>
          {checking ? 'Đang phân tích…' : 'Phân tích khẩu hình tự động'}
        </button>
        {auto && (
          <span className={`small ${auto.verdict === 'ok' ? 'ok' : 'warn'}`}>
            {auto.message} {auto.clip_id !== clip?.id && <span className="muted">(của clip trước)</span>}
            {auto.verdict === 'lech_deu' && (auto as any).suggested_offset !== undefined && (auto as any).suggested_offset !== off && (
              <button className="small" onClick={() => setOff((auto as any).suggested_offset)}>Áp dụng dịch {(auto as any).suggested_offset} khung</button>
            )}
          </span>
        )}
      </div>
      <div className="lip-checks">
        {CHECKS.map(([k, label]) => (
          <label key={k} className="inline small"><input type="checkbox" checked={!!rv[k]} onChange={(e) => setRv({ [k]: e.target.checked })} /> {label}</label>
        ))}
        <input className="small" placeholder="Ghi chú (vd: lệch ở chữ 'về')" defaultValue={(rv.note as string) || ''} onBlur={(e) => e.target.value !== (rv.note || '') && setRv({ note: e.target.value })} />
      </div>
      <div className="gen-row">
        {rv.approved
          ? <span className="ok small">✓ Đã duyệt khẩu hình câu này <button className="ghost small" onClick={() => setRv({ approved: false })}>Bỏ duyệt</button></span>
          : <button className="small" disabled={!isLip || !CHECKS.every(([k]) => rv[k])} onClick={() => setRv({ approved: true, approved_take: take?.take ?? null })}
              title="Cần tick đủ 4 tiêu chí ở tốc độ 1x">Duyệt khẩu hình câu này</button>}
        {appGen
          ? <button className="small" onClick={() => onMotion([scene.id])} title="Môi sai ở giữa câu: tạo lượt mới chỉ cho câu này">Tạo lại câu này</button>
          : <button className="small" onClick={() => onMotion([scene.id])} title="Môi sai: làm lại câu này bằng công cụ của bạn (đúng đoạn giọng của cảnh) rồi nhập clip mới">Nhập lượt làm lại…</button>}
        {appGen && clip && !isLip && clipLipProv.length > 0 && (
          <button className="small" onClick={() => ctx.run(api.clipLipsync(ctx.pid, scene.id, clip.id, clipLipProv[0].name, newKey()), 'Đang hát nhép trên clip nền…')}>
            Hát nhép trên clip này ({clipLipProv[0].label})
          </button>
        )}
        {(short || scene.duration > maxLen + 0.05) && (
          <button className="small" onClick={() => ctx.run(api.splitPause(ctx.pid, scene.id, maxLen), 'Đã tách cảnh ở điểm nghỉ')}
            title={`Model hát nhép tạo tối đa ~${maxLen.toFixed(1)}s/lượt — tách ở khoảng nghỉ của giọng, không cắt giữa chữ`}>
            Tách ở điểm nghỉ (≤ {maxLen.toFixed(1)}s)
          </button>
        )}
      </div>
      {short && <p className="warn small">Clip hát nhép ngắn hơn cảnh — không làm chậm (giữ tốc độ 1×): {appGen ? 'tạo lại' : 'làm lại đủ độ dài'} hoặc tách cảnh ở điểm nghỉ.</p>}
      {appGen && !lipProv.length && <p className="muted small">Chưa có dịch vụ hát nhép sẵn sàng (ElevenLabs cần quyền tạo video; ComfyUI S2V cần máy GPU).</p>}
      {!appGen && !clip && <p className="muted small">Người làm hát nhép bằng công cụ của mình với đúng đoạn {src === 'stem giọng chính' ? 'giọng tách' : 'nhạc'} của cảnh (tải ở trên), 1×, rồi nhập clip — app ghi lượt hát nhép, xem lặp, dịch khung và kiểm tra khẩu hình như clip AI.</p>}
    </div>
  )
}

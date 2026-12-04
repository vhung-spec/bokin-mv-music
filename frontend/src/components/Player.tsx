import { useEffect, useRef, useState } from 'react'
import { clipOn, sceneAt, useProject } from '../project'
import type { ClipVersion, Crop, ImageVersion, LyricLine, Scene, SceneData } from '../types'
import { fmt, usePlayback } from '../util'

export const ASPECTS: { key: string; label: string; css: string }[] = [
  { key: '16:9', label: '16:9', css: '16 / 9' },
  { key: '9:16', label: '9:16 dọc', css: '9 / 16' },
  { key: '1:1', label: '1:1', css: '1 / 1' },
]
export const cropFor = (d: SceneData, aspect: string): Crop | null => (aspect === '16:9' ? d.crop : d.crops?.[aspect]) ?? null

/** Lời đang hát: tô màu từng chữ đã hát (xem trước karaoke). */
function KaraokeLine({ line, time, on }: { line: LyricLine; time: number; on: boolean }) {
  if (!on || !line.words?.length) return <>{line.text}</>
  return (
    <>
      {line.words.map((w, i) => (
        <span key={i} className={time >= w.t ? 'sung' : ''}>{w.w}{i < line.words!.length - 1 ? ' ' : ''}</span>
      ))}
    </>
  )
}

/** Vị trí hiển thị theo vùng cắt 16:9 (giống lúc xuất). */
export function cropStyle(crop: Crop | null, srcW: number, srcH: number, boxW: number): React.CSSProperties {
  if (!crop || !srcW || !srcH) return { width: '100%', height: '100%', objectFit: 'cover' }
  const dispW = boxW / crop.w
  const dispH = dispW * (srcH / srcW)
  return { position: 'absolute', width: dispW, height: dispH, left: -crop.x * dispW, top: -crop.y * dispH, maxWidth: 'none', objectFit: 'fill' }
}

export default function Player({ preferClips, pick, zoomable, extra, clipFor }: {
  preferClips: boolean
  /** clip hiển thị cho cảnh (duyệt clip nộp về: clip của lượt thay cho clip đã chọn) */
  clipFor?: (s: Scene) => ClipVersion | null
  /** ảnh hiển thị cho cảnh (duyệt toàn bài: phiên bản đang xem thử thay cho ảnh đã duyệt) */
  pick?: (s: Scene) => ImageVersion | null
  /** cho phóng vùng mặt để kiểm tra môi / mắt */
  zoomable?: boolean
  extra?: React.ReactNode
}) {
  const ctx = useProject()
  const clipFlow = clipOn(ctx.settings)  // 1.5: tắt = chỉ xem ảnh tĩnh (app không nhận clip)
  const pb = usePlayback()
  const scenes = ctx.state.scenes
  const [mode, setMode] = useState<'clip' | 'still'>(preferClips ? 'clip' : 'still')
  const [loopScene, setLoopScene] = useState(false)
  const [aspect, setAspect] = useState(() => sessionStorage.getItem('aspect') || '16:9')
  const box = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const [boxW, setBoxW] = useState(640)
  const [zoom, setZoom] = useState<{ x: number; y: number } | null>(null)
  useEffect(() => setMode(preferClips ? 'clip' : 'still'), [preferClips])
  useEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(() => setBoxW(el.clientWidth))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // chưa có nhạc: hiển thị cảnh đang chọn; có nhạc: cảnh tại đầu phát
  const cur: Scene | null = ctx.state.project.audio ? sceneAt(scenes, pb.time) : ctx.scene ?? scenes[0] ?? null
  const clip = clipFlow && cur && mode === 'clip' && !cur.data.hold_still ? (clipFor ? clipFor(cur) : null) ?? cur.approved_clip : null
  const img = cur ? (pick ? pick(cur) : null) ?? cur.current_image : null
  const crop = cur ? cropFor(cur.data, aspect) : null
  const karaokeOn = !!(ctx.state.project.settings as any)?.karaoke?.enabled

  // đồng bộ video với nhạc (nhạc là đồng hồ chuẩn)
  useEffect(() => {
    const v = video.current
    if (!v || !clip || !cur) return
    // hát nhép: clip bắt đầu đúng đầu cảnh, phát 1x, dịch theo số khung người dựng chọn; đồng bộ chặt hơn (≈1 khung)
    const lip = !!clip.params?.lipsync
    const srcIn = lip ? 0 : cur.data.fit?.source_in ?? 0
    const off = lip ? (cur.data.lipsync_offset_frames ?? 0) / 24 : 0
    const sceneDur = cur.end - cur.start
    const avail = Math.max(0.04, clip.duration - srcIn)
    const slow = !lip && cur.data.fit?.mode === 'slow' && avail < sceneDur
    const rate = slow ? avail / sceneDur : 1
    let expected = srcIn + (pb.time - cur.start) * rate - off
    if (expected > clip.duration - 0.04) expected = clip.duration - 0.04
    if (Math.abs(v.currentTime - expected) > (lip ? 0.05 : 0.12)) v.currentTime = Math.max(0, expected)
    v.playbackRate = rate
    const atEnd = expected >= clip.duration - 0.05
    if (pb.playing && !atEnd && v.paused) v.play().catch(() => {})
    if ((!pb.playing || atEnd) && !v.paused) v.pause()
  }, [pb.time, pb.playing, clip?.id, cur?.id])

  useEffect(() => {
    if (loopScene && cur) pb.setLoop({ a: cur.start, b: cur.end })
    else pb.setLoop(null)
  }, [loopScene, cur?.id])

  const allLines = ctx.state.project.lyrics.lines
  const lyric = allLines.find((l) => l.start !== null && pb.time >= l.start - 0.2 && pb.time < (l.end ?? l.start + 3) + 0.4)
  const idx = cur ? scenes.findIndex((s) => s.id === cur.id) : -1

  return (
    <div className="player">
      <div className={`screen aspect-${aspect.replace(':', '-')} ${zoom ? 'zoomed' : ''}`} ref={box} style={{ aspectRatio: ASPECTS.find((a) => a.key === aspect)?.css }}
        onClick={(e) => {
          if (!zoomable || !zoom) return
          const r = e.currentTarget.getBoundingClientRect()
          setZoom({ x: ((e.clientX - r.left) / r.width) * 100, y: ((e.clientY - r.top) / r.height) * 100 })
        }}>
        <div className="zoom-layer" style={zoom ? { transform: 'scale(2.6)', transformOrigin: `${zoom.x}% ${zoom.y}%` } : undefined}>
        {clip ? (
          <video
            key={clip.id}
            ref={video}
            src={clip.url}
            muted
            playsInline
            preload="auto"
            style={cropStyle(crop, clip.width, clip.height, boxW)}
          />
        ) : img ? (
          <img src={img.url} alt="" style={{ ...cropStyle(crop, img.width, img.height, boxW), ...(cur?.data.still_motion !== 'none' && cur?.data.hold_still && pb.playing ? {} : {}) }} />
        ) : (
          <div className="screen-empty">{cur ? 'Cảnh chưa có ảnh' : 'Chưa có cảnh'}</div>
        )}
        </div>
        {zoom && <div className="zoom-hint">Phóng ×2.6 — bấm vào vùng cần xem (mặt / môi)</div>}
        {cur && (
          <div className="screen-badges">
            <span className="b">Cảnh {cur.number}</span>
            <span className="b soft">{cur.label}</span>
            {clip ? <span className="b blue">Clip v{clip.version}</span> : img ? <span className={`b ${img.approved ? 'green' : 'amber'}`}>Ảnh v{img.version}{img.approved ? '' : ' · chưa duyệt'}</span> : null}
          </div>
        )}
        {lyric && <div className={`screen-lyric ${karaokeOn ? 'karaoke' : ''}`}><KaraokeLine line={lyric} time={pb.time} on={karaokeOn} /></div>}
      </div>
      <div className="player-bar">
        <button className="icon" onClick={() => idx > 0 && ctx.select(scenes[idx - 1].id)} title="Cảnh trước">⏮</button>
        <button className="play" onClick={pb.toggle} disabled={!ctx.state.project.audio}>{pb.playing ? '❚❚ Dừng' : '▶ Phát'}</button>
        <button className="icon" onClick={() => idx < scenes.length - 1 && ctx.select(scenes[idx + 1].id)} title="Cảnh sau">⏭</button>
        <span className="time">{fmt(pb.time)} / {fmt(ctx.duration)}</span>
        {clipFlow && <div className="seg">
          <button className={mode === 'still' ? 'on' : ''} onClick={() => setMode('still')}>Ảnh tĩnh</button>
          <button className={mode === 'clip' ? 'on' : ''} onClick={() => setMode('clip')}>Clip đã chọn</button>
        </div>}
        <label className="small inline"><input type="checkbox" checked={loopScene} onChange={(e) => setLoopScene(e.target.checked)} /> Lặp cảnh</label>
        {zoomable && (
          <button className={`small ${zoom ? 'on' : ''}`} title={clipFlow ? 'Phóng vùng mặt để kiểm tra môi, mắt, tay (bấm vào ảnh để chọn vùng)' : 'Phóng vùng mặt để kiểm tra mặt, mắt, tay (bấm vào ảnh để chọn vùng)'}
            onClick={() => setZoom(zoom ? null : { x: 50, y: 35 })}>{zoom ? 'Bỏ phóng' : '🔍 Phóng mặt'}</button>
        )}
        {extra}
        <select className="aspect-select" value={aspect} title="Xem thử theo tỷ lệ khung khi xuất"
          onChange={(e) => { setAspect(e.target.value); sessionStorage.setItem('aspect', e.target.value) }}>
          {ASPECTS.map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}
        </select>
      </div>
    </div>
  )
}

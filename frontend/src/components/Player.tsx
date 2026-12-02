import { useEffect, useRef, useState } from 'react'
import { sceneAt, useProject } from '../project'
import type { Crop, Scene } from '../types'
import { fmt, usePlayback } from '../util'

/** Vị trí hiển thị theo vùng cắt 16:9 (giống lúc xuất). */
export function cropStyle(crop: Crop | null, srcW: number, srcH: number, boxW: number): React.CSSProperties {
  if (!crop || !srcW || !srcH) return { width: '100%', height: '100%', objectFit: 'cover' }
  const dispW = boxW / crop.w
  const dispH = dispW * (srcH / srcW)
  return { position: 'absolute', width: dispW, height: dispH, left: -crop.x * dispW, top: -crop.y * dispH, maxWidth: 'none', objectFit: 'fill' }
}

export default function Player({ preferClips }: { preferClips: boolean }) {
  const ctx = useProject()
  const pb = usePlayback()
  const scenes = ctx.state.scenes
  const [mode, setMode] = useState<'clip' | 'still'>(preferClips ? 'clip' : 'still')
  const [loopScene, setLoopScene] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const [boxW, setBoxW] = useState(640)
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
  const clip = cur && mode === 'clip' && !cur.data.hold_still ? cur.approved_clip : null
  const img = cur?.current_image ?? null
  const crop = cur?.data.crop ?? null

  // đồng bộ video với nhạc (nhạc là đồng hồ chuẩn)
  useEffect(() => {
    const v = video.current
    if (!v || !clip || !cur) return
    const srcIn = cur.data.fit?.source_in ?? 0
    const sceneDur = cur.end - cur.start
    const avail = Math.max(0.04, clip.duration - srcIn)
    const slow = cur.data.fit?.mode === 'slow' && avail < sceneDur
    const rate = slow ? avail / sceneDur : 1
    let expected = srcIn + (pb.time - cur.start) * rate
    if (expected > clip.duration - 0.04) expected = clip.duration - 0.04
    if (Math.abs(v.currentTime - expected) > 0.12) v.currentTime = Math.max(0, expected)
    v.playbackRate = rate
    const atEnd = expected >= clip.duration - 0.05
    if (pb.playing && !atEnd && v.paused) v.play().catch(() => {})
    if ((!pb.playing || atEnd) && !v.paused) v.pause()
  }, [pb.time, pb.playing, clip?.id, cur?.id])

  useEffect(() => {
    if (loopScene && cur) pb.setLoop({ a: cur.start, b: cur.end })
    else pb.setLoop(null)
  }, [loopScene, cur?.id])

  const lyric = cur?.lyrics.find((l) => l.start !== null && pb.time >= l.start && pb.time < (l.end ?? l.start + 3))
  const idx = cur ? scenes.findIndex((s) => s.id === cur.id) : -1

  return (
    <div className="player">
      <div className="screen" ref={box}>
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
        {cur && (
          <div className="screen-badges">
            <span className="b">Cảnh {cur.number}</span>
            <span className="b soft">{cur.label}</span>
            {clip ? <span className="b blue">Clip v{clip.version}</span> : img ? <span className={`b ${img.approved ? 'green' : 'amber'}`}>Ảnh v{img.version}{img.approved ? '' : ' · chưa duyệt'}</span> : null}
          </div>
        )}
        {lyric && <div className="screen-lyric">{lyric.text}</div>}
      </div>
      <div className="player-bar">
        <button className="icon" onClick={() => idx > 0 && ctx.select(scenes[idx - 1].id)} title="Cảnh trước">⏮</button>
        <button className="play" onClick={pb.toggle} disabled={!ctx.state.project.audio}>{pb.playing ? '❚❚ Dừng' : '▶ Phát'}</button>
        <button className="icon" onClick={() => idx < scenes.length - 1 && ctx.select(scenes[idx + 1].id)} title="Cảnh sau">⏭</button>
        <span className="time">{fmt(pb.time)} / {fmt(ctx.duration)}</span>
        <div className="seg">
          <button className={mode === 'still' ? 'on' : ''} onClick={() => setMode('still')}>Ảnh tĩnh</button>
          <button className={mode === 'clip' ? 'on' : ''} onClick={() => setMode('clip')}>Clip đã chọn</button>
        </div>
        <label className="small inline"><input type="checkbox" checked={loopScene} onChange={(e) => setLoopScene(e.target.checked)} /> Lặp cảnh</label>
      </div>
    </div>
  )
}

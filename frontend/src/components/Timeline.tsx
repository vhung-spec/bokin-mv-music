import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { clipOn, sceneStatus, useProject } from '../project'
import type { LyricLine } from '../types'
import { fmt, usePlayback } from '../util'

const cache: Record<string, { peaks: number[]; perSec: number; beats: number[]; downbeats: number[] }> = {}

function useAudioData(pid: string, path: string | undefined) {
  const [d, setD] = useState(path ? cache[path] : undefined)
  useEffect(() => {
    if (!path) return
    if (cache[path]) return setD(cache[path])
    Promise.all([api.peaks(pid), api.analysis(pid)]).then(([p, a]) => {
      cache[path] = { peaks: p.data, perSec: p.per_sec, beats: a.beats || [], downbeats: a.downbeats || [] }
      setD(cache[path])
    })
  }, [pid, path])
  return d
}

export default function Timeline({ mode, onLineDrag, height }: { mode: 'lyrics' | 'scenes'; onLineDrag?: (id: string, t: number) => void; height?: number }) {
  const ctx = useProject()
  const pb = usePlayback()
  const { state, duration } = ctx
  const audio = state.project.audio
  const bst = (state.project.settings || {}) as any
  const data = useAudioData(ctx.pid, audio?.path ? `${audio.path}|${bst.tempo_factor ?? 1}|${bst.downbeat_anchor ?? ''}` : undefined)
  const wrap = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [cw, setCw] = useState(800)
  const [zoom, setZoom] = useState(1)
  const [drag, setDrag] = useState<{ kind: 'cut' | 'line'; id: string; t: number } | null>(null)
  const [snap, setSnap] = useState(true)

  useEffect(() => {
    const el = wrap.current
    if (!el) return
    const ro = new ResizeObserver(() => setCw(el.clientWidth))
    ro.observe(el)
    setCw(el.clientWidth)
    return () => ro.disconnect()
  }, [])

  const dur = Math.max(duration, 1)
  const pps = Math.min(30000 / dur, ((cw - 4) / dur) * zoom)
  const W = Math.max(cw - 4, dur * pps)
  const waveH = 64

  useEffect(() => {
    const c = canvas.current
    if (!c) return
    const dpr = window.devicePixelRatio || 1
    c.width = Math.floor(W * dpr)
    c.height = waveH * dpr
    c.style.width = `${W}px`
    c.style.height = `${waveH}px`
    const g = c.getContext('2d')!
    g.scale(dpr, dpr)
    g.clearRect(0, 0, W, waveH)
    if (!data) return
    const css = getComputedStyle(document.documentElement)
    g.fillStyle = css.getPropertyValue('--wave').trim() || '#7c8aa5'
    const mid = waveH / 2
    const n = data.peaks.length
    for (let x = 0; x < W; x++) {
      const i0 = Math.floor((x / pps) * data.perSec)
      const i1 = Math.max(i0 + 1, Math.floor(((x + 1) / pps) * data.perSec))
      let m = 0
      for (let i = i0; i < i1 && i < n; i++) m = Math.max(m, data.peaks[i])
      const h = Math.max(1, m * (waveH - 6))
      g.fillRect(x, mid - h / 2, 1, h)
    }
    g.fillStyle = css.getPropertyValue('--beat').trim() || 'rgba(255,255,255,.15)'
    const down = new Set(data.downbeats.map((b) => b.toFixed(3)))
    for (const b of data.beats) {
      const x = b * pps
      const isDown = down.has(b.toFixed(3))
      g.fillRect(x, isDown ? 0 : waveH - 8, isDown ? 1.5 : 1, isDown ? waveH : 8)
    }
  }, [data, W, pps])

  // tự cuộn theo đầu phát
  useEffect(() => {
    const el = wrap.current
    if (!el || !pb.playing) return
    const x = pb.time * pps
    if (x < el.scrollLeft + 40 || x > el.scrollLeft + el.clientWidth - 60) el.scrollLeft = x - 80
  }, [pb.time, pb.playing, pps])

  const snapT = (t: number, alt: boolean) => {
    if (!snap || alt || !data?.beats.length) return t
    let best = t
    let bd = 10 / pps
    for (const b of data.beats) {
      const d = Math.abs(b - t)
      if (d < bd) {
        bd = d
        best = b
      }
    }
    return best
  }

  const startDrag = (e: React.MouseEvent, kind: 'cut' | 'line', id: string, t0: number) => {
    e.stopPropagation()
    e.preventDefault()
    const x0 = e.clientX
    let cur = t0
    setDrag({ kind, id, t: t0 })
    const move = (ev: MouseEvent) => {
      cur = snapT(Math.max(0, Math.min(dur, t0 + (ev.clientX - x0) / pps)), ev.altKey)
      setDrag({ kind, id, t: cur })
    }
    const up = () => {
      window.removeEventListener('mousemove', move)
      window.removeEventListener('mouseup', up)
      setDrag(null)
      if (Math.abs(cur - t0) < 0.001) return
      if (kind === 'cut') ctx.run(api.cut(ctx.pid, id, Math.round(cur * 1000) / 1000))
      else onLineDrag?.(id, Math.round(cur * 1000) / 1000)
    }
    window.addEventListener('mousemove', move)
    window.addEventListener('mouseup', up)
  }

  const seekFromEvent = (e: React.MouseEvent) => {
    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect()
    pb.seek((e.clientX - rect.left) / pps)
  }

  const lines: LyricLine[] = state.project.lyrics.lines.filter((l) => l.start !== null)
  const scenes = state.scenes
  const ticks = useMemo(() => {
    const step = dur > 180 ? 30 : dur > 60 ? 10 : 5
    const out = []
    for (let t = 0; t <= dur; t += step) out.push(t)
    return out
  }, [dur])

  return (
    <div className="timeline" style={height ? { height } : undefined}>
      <div className="tl-tools">
        <span className="muted small">{audio ? `${fmt(pb.time)} / ${fmt(dur)}${audio.tempo ? ` · ${audio.tempo} BPM` : ''}` : 'Chưa có nhạc — thời lượng theo dự kiến'}</span>
        <label className="small inline"><input type="checkbox" checked={snap} onChange={(e) => setSnap(e.target.checked)} /> Bắt vào phách (giữ Alt để tắt)</label>
        <label className="small inline">Thu phóng <input type="range" min={1} max={12} step={0.5} value={zoom} onChange={(e) => setZoom(+e.target.value)} /></label>
      </div>
      <div className="tl-scroll" ref={wrap}>
        <div className="tl-inner" style={{ width: W }}>
          <div className="tl-ruler" onMouseDown={seekFromEvent}>
            {ticks.map((t) => (
              <span key={t} style={{ left: t * pps }}>{fmt(t, false)}</span>
            ))}
          </div>
          <div className="tl-wave" onMouseDown={seekFromEvent}>
            {audio ? <canvas ref={canvas} /> : <div className="tl-noaudio">Chưa có nhạc</div>}
            {(audio?.voice?.regions ?? []).map((r, k) => (
              <div key={`v${k}`} className="tl-voice" style={{ left: r.start * pps, width: Math.max(2, (r.end - r.start) * pps) }} title={`Giọng hát ${fmt(r.start)}–${fmt(r.end)}`} />
            ))}
            {(audio?.voice?.sustains ?? []).map((r, k) => (
              <div key={`s${k}`} className="tl-sustain" style={{ left: r.start * pps, width: Math.max(2, (r.end - r.start) * pps) }} title={`Chữ ngân ${fmt(r.start)}–${fmt(r.end)}`} />
            ))}
          </div>
          <div className="tl-lyrics">
            {lines.map((l) => {
              const t = drag?.kind === 'line' && drag.id === l.id ? drag.t : l.start!
              const w = Math.max(8, ((l.end ?? l.start! + 2) - l.start!) * pps)
              return (
                <div
                  key={l.id}
                  className={`tl-line ${l.draft ? 'draft' : ''}`}
                  style={{ left: t * pps, width: w }}
                  title={`${fmt(l.start)} ${l.text}${l.draft ? ' (mốc nháp)' : ''}`}
                  onMouseDown={(e) => (mode === 'lyrics' && onLineDrag ? startDrag(e, 'line', l.id, l.start!) : pb.seek(l.start!))}
                >
                  {l.text}
                </div>
              )
            })}
          </div>
          {mode === 'scenes' && (
            <div className="tl-scenes">
              {scenes.map((s, i) => {
                const start = drag?.kind === 'cut' && i > 0 && scenes[i - 1].id === drag.id ? drag.t : s.start
                const end = drag?.kind === 'cut' && drag.id === s.id ? drag.t : s.end
                const st = sceneStatus(s, clipOn(ctx.settings))
                return (
                  <div
                    key={s.id}
                    className={`tl-scene st-${st.key} ${ctx.selected === s.id ? 'sel' : ''}`}
                    style={{ left: start * pps, width: Math.max(2, (end - start) * pps) }}
                    onMouseDown={() => ctx.select(s.id)}
                    title={`Cảnh ${s.number} · ${s.label} · ${fmt(s.start)}–${fmt(s.end)}${s.data.section === 'hat' ? ' · có lời' : s.data.section === 'dao' ? ' · nhạc dạo' : ''}`}
                  >
                    {s.current_image && <img src={s.current_image.thumb} alt="" draggable={false} />}
                    <span className="num">{s.number}{s.data.section === 'hat' ? ' ♪' : ''}</span>
                    <span className="lbl">{s.label}</span>
                  </div>
                )
              })}
              {scenes.slice(0, -1).map((s) => {
                const t = drag?.kind === 'cut' && drag.id === s.id ? drag.t : s.end
                return (
                  <div key={`h-${s.id}`} className={`tl-handle ${s.data.cut_locked ? 'locked' : ''}`} style={{ left: t * pps - 5 }}
                    onMouseDown={(e) => (s.data.cut_locked ? e.stopPropagation() : startDrag(e, 'cut', s.id, s.end))}
                    title={s.data.cut_locked ? 'Điểm cắt đã khóa (mở khóa ở khung cảnh bên phải)' : 'Kéo để dời điểm cắt'}>
                    {s.data.cut_locked && <span className="tl-lock">🔒</span>}
                    {drag?.id === s.id && <span className="tl-handle-time">{fmt(drag.t)}</span>}
                  </div>
                )
              })}
            </div>
          )}
          {(state.comments ?? []).filter((c) => c.t !== null && c.status === 'open').map((c) => (
            <div key={c.id} className="tl-comment" style={{ left: c.t! * pps - 6 }} title={`${c.username}: ${c.text}`} onMouseDown={(e) => { e.stopPropagation(); pb.seek(c.t!) }}>
              ✎
            </div>
          ))}
          <div className="tl-playhead" style={{ left: pb.time * pps }} />
        </div>
      </div>
    </div>
  )
}

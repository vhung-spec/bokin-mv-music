import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import Timeline from '../components/Timeline'
import { useProject } from '../project'
import { ERAS, GENRES, MV_TYPES, REGIONS, STYLES } from '../pages/Home'
import type { LyricLine } from '../types'
import { AutoField, fmt, parseTime, usePlayback } from '../util'

export default function StepSong() {
  const ctx = useProject()
  const pb = usePlayback()
  const p = ctx.state.project
  const b = p.brief
  const audioRef = useRef<HTMLInputElement>(null)
  const lrcRef = useRef<HTMLInputElement>(null)
  const [raw, setRaw] = useState(p.lyrics.raw || '')
  const [uploading, setUploading] = useState(false)
  const [tap, setTap] = useState<number | null>(null) // chỉ số câu đang chờ chạm
  const lines = p.lyrics.lines
  const setBrief = (k: string) => (v: string) => ctx.run(api.patchProject(ctx.pid, { brief: { [k]: v } }))

  const saveLines = (ls: LyricLine[]) => ctx.run(api.setLines(ctx.pid, ls))
  const setLineTime = (id: string, t: number | null) => saveLines(lines.map((l) => (l.id === id ? { ...l, start: t, draft: false } : l)))

  // chạm nhịp: phát nhạc, bấm phím Enter / T đúng lúc câu bắt đầu
  useEffect(() => {
    if (tap === null) return
    const k = (e: KeyboardEvent) => {
      if (e.code === 'Enter' || e.code === 'KeyT') {
        e.preventDefault()
        const l = lines[tap]
        if (!l) return
        const t = Math.round(pb.time * 1000) / 1000
        const next = lines.map((x, i) => (i === tap ? { ...x, start: t, draft: false } : x))
        saveLines(next)
        if (tap + 1 < lines.length) setTap(tap + 1)
        else {
          setTap(null)
          pb.pause()
        }
      } else if (e.code === 'Escape') setTap(null)
      else if (e.code === 'Space') {
        e.preventDefault()
        pb.toggle()
      }
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [tap, pb.time, lines])

  const upload = async (f: File) => {
    setUploading(true)
    await ctx.run(api.uploadAudio(ctx.pid, f), 'Đã tải nhạc, đọc thời lượng và nhịp xong')
    setUploading(false)
  }
  const drafts = lines.filter((l) => l.draft).length

  return (
    <div className="step-song">
      <section className="card">
        <h3>Thông tin bài hát & ý tưởng</h3>
        <div className="grid2">
          <label>Tên bài<AutoField value={b.title ?? ''} onSave={setBrief('title')} /></label>
          <label>Thể loại nhạc
            <select value={b.genre} onChange={(e) => setBrief('genre')(e.target.value)}>{GENRES.map((g) => <option key={g}>{g}</option>)}</select>
          </label>
        </div>
        <label>Ý tưởng<AutoField value={b.idea ?? ''} onSave={setBrief('idea')} multiline rows={2} /></label>
        <div className="grid3">
          <label>Loại MV<select value={b.mv_type} onChange={(e) => setBrief('mv_type')(e.target.value)}>{MV_TYPES.map((g) => <option key={g}>{g}</option>)}</select></label>
          <label>Vùng miền<select value={b.region} onChange={(e) => setBrief('region')(e.target.value)}>{REGIONS.map((g) => <option key={g}>{g}</option>)}</select></label>
          <label>Thời kỳ<select value={b.era} onChange={(e) => setBrief('era')(e.target.value)}>{ERAS.map((g) => <option key={g}>{g}</option>)}</select></label>
        </div>
        <div className="grid2">
          <label>Bối cảnh<AutoField value={b.setting ?? ''} onSave={setBrief('setting')} /></label>
          <label>Phong cách hình ảnh
            <select value={b.visual_style} onChange={(e) => setBrief('visual_style')(e.target.value)}>{[...new Set([b.visual_style ?? '', ...STYLES])].map((g) => <option key={g}>{g}</option>)}</select>
          </label>
        </div>
      </section>

      <section className="card">
        <h3>Nhạc</h3>
        <div
          className="dropzone"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault()
            const f = e.dataTransfer.files[0]
            if (f) upload(f)
          }}
        >
          {p.audio ? (
            <div>
              <b>{p.audio.filename}</b> · {fmt(p.audio.duration)} ({p.audio.duration.toFixed(3)}s) · {p.audio.codec} {p.audio.sample_rate} Hz
              {p.audio.tempo ? ` · khoảng ${p.audio.tempo} BPM` : ''}
            </div>
          ) : (
            <div className="muted">Chưa có nhạc. Kéo thả file WAV/MP3 vào đây — hoặc bỏ qua, bắt đầu từ ý tưởng rồi gắn thời gian sau.</div>
          )}
          <button onClick={() => audioRef.current?.click()} disabled={uploading}>{uploading ? 'Đang phân tích…' : p.audio ? 'Đổi file nhạc…' : 'Chọn file nhạc…'}</button>
          <input ref={audioRef} type="file" accept=".mp3,.wav,.m4a,.flac,audio/*" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        </div>
        {p.audio && (
          <>
            <div className="gen-row">
              <button className="primary" onClick={pb.toggle}>{pb.playing ? '❚❚ Dừng' : '▶ Phát'}</button>
              <span className="time">{fmt(pb.time)}</span>
            </div>
            <Timeline mode="lyrics" onLineDrag={(id, t) => setLineTime(id, t)} />
            <p className="muted small">Kéo câu hát trên timeline để chỉnh mốc. Vạch dài là phách mạnh, vạch ngắn là phách.</p>
          </>
        )}
      </section>

      <section className="card">
        <h3>Lời bài hát</h3>
        <div className="lyrics-grid">
          <div>
            <p className="muted small">Dán lời (giữ nguyên dấu) hoặc nhập file TXT/LRC. Dòng như <code>[Điệp khúc]</code> hoặc <code>ĐK:</code> được nhận làm nhãn đoạn.</p>
            <textarea rows={14} value={raw} onChange={(e) => setRaw(e.target.value)} placeholder={'[Phiên khúc]\nChiều quê mẹ đứng bên hiên vắng\n...'} />
            <div className="gen-row">
              <button className="primary" onClick={() => ctx.run(api.setLyrics(ctx.pid, raw), 'Đã cập nhật lời')}>Áp dụng lời</button>
              <button onClick={() => lrcRef.current?.click()}>Nhập TXT/LRC…</button>
              <input ref={lrcRef} type="file" accept=".txt,.lrc,text/plain" hidden onChange={async (e) => {
                const f = e.target.files?.[0]
                if (!f) return
                const st = await ctx.run(api.lyricsFile(ctx.pid, f), 'Đã nhập lời')
                if (st) setRaw(st.project.lyrics.raw)
              }} />
              {lines.length > 0 && <a className="btn ghost" href={`/api/projects/${ctx.pid}/lyrics.lrc`}>Tải LRC</a>}
            </div>
          </div>
          <div>
            {lines.length > 0 && p.audio && (
              <div className="notice">
                {drafts > 0 ? <b className="warn">{drafts} câu đang dùng mốc gợi ý (bản nháp) — hãy chỉnh bằng tai.</b> : <b className="ok">Mọi câu đã có mốc chính thức.</b>}
                <div className="gen-row">
                  <button onClick={() => { setTap(0); pb.seek(Math.max(0, (lines[0].start ?? 1) - 3)); pb.play() }}>Chạm nhịp từ câu đầu</button>
                  <button onClick={() => ctx.run(api.redraft(ctx.pid, pb.time), 'Đã gợi ý lại mốc nháp')} title="Nghe tới chỗ bắt đầu hát rồi bấm">Câu đầu bắt đầu tại đầu phát ({fmt(pb.time)})</button>
                </div>
                {tap !== null && (
                  <div className="tap-hint">
                    Đang chạm nhịp: bấm <kbd>Enter</kbd> hoặc <kbd>T</kbd> đúng lúc câu <b>“{lines[tap]?.text}”</b> bắt đầu. <kbd>Space</kbd> dừng/phát, <kbd>Esc</kbd> thoát.
                  </div>
                )}
              </div>
            )}
            <table className="table lyrics-table">
              <thead><tr><th>Mốc</th><th>Lời</th><th>Đoạn</th><th></th></tr></thead>
              <tbody>
                {lines.map((l, i) => (
                  <tr key={l.id} className={`${l.draft ? 'draft' : ''} ${tap === i ? 'tapping' : ''}`}>
                    <td>
                      <TimeInput value={l.start} onSave={(t) => setLineTime(l.id, t)} />
                      {l.draft && <span className="tag amber">nháp</span>}
                    </td>
                    <td onClick={() => l.start !== null && pb.seek(l.start)} className="clickable">{l.text}</td>
                    <td className="small muted">{l.section}</td>
                    <td>
                      <button className="small ghost" title="Đặt mốc = đầu phát" onClick={() => setLineTime(l.id, Math.round(pb.time * 1000) / 1000)}>⤓ {fmt(pb.time)}</button>
                      <button className="small ghost" onClick={() => setTap(i)}>chạm từ đây</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>
      <div className="row-end">
        <a className="btn primary big" href={`#/p/${ctx.pid}/cach-ke`}>Tiếp: Chọn cách kể →</a>
      </div>
    </div>
  )
}

function TimeInput({ value, onSave }: { value: number | null; onSave: (t: number | null) => void }) {
  const [v, setV] = useState(value === null ? '' : fmt(value))
  useEffect(() => setV(value === null ? '' : fmt(value)), [value])
  return (
    <input
      className="time-input"
      value={v}
      onChange={(e) => setV(e.target.value)}
      onBlur={() => {
        const t = parseTime(v)
        if (t !== value) onSave(t)
      }}
      onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
    />
  )
}

import { useEffect, useRef, useState } from 'react'
import { api, newKey } from '../api'
import Timeline from '../components/Timeline'
import SingerPanel from '../components/SingerPanel'
import { clipOn, useProject } from '../project'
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
  const [wtap, setWtap] = useState<{ line: number; word: number; times: number[] } | null>(null) // chạm nhịp từng chữ
  const vocalRef = useRef<HTMLInputElement>(null)
  const clip = clipOn(ctx.settings)  // 1.5: tắt = không hát nhép -> ẩn công cụ stem giọng
  // dự án cũ "Một ca sĩ hát nhép" hiện là "Một ca sĩ" (dữ liệu không đổi cho tới khi người dựng chọn lại)
  const mvType = !clip && b.mv_type === 'Một ca sĩ hát nhép' ? 'Một ca sĩ' : b.mv_type
  const st = (p.settings || {}) as any
  const factor = st.tempo_factor ?? 1
  const setBeat = (patch: object) => ctx.run(api.patchProject(ctx.pid, { settings: patch }), 'Đã chỉnh nhịp')


  const lines = p.lyrics.lines
  const setBrief = (k: string) => (v: string) => ctx.run(api.patchProject(ctx.pid, { brief: { [k]: v } }))

  const saveLines = (ls: LyricLine[]) => ctx.run(api.setLines(ctx.pid, ls))
  const setLineTime = (id: string, t: number | null) => saveLines(lines.map((l) => (l.id === id ? { ...l, start: t, draft: false } : l)))

  // chạm nhịp từng chữ cho karaoke: Enter/T đúng lúc mỗi chữ bắt đầu
  useEffect(() => {
    if (!wtap) return
    const l = lines[wtap.line]
    const words = (l?.text ?? '').split(/\s+/).filter(Boolean)
    const k = (e: KeyboardEvent) => {
      if (e.code === 'Enter' || e.code === 'KeyT') {
        e.preventDefault()
        const times = [...wtap.times, Math.round(pb.time * 1000) / 1000]
        if (times.length >= words.length) {
          const next = lines.map((x, i) => (i === wtap.line ? { ...x, start: times[0], draft: false, words_manual: true,
            words: words.map((w, j) => ({ w, t: times[j] })) } : x))
          saveLines(next)
          setWtap(null)
          pb.pause()
        } else setWtap({ ...wtap, word: times.length, times })
      } else if (e.code === 'Escape') setWtap(null)
      else if (e.code === 'Space') {
        e.preventDefault()
        pb.toggle()
      }
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [wtap, pb.time, lines])
  const startWordTap = (i: number) => {
    setTap(null)
    setWtap({ line: i, word: 0, times: [] })
    pb.seek(Math.max(0, (lines[i].start ?? 1) - 1.5))
    pb.play()
  }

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
          <label>Loại MV<select value={mvType} onChange={(e) => setBrief('mv_type')(e.target.value)}>{[...MV_TYPES, ...(mvType && !MV_TYPES.includes(mvType) ? [mvType] : [])].map((g) => <option key={g}>{g}</option>)}</select></label>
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
              {p.audio.tempo ? ` · khoảng ${Math.round(p.audio.tempo * factor * 10) / 10} BPM` : ''}
              {p.audio.vocal_filename && <> · giọng hát tách: <b>{p.audio.vocal_filename}</b></>}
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
            <div className="tool-groups">
              <details className="tool-group" open={factor !== 1 || st.downbeat_anchor != null}>
                <summary>♩ Chỉnh nhịp {factor !== 1 || st.downbeat_anchor != null ? <span className="tag">đã chỉnh</span> : null}</summary>
                <div className="gen-row">
                  <button className="small" onClick={() => setBeat({ tempo_factor: Math.min(2, factor * 2) })} disabled={factor >= 2} title="Máy nhận nhịp chậm gấp đôi thực tế">Nhịp ×2</button>
                  <button className="small" onClick={() => setBeat({ tempo_factor: Math.max(0.5, factor / 2) })} disabled={factor <= 0.5} title="Máy nhận nhịp nhanh gấp đôi thực tế">Nhịp ÷2</button>
                  <button className="small" onClick={() => setBeat({ downbeat_anchor: Math.round(pb.time * 1000) / 1000 })} title="Nghe tới phách mạnh (đầu ô nhịp) rồi bấm">Phách mạnh tại đầu phát</button>
                  {(factor !== 1 || st.downbeat_anchor != null) && <button className="small ghost" onClick={() => setBeat({ tempo_factor: 1, downbeat_anchor: null })}>Bỏ chỉnh nhịp</button>}
                </div>
              </details>
              {clip && <details className="tool-group" open={!!p.audio.vocal_filename && !p.audio.vocal_check?.ok}>
                <summary>🎤 Căn stem giọng {p.audio.vocal_filename ? (p.audio.vocal_check?.ok ? <span className="tag green">khớp</span> : <span className="tag amber">cần kiểm tra</span>) : <span className="muted small">chưa có</span>}</summary>
                <div className="gen-row">
                  <button className="small" onClick={() => vocalRef.current?.click()} title="Stem giọng chính của CHÍNH bản thu này (cùng độ dài, cùng mốc). App kiểm tra khớp trước khi dùng điều khiển môi.">{p.audio.vocal_filename ? 'Đổi stem giọng…' : 'Tải stem giọng chính…'}</button>
                  {p.audio.vocal_filename && <button className="small" onClick={() => ctx.run(api.vocalCheck(ctx.pid), 'Đã kiểm tra stem')}>Kiểm tra stem khớp bản phối</button>}
                  {p.audio.vocal_check && !p.audio.vocal_check.ok && <button className="small" onClick={() => ctx.run(api.vocalFix(ctx.pid), 'Đã căn stem theo bản phối')}>Căn stem tự động (dịch {p.audio.vocal_check.offset_ms.toFixed(0)} ms)</button>}
                  {p.audio.vocal_check && <span className={`small ${p.audio.vocal_check.ok ? 'ok' : 'warn'}`}>{p.audio.vocal_check.message}</span>}
                </div>
              </details>}
              <details className="tool-group">
                <summary>Aa Căn từng chữ <span className="muted small">{clip ? '(karaoke, hát nhép)' : '(karaoke)'}</span></summary>
                <div className="gen-row">
                  {lines.length > 0 && <button className="small" onClick={() => startWordTap(0)} title="Chạm Enter đúng lúc từng chữ bắt đầu">Chạm nhịp từng chữ từ câu đầu</button>}
                  {lines.length > 0 && (
                    <button className="small ghost" title="Dùng ElevenLabs căn lời tới từng chữ (tính phí, cần quyền trên khóa API)"
                      onClick={() => confirm('Căn lời tự động bằng ElevenLabs sẽ tính phí theo thời lượng bài. Tiếp tục?') && ctx.run(api.alignLyrics(ctx.pid, newKey()), 'Đang căn lời tự động…')}>
                      Căn từng chữ tự động (ElevenLabs, tính phí)
                    </button>
                  )}
                  <span className="muted small">Mỗi câu cũng có nút "từng chữ" trong bảng lời.</span>
                </div>
              </details>
              {clip && <input ref={vocalRef} type="file" accept="audio/*" hidden onChange={(e) => e.target.files?.[0] && ctx.run(api.uploadVocal(ctx.pid, e.target.files[0]), 'Đã thêm giọng hát tách')} />}
            </div>
            <Timeline mode="lyrics" onLineDrag={(id, t) => setLineTime(id, t)} />
            <p className="muted small">Kéo câu hát trên timeline để chỉnh mốc. Vạch dài là phách mạnh, vạch ngắn là phách.</p>
          </>
        )}
      </section>

      <SingerPanel />

      {lines.length > 0 && p.audio && <LinesToCheck onTap={(i) => setTap(i)} onWords={startWordTap} />}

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
                    <td onClick={() => l.start !== null && pb.seek(l.start)} className="clickable">
                      {l.text}
                      {l.words && l.words.length > 0 && (
                        <div className="words" title={l.words_manual ? 'Mốc chữ đã chỉnh' : 'Mốc chữ nháp (chia theo âm tiết)'}>
                          {l.words.map((w, j) => (
                            <span key={j} className={wtap?.line === i && wtap.word === j ? 'cur' : ''}>{w.w} {l.words_manual ? w.t.toFixed(2) : ''}</span>
                          ))}
                        </div>
                      )}
                      {wtap?.line === i && <div className="tap-hint small">Bấm <kbd>Enter</kbd> đúng lúc chữ <b>“{(l.text.split(/\s+/).filter(Boolean))[wtap.word]}”</b> bắt đầu · <kbd>Esc</kbd> thoát</div>}
                    </td>
                    <td className="small muted">{l.section}</td>
                    <td>
                      <button className="small ghost" title="Đặt mốc = đầu phát" onClick={() => setLineTime(l.id, Math.round(pb.time * 1000) / 1000)}>⤓ {fmt(pb.time)}</button>
                      <button className="small ghost" onClick={() => setTap(i)}>chạm từ đây</button>
                      <button className="small ghost" onClick={() => startWordTap(i)} title="Chạm nhịp từng chữ cho karaoke">từng chữ</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>
      <div className="row-end">
        <a className="btn primary big" href={`#/p/${ctx.pid}/kich-ban/cach-ke`}>Tiếp: Kịch bản & phân cảnh →</a>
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

/** Câu hát còn cần kiểm tra bằng tai: mốc nháp, thiếu mốc, mốc lệch thứ tự, không trùng giọng hát, quá ngắn / dài, chưa căn từng chữ. */
function LinesToCheck({ onTap, onWords }: { onTap: (i: number) => void; onWords: (i: number) => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const p = ctx.state.project
  const lines = p.lyrics.lines
  const voice = p.audio?.voice
  const karaoke = !!((p.settings as any)?.karaoke?.enabled)
  const near = (t: number) => !voice || voice.regions.some((r) => t >= r.start - 0.35 && t <= r.end + 0.35)
  const rows: { i: number; why: string[] }[] = []
  lines.forEach((l, i) => {
    const why: string[] = []
    if (l.start === null) why.push('chưa có mốc')
    else {
      if (l.draft) why.push('mốc nháp')
      const prev = lines.slice(0, i).reverse().find((x) => x.start !== null)
      if (prev && prev.start !== null && l.start <= prev.start) why.push('mốc trước câu trên')
      if (voice && !near(l.start)) why.push('mốc không trùng giọng hát')
      const len = (l.end ?? l.start) - l.start
      if (l.end !== null && len < 0.6) why.push(`quá ngắn (${len.toFixed(1)}s)`)
      if (l.end !== null && len > 15) why.push(`quá dài (${len.toFixed(0)}s)`)
      if ((l as any).late) why.push('ca sĩ vào chậm hơn mốc lời')
      if (karaoke && !l.words_manual) why.push('chưa căn từng chữ')
    }
    if (why.length) rows.push({ i, why })
  })
  return (
    <section className="card lines-check">
      <h3>Câu hát cần kiểm tra {rows.length ? <span className="tag amber">{rows.length}</span> : <span className="tag green">0</span>}</h3>
      {rows.length === 0 && <p className="ok small">✓ Mọi câu đã có mốc chính thức, đúng thứ tự{voice ? ' và trùng giọng hát' : ''}.</p>}
      <table className="table small">
        <tbody>
          {rows.slice(0, 40).map(({ i, why }) => {
            const l = lines[i]
            return (
              <tr key={l.id}>
                <td>{fmt(l.start)}</td>
                <td>{l.text}</td>
                <td className="warn">{why.join(' · ')}</td>
                <td>
                  <button className="small ghost" disabled={l.start === null} onClick={() => { pb.seek(Math.max(0, (l.start ?? 0) - 1)); pb.play() }}>▶ Nghe</button>
                  <button className="small ghost" onClick={() => onTap(i)}>chạm từ đây</button>
                  {karaoke && <button className="small ghost" onClick={() => onWords(i)}>từng chữ</button>}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </section>
  )
}

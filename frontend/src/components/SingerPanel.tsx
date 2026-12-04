import { useRef } from 'react'
import { api } from '../api'
import { clipOn, useProject } from '../project'
import type { SingerInfo } from '../types'
import { fmt } from '../util'
import LookPanel from './LookPanel'

const SINGER_TYPE = 'Một ca sĩ hát nhép'
const SINGER_TYPES = [SINGER_TYPE, 'Một ca sĩ']  // 1.5: app không hát nhép -> "Một ca sĩ"; tên cũ vẫn nhận

/** Bước 1 — chế độ dựng, ca sĩ chính (khóa cấp dự án), stem giọng chính và phân tích giọng hát thật. */
export default function SingerPanel() {
  const ctx = useProject()
  const p = ctx.state.project
  const st = (p.settings || {}) as Record<string, any>
  const lip = clipOn(ctx.settings)
  const mode: 'singer' | 'story' = st.mode ?? (SINGER_TYPES.includes(p.brief.mv_type ?? '') ? 'singer' : 'story')
  const singer: SingerInfo = { name: '', locked: false, master_ref_id: null, ...(st.singer || {}) }
  const refs = ctx.state.refs.filter((r) => r.entity_key === 'ca_si')
  const fileRef = useRef<HTMLInputElement>(null)
  const a = p.audio
  const chk = a?.vocal_check
  const voice = a?.voice
  const setMode = (m: string) =>
    ctx.run(api.patchProject(ctx.pid, { settings: { mode: m }, brief: { mv_type: m === 'singer' ? (lip ? SINGER_TYPE : 'Một ca sĩ') : 'Kể chuyện' } }))

  return (
    <section className="card singer-panel">
      <h3>Cách dựng</h3>
      <div className="seg">
        <button className={mode === 'singer' ? 'on' : ''} onClick={() => setMode('singer')}>{lip ? 'Một ca sĩ hát nhép' : 'Một ca sĩ'} (mặc định)</button>
        <button className={mode === 'story' ? 'on' : ''} onClick={() => setMode('story')}>Kể chuyện</button>
      </div>
      {mode === 'story' && <p className="muted small">Chế độ kể chuyện: nhân vật theo hồ sơ hình ảnh ở bước 2{lip ? ', không bắt buộc hát nhép' : ''}.</p>}

      {mode === 'singer' && (
        <>
          <h4>1. Ca sĩ chính {singer.locked ? <span className="tag ok">🔒 đã khóa</span> : <span className="tag amber">chưa khóa</span>}</h4>
          <p className="muted small">
            Ảnh ca sĩ dùng cho MỌI cảnh (cùng gương mặt). Được đổi góc máy, cỡ cảnh, bối cảnh giữa các cảnh{lip ? '; đoạn có lời ưu tiên thấy rõ miệng' : '; đoạn có lời là cảnh ca sĩ biểu diễn'}.
          </p>
          <div className="singer-refs">
            {refs.map((r) => (
              <div key={r.id} className={`singer-ref ${singer.master_ref_id === r.id ? 'master' : ''}`}>
                <img src={r.url} alt="" />
                {!singer.locked && (
                  <div className="row-between small">
                    <button className="ghost small" onClick={() => ctx.run(api.setSinger(ctx.pid, { master_ref_id: r.id }))}>{singer.master_ref_id === r.id ? '★ Ảnh chủ' : 'Chọn làm ảnh chủ'}</button>
                    <button className="ghost small danger" onClick={() => ctx.run(api.delRef(ctx.pid, r.id))}>Xóa</button>
                  </div>
                )}
                {singer.locked && singer.master_ref_id === r.id && <div className="small">★ Ảnh chủ</div>}
              </div>
            ))}
            {!singer.locked && (
              <button className="singer-add" onClick={() => fileRef.current?.click()}>+ Thêm ảnh ca sĩ<br /><span className="muted small">chính diện, rõ mặt; thêm góc nghiêng nếu có</span></button>
            )}
            <input ref={fileRef} type="file" accept="image/*" multiple hidden onChange={async (e) => {
              for (const f of Array.from(e.target.files ?? [])) await ctx.run(api.addRef(ctx.pid, f, 'character', 'ca_si', singer.name || 'Ca sĩ'))
              e.target.value = ''
            }} />
          </div>
          <div className="gen-row">
            <label className="inline">Tên ca sĩ <input defaultValue={singer.name} disabled={singer.locked} onBlur={(e) => e.target.value !== singer.name && ctx.run(api.setSinger(ctx.pid, { name: e.target.value }))} /></label>
            {singer.locked
              ? <button onClick={() => confirm('Mở khóa ca sĩ? Ảnh đã tạo vẫn giữ, nhưng ảnh mới có thể khác mặt nếu đổi ảnh tham chiếu.') && ctx.run(api.setSinger(ctx.pid, { locked: false }))}>Mở khóa</button>
              : <button className="primary" disabled={!refs.length} onClick={() => ctx.run(api.setSinger(ctx.pid, { locked: true }), 'Đã khóa ca sĩ cho cả dự án')}>Khóa ảnh ca sĩ</button>}
          </div>

          {refs.length > 0 && <LookPanel singer={singer} />}

          <h4>{lip ? '2. Giọng hát điều khiển môi' : '2. Giọng hát thật (căn mốc câu)'}</h4>
          {!a && <p className="muted small">Tải bản thu ở mục Nhạc trước.</p>}
          {a && (
            <>
              {lip && <><p className="small">
                Bản phối cuối là đồng hồ của cả bài.{' '}
                {a.vocal_filename
                  ? <>Stem giọng chính: <b>{a.vocal_filename}</b>{' '}
                    {chk ? (chk.ok ? <span className="ok">✓ khớp bản phối (lệch {chk.offset_ms.toFixed(0)} ms, độ dài chênh {chk.duration_diff.toFixed(2)} s)</span>
                      : <span className="warn">✗ {chk.message}</span>) : <span className="warn">chưa kiểm tra</span>}</>
                  : <span className="muted">Chưa có stem giọng chính — sẽ dùng bản phối, cho nghe duyệt kỹ từng câu.</span>}
              </p>
              <div className="gen-row">
                <span className="muted small">Tải / kiểm tra / căn stem: mục Nhạc → <b>Căn stem giọng</b>.</span>
                <span className="small">Môi sẽ bám theo: <b>{a.vocal_filename && chk?.ok ? 'stem giọng chính' : 'bản phối'}</b></span>
              </div></>}
              {!lip && <p className="muted small">Phân tích chỗ ca sĩ thực sự hát / nghỉ để mốc câu (và mốc cắt cảnh) rơi đúng lúc vào giọng, kể cả khi vào chậm hơn nhịp.</p>}
              <div className="gen-row">
                <button className="primary" onClick={() => ctx.run(api.analyzeVoice(ctx.pid), 'Đã phân tích giọng hát')}>Phân tích giọng hát thật</button>
                <button disabled={!voice || !p.lyrics.lines.length} onClick={() => ctx.run(api.snapVoice(ctx.pid), 'Đã khớp câu theo giọng thật')}
                  title="Mốc câu theo lúc ca sĩ thực sự mở miệng / dứt giọng (kể cả vào chậm hơn nhịp). Mốc LRC gốc vẫn được giữ.">Khớp câu theo giọng thật</button>
              </div>
              {voice && (
                <div className="small voice-summary">
                  Nguồn: {voice.source === 'stem' ? 'stem giọng chính' : 'bản phối (độ tin cậy thấp)'} · {voice.regions.length} đoạn có giọng
                  {voice.intro_end != null && <> · nhạc dạo đầu tới {fmt(voice.intro_end)}</>}
                  {' · '}{voice.pauses.length} khoảng nghỉ · {voice.sustains.length} chữ ngân · {voice.fast.length} đoạn hát nhanh
                  {voice.sustains.length > 0 && <div className="muted">Chữ ngân: {voice.sustains.map((x) => `${fmt(x.start, false)}–${fmt(x.end, false)}`).join(', ')}</div>}
                  {voice.fast.length > 0 && <div className="muted">Hát nhanh: {voice.fast.map((x) => `${fmt(x.start, false)} (${x.rate.toFixed(1)} âm/giây)`).join(', ')}</div>}
                </div>
              )}
              {p.lyrics.lines.some((l: any) => l.late) && (
                <p className="warn small">Có câu ca sĩ vào chậm hơn mốc lời: {p.lyrics.lines.filter((l: any) => l.late).map((l: any) => `"${l.text.slice(0, 24)}…"`).join(', ')} — mốc đã theo giọng thật.</p>
              )}
            </>
          )}
        </>
      )}
    </section>
  )
}

import { useEffect, useRef, useState } from 'react'
import { api, newKey } from '../api'
import { useAuth } from '../auth'
import Player from '../components/Player'
import SceneStrip from '../components/SceneStrip'
import Timeline from '../components/Timeline'
import ViewToggle, { useView } from '../components/ViewToggle'
import { clipOn, sceneAt, sceneStatus, useProject } from '../project'
import type { Comment, ImageVersion, Scene } from '../types'
import { Modal, fmt, timeAgo, usePlayback, useToast } from '../util'
import { ImageToolbar } from './Editor'
import { CutTools } from './Inspector'
import SceneIdea from './SceneIdea'
import SceneImages from './SceneImages'

export const FIX_TAGS: [string, string][] = [
  ['trang_phuc', 'Sai trang phục'], ['lap_goc', 'Lặp góc máy'], ['diem_cat', 'Điểm cắt chưa đẹp'],
  ['khau_hinh', 'Khẩu hình chưa khớp'], ['nhan_vat', 'Sai mặt / nhân vật'], ['anh', 'Ảnh chưa đạt'], ['khac', 'Khác'],
]
export const tagText = (t?: string | null) => FIX_TAGS.find((x) => x[0] === t)?.[1] ?? ''

export const STATE_TEXT: Record<string, string> = {
  chua_duyet: 'Chưa duyệt toàn bài',
  da_duyet: 'Đã duyệt toàn bài',
  da_duyet_co_thay_doi: 'Đã duyệt — có cảnh đổi sau đó',
  can_sua: 'Đã nghe — còn cần sửa',
}

type Tab = 'canh' | 'ghi-chu' | 'thay-doi' | 'sua'

/** Khu vực 3 — Ảnh & duyệt toàn bài: trình phát lớn, duyệt từng cảnh, nghe cả bài, "Cần sửa" theo mốc phát, chốt duyệt. */
export default function ReviewArea({ sub }: { sub: string }) {
  const ctx = useProject()
  const pb = usePlayback()
  const auth = useAuth()
  const scenes = ctx.state.scenes
  const [tab, setTab] = useState<Tab>(sub === 'ghi-chu' || sub === 'thay-doi' ? sub : 'canh')
  useEffect(() => {
    if (sub === 'ghi-chu' || sub === 'thay-doi') setTab(sub)
  }, [sub])
  const [view, setView] = useView(ctx.pid, 'duyet', 'bang')
  const [cand, setCand] = useState<Record<string, string>>({}) // cảnh -> phiên bản ảnh đang xem thử
  const [fixing, setFixing] = useState<Comment | null>(null)
  const [compare, setCompare] = useState(false)
  const [decide, setDecide] = useState(false)
  const [fixAt, setFixAt] = useState<{ t: number; sid: string | null } | null>(null)
  const heard = useRef<Set<number>>(new Set())
  const [, tick] = useState(0)

  const pick = (s: Scene): ImageVersion | null => (cand[s.id] ? s.images.find((i) => i.id === cand[s.id]) ?? null : null)

  useEffect(() => {
    if (!ctx.selected && scenes.length) ctx.select(scenes[0].id, false)
  }, [scenes.length])
  useEffect(() => {
    if (sub === 'ca-bai' && ctx.state.project.audio) wholeSong()
  }, [])

  // nghe đến đâu, cảnh bên phải theo đến đó; ghi lại giây đã nghe cho quyết định duyệt
  useEffect(() => {
    if (!pb.playing) return
    heard.current.add(Math.floor(pb.time))
    const s = sceneAt(scenes, pb.time)
    if (s && s.id !== ctx.selected) ctx.select(s.id, false)
    if (Math.floor(pb.time) % 5 === 0) tick((x) => x + 1)
  }, [pb.time, pb.playing])

  const markFix = () => {
    const t = Math.round(pb.time * 100) / 100
    setFixAt({ t, sid: sceneAt(scenes, t)?.id ?? ctx.selected })
  }
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      if (e.code === 'Space') {
        e.preventDefault()
        pb.toggle()
      } else if (e.code === 'KeyC' && !e.ctrlKey && !e.metaKey) {
        e.preventDefault()
        markFix()
      }
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [pb, scenes, ctx.selected])

  function wholeSong() {
    pb.setLoop(null)
    pb.seek(0)
    pb.play()
  }

  const rv = ctx.state.review
  const fixes = (ctx.state.comments ?? []).filter((c) => c.status === 'open' && c.kind === 'fix')
  const changedN = Object.keys(rv?.scenes ?? {}).length + (rv?.removed.length ?? 0)
  const approved = scenes.filter((s) => s.approved_image_id).length
  const allApproved = scenes.length > 0 && approved === scenes.length
  const dur = ctx.duration || 1
  const heardPct = Math.min(100, Math.round((heard.current.size / dur) * 100))
  const noImg = scenes.filter((s) => !s.images.length).length

  if (!scenes.length) {
    return (
      <div className="empty-state">
        <h3>Chưa có cảnh</h3>
        <p className="muted">Chia cảnh ở khu vực 2 trước. <a href={`#/p/${ctx.pid}/kich-ban/canh`}>Mở Kịch bản & phân cảnh →</a></p>
      </div>
    )
  }

  return (
    <div className={`editor review-area view-${view}`}>
      <div className="ed-toolbar">
        <button className={pb.playing ? '' : allApproved && !fixes.length ? '' : 'primary'} onClick={() => (pb.playing ? pb.pause() : wholeSong())}
          title="Phát từ đầu đến cuối bằng ảnh tĩnh; khung bên phải đi theo cảnh đang phát">
          {pb.playing ? '❚❚ Dừng' : '▶ Xem cả bài'}
        </button>
        <button className="fix-btn" onClick={markFix} title="Ghi chú cần sửa đúng cảnh và mốc đang phát (phím C)">⚑ Cần sửa <kbd>C</kbd></button>
        <span className={`rv-state st-${rv?.state ?? 'chua_duyet'}`} title={rv?.last ? `Lần gần nhất: ${rv.last.by ?? ''}, ${new Date(rv.last.at).toLocaleString('vi-VN')}` : ''}>
          {STATE_TEXT[rv?.state ?? 'chua_duyet']}{rv?.state === 'da_duyet_co_thay_doi' ? ` (${changedN})` : ''}
        </span>
        <span className="small muted">Ảnh duyệt {approved}/{scenes.length} · đã nghe {heardPct}%</span>
        <button className={allApproved && !fixes.length ? 'primary' : ''} onClick={() => setDecide(true)}>Chốt duyệt toàn bài…</button>
        <span className="grow" />
        {auth.canEdit && (
          <details className="tool-group inline-group" open={noImg > 0}>
            <summary>Tạo ảnh{noImg ? ` (${noImg} cảnh chưa có)` : ''}</summary>
            <div className="gen-row"><ImageToolbar /></div>
          </details>
        )}
        <button onClick={() => ctx.run(api.exportJob(ctx.pid, 'draft', newKey()), 'Đang xuất MP4 nháp…')} title="MP4 720p bằng ảnh tĩnh để gửi người duyệt">Xuất nháp 720p</button>
      </div>
      <div className="ed-main">
        <div className="ed-left">
          <Player preferClips={false} pick={pick} zoomable />
        </div>
        <div className="ed-right">
          <div className="inspector review-panel">
            {fixing && <FixingBanner c={fixing} onDone={() => setFixing(null)} />}
            <div className="tabs">
              <button className={tab === 'canh' ? 'on' : ''} onClick={() => setTab('canh')}>Duyệt cảnh</button>
              <button className={tab === 'ghi-chu' ? 'on' : ''} onClick={() => setTab('ghi-chu')}>Cần sửa ({fixes.length})</button>
              <button className={tab === 'thay-doi' ? 'on' : ''} onClick={() => setTab('thay-doi')}>Đổi sau duyệt ({changedN})</button>
              {auth.canEdit && <button className={tab === 'sua' ? 'on' : ''} onClick={() => setTab('sua')}>Sửa cảnh</button>}
            </div>
            <div className="tab-body">
              {tab === 'canh' && <SceneReview cand={cand} setCand={setCand} onCompare={() => setCompare(true)} onFix={markFix} onEdit={() => setTab('sua')} />}
              {tab === 'ghi-chu' && <FixList onEdit={(c) => { setFixing(c); setTab('sua') }} />}
              {tab === 'thay-doi' && <ChangedList />}
              {tab === 'sua' && ctx.scene && (
                <div>
                  <CutTools open={fixing?.tag === 'diem_cat'} />
                  <SceneImages scene={ctx.scene} />
                  <details className="tool-group">
                    <summary>Ý tưởng & mô tả cảnh</summary>
                    <SceneIdea scene={ctx.scene} />
                  </details>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
      <div className="ed-bottom">
        <div className="ed-bottom-head"><ViewToggle view={view} setView={setView} /></div>
        {view === 'timeline' && <Timeline mode="scenes" />}
        <SceneStrip mode="anh" checked={[]} setChecked={() => {}} board={view === 'bang'} pick={pick} />
      </div>
      {fixAt && <FixPopover at={fixAt} onClose={() => setFixAt(null)} />}
      {compare && ctx.scene && <CompareModal scene={ctx.scene} cand={pick(ctx.scene)} onClose={() => setCompare(false)} />}
      {decide && <DecisionModal heard={heard.current.size} onClose={() => setDecide(false)} />}
    </div>
  )
}

/** Bên phải: lời hát, các phiên bản ảnh, một nút chính "Duyệt ảnh & sang cảnh sau". */
function SceneReview({ cand, setCand, onCompare, onFix, onEdit }: {
  cand: Record<string, string>; setCand: (x: Record<string, string>) => void; onCompare: () => void; onFix: () => void; onEdit: () => void
}) {
  const ctx = useProject()
  const pb = usePlayback()
  const auth = useAuth()
  const toast = useToast()
  const s = ctx.scene
  if (!s) return <p className="muted">Chọn một cảnh.</p>
  const scenes = ctx.state.scenes
  const idx = scenes.findIndex((x) => x.id === s.id)
  const shown = (cand[s.id] && s.images.find((i) => i.id === cand[s.id])) || s.current_image
  const reasons = ctx.state.review?.scenes[s.id] ?? []
  const notes = (ctx.state.comments ?? []).filter((c) => c.status === 'open' && c.kind === 'fix' && c.scene_id === s.id)
  const st = sceneStatus(s, clipOn(ctx.settings))
  const next = () => {
    const n = scenes[idx + 1]
    if (n) ctx.select(n.id)
    else toast('Đã tới cảnh cuối — nghe cả bài rồi bấm "Chốt duyệt toàn bài"', 'ok')
  }
  const approveAndNext = async () => {
    if (!shown) return
    if (shown.id !== s.approved_image_id) {
      if (s.image_locked && s.approved_image_id) {
        const cur = s.images.find((i) => i.id === s.approved_image_id)
        if (!confirm(`Cảnh ${s.number} đang khóa ảnh v${cur?.version}. Đổi sang v${shown.version}?`)) return
        await ctx.run(api.unlock(ctx.pid, s.id))
      }
      const r = await ctx.run(api.approveImage(ctx.pid, s.id, shown.id, s.approved_image_id ?? ''))
      if (!r) return
      setCand({ ...cand, [s.id]: '' })
    }
    next()
  }
  const versions = [...s.images].sort((a, b) => a.version - b.version)
  return (
    <div className="scene-review">
      <div className="row-between">
        <h2>Cảnh {s.number} <span className="muted small">{fmt(s.start)}–{fmt(s.end)} · {s.duration.toFixed(1)}s · {s.data.section === 'dao' ? 'nhạc dạo' : 'có lời'}</span></h2>
        <span className={`small st-text st-${st.key}`}>{st.text}</span>
      </div>
      {s.data.desc?.action && <div className="small muted">{s.data.desc.action}</div>}
      <div className="lyric-box big">
        {s.lyrics.length ? s.lyrics.map((l) => (
          <div key={l.id} className={`lyric ${pb.time >= (l.start ?? 1e9) && pb.time < (l.end ?? (l.start ?? 0) + 4) ? 'now' : ''}`} onClick={() => l.start !== null && pb.seek(l.start)}>
            <span className="muted small">{fmt(l.start)}</span> {l.text}
          </div>
        )) : <div className="muted small">Đoạn không lời</div>}
      </div>
      {reasons.length > 0 && (
        <div className="notice warn small">↻ Cần duyệt lại: {reasons.map((r) => r.text).join(' · ')}</div>
      )}
      {notes.map((c) => (
        <div key={c.id} className="fix-note small">
          ⚑ <button className="ghost small tc" onClick={() => { pb.seek(Math.max(0, (c.t ?? s.start) - 1.5)); pb.play() }}>{fmt(c.t)}</button>
          <b>{tagText(c.tag) || 'Cần sửa'}</b>{c.text && c.text !== tagText(c.tag) ? `: ${c.text}` : ''} <span className="muted">— {c.username}</span>
        </div>
      ))}
      <div className="versions">
        {versions.length === 0 && <p className="muted small">Cảnh chưa có ảnh. {auth.canEdit && <button className="small" onClick={onEdit}>Tạo / tải ảnh…</button>}</p>}
        {versions.map((im) => (
          <button key={im.id} className={`ver ${shown?.id === im.id ? 'on' : ''} ${im.approved ? 'approved' : ''}`}
            onClick={() => setCand({ ...cand, [s.id]: im.id })} title={`${im.provider ?? im.source} · ${new Date(im.created_at).toLocaleString('vi-VN')}`}>
            <img src={im.thumb} alt="" />
            <span>v{im.version}{im.approved ? ' ✓' : ''}</span>
          </button>
        ))}
      </div>
      <div className="gen-row">
        {auth.canEdit ? (
          shown && shown.id !== s.approved_image_id
            ? <button className="primary big" onClick={approveAndNext}>✓ Duyệt ảnh v{shown.version} & sang cảnh sau</button>
            : <button className="primary big" onClick={next} disabled={!shown}>{shown ? 'Ảnh đã duyệt — sang cảnh sau ▶' : 'Chưa có ảnh'}</button>
        ) : <button className="primary big" onClick={next}>Sang cảnh sau ▶</button>}
      </div>
      <div className="gen-row">
        <button onClick={onCompare} disabled={versions.length < 2}>So sánh</button>
        <button className="fix-btn" onClick={onFix}>⚑ Cần sửa cảnh này</button>
        {auth.canEdit && <button className="ghost" onClick={onEdit}>Sửa / tạo thêm ảnh…</button>}
        <button className="ghost" onClick={() => pb.playRange(s.start, s.end)}>▶ Nghe cảnh</button>
      </div>
    </div>
  )
}

/** Bấm "Cần sửa" lúc nhạc đang chạy: chốt mốc & cảnh ngay lúc bấm, chọn nhóm lỗi (lưu ngay) hoặc gõ thêm. */
function FixPopover({ at, onClose }: { at: { t: number; sid: string | null }; onClose: () => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const [text, setText] = useState('')
  const [tag, setTag] = useState<string | null>(null)
  const s = ctx.state.scenes.find((x) => x.id === at.sid)
  const save = async (tg: string | null, tx: string) => {
    const r = await ctx.run(api.addComment(ctx.pid, tx, at.sid, at.t, { kind: 'fix', tag: tg, area: 'duyet' }), `Đã ghi "cần sửa" cảnh ${s?.number ?? ''} tại ${fmt(at.t)}`)
    if (r) onClose()
  }
  return (
    <div className="fix-pop" role="dialog" aria-label="Ghi chú cần sửa">
      <div className="row-between">
        <b>⚑ Cần sửa — cảnh {s?.number ?? '?'} tại {fmt(at.t)}</b>
        <button className="ghost small" onClick={onClose}>✕</button>
      </div>
      <div className="chips">
        {FIX_TAGS.filter(([k]) => k !== 'khau_hinh' || clipOn(ctx.settings)).map(([k, l]) => (
          <button key={k} className={`chip ${tag === k ? 'on' : ''}`} onClick={() => (text.trim() ? setTag(k) : save(k, ''))}>{l}</button>
        ))}
      </div>
      <textarea rows={2} value={text} placeholder="Ghi thêm (tùy chọn) — nhạc tạm dừng khi gõ" onFocus={() => pb.pause()} onChange={(e) => setText(e.target.value)} />
      <div className="row-between">
        <span className="muted small">Bấm một nhóm lỗi là lưu ngay, nhạc vẫn chạy.</span>
        <button className="primary small" disabled={!text.trim() && !tag} onClick={() => { save(tag, text); pb.play() }}>Lưu & phát tiếp</button>
      </div>
    </div>
  )
}

/** Danh sách "Cần sửa": nghe lại đúng mốc, mở sửa cảnh, đánh dấu đã sửa. */
function FixList({ onEdit }: { onEdit: (c: Comment) => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const auth = useAuth()
  const [showDone, setShowDone] = useState(false)
  const scenes = ctx.state.scenes
  const all = (ctx.state.comments ?? []).filter((c) => (c.kind === 'fix' || c.t !== null) && (showDone || c.status === 'open'))
    .sort((a, b) => (a.t ?? 1e9) - (b.t ?? 1e9))
  return (
    <div className="fix-list">
      <label className="small inline"><input type="checkbox" checked={showDone} onChange={(e) => setShowDone(e.target.checked)} /> Hiện cả ghi chú đã sửa</label>
      {all.length === 0 && <p className="muted">Không có ghi chú cần sửa. Bấm <b>⚑ Cần sửa</b> (phím C) khi nghe cả bài.</p>}
      {all.map((c) => {
        const s = scenes.find((x) => x.id === c.scene_id)
        const img = s?.current_image
        const ctxImg = c.context?.image_id
        const imgChanged = !!(ctxImg && img && ctxImg !== img.id)
        const cutChanged = !!(c.context?.start !== undefined && s && (Math.abs((c.context.start ?? 0) - s.start) > 0.02 || Math.abs((c.context.end ?? 0) - s.end) > 0.02))
        return (
          <div key={c.id} className={`comment fix ${c.status}`}>
            <div className="job-top">
              <button className="ghost small tc" title="Nghe lại từ trước mốc 1,5 giây" onClick={() => { if (s) ctx.select(s.id, false); pb.seek(Math.max(0, (c.t ?? 0) - 1.5)); pb.play() }}>▶ {fmt(c.t)}</button>
              {s ? <span className="tag">Cảnh {s.number}</span> : <span className="tag amber">cảnh đã xóa</span>}
              {c.tag && <span className="tag red">{tagText(c.tag)}</span>}
              {c.kind !== 'fix' && <span className="tag">góp ý</span>}
              <b className="small">{c.username}</b>
              <span className="muted small">{timeAgo(c.created_at)}</span>
            </div>
            {c.text && c.text !== tagText(c.tag) && <div className="comment-text">{c.text}</div>}
            {(imgChanged || cutChanged) && c.status === 'open' && (
              <div className="small ok">Đã thay đổi sau ghi chú: {imgChanged ? `ảnh v${c.context?.image_version} → v${img?.version}` : ''}{imgChanged && cutChanged ? ' · ' : ''}{cutChanged ? 'điểm cắt' : ''}</div>
            )}
            {c.status === 'resolved' && <div className="small ok">✓ {c.resolved_by ?? ''} đã sửa{c.resolved_note ? `: ${c.resolved_note}` : ''}</div>}
            <div className="gen-row">
              {c.status === 'open' && auth.canEdit && s && <button className="small primary" onClick={() => { ctx.select(s.id, false); pb.seek(c.t ?? s.start); onEdit(c) }}>Sửa cảnh này</button>}
              {c.status === 'open'
                ? <button className="small" onClick={() => ctx.run(api.setComment(c.id, 'resolved', ''), 'Đã đánh dấu đã sửa')}>✓ Đã sửa</button>
                : <button className="small ghost" onClick={() => ctx.run(api.setComment(c.id, 'open'))}>Mở lại</button>}
            </div>
          </div>
        )
      })}
    </div>
  )
}

/** Đang sửa theo một ghi chú: luôn có nút quay lại đúng mốc để nghe kiểm tra. */
function FixingBanner({ c, onDone }: { c: Comment; onDone: () => void }) {
  const ctx = useProject()
  const pb = usePlayback()
  const [note, setNote] = useState('')
  const s = ctx.state.scenes.find((x) => x.id === c.scene_id)
  const live = (ctx.state.comments ?? []).find((x) => x.id === c.id)
  if (!live || live.status !== 'open') return null
  return (
    <div className="fixing-banner">
      <div><b>Đang sửa theo ghi chú</b> ⚑ {tagText(c.tag) || 'Cần sửa'}{c.text && c.text !== tagText(c.tag) ? `: “${c.text}”` : ''} — cảnh {s?.number}, {fmt(c.t)}</div>
      <div className="gen-row">
        <button className="small primary" onClick={() => { if (s) ctx.select(s.id, false); pb.seek(Math.max(0, (c.t ?? 0) - 2)); pb.play() }}>↩ Quay lại mốc {fmt(c.t)} & nghe</button>
        <input className="small" placeholder="Đã sửa thế nào (tùy chọn)" value={note} onChange={(e) => setNote(e.target.value)} />
        <button className="small" onClick={async () => { if (await ctx.run(api.setComment(c.id, 'resolved', note), 'Đã sửa xong ghi chú')) onDone() }}>✓ Đã sửa</button>
        <button className="small ghost" onClick={onDone}>Đóng</button>
      </div>
    </div>
  )
}

/** Cảnh đổi sau lần chốt duyệt (ảnh / điểm cắt / nhạc / cảnh mới) — duyệt lại trước khi bàn giao. */
function ChangedList() {
  const ctx = useProject()
  const pb = usePlayback()
  const rv = ctx.state.review
  if (!rv || !rv.last) return <p className="muted">Chưa có lần duyệt toàn bài nào. Nghe cả bài rồi bấm <b>Chốt duyệt toàn bài</b>.</p>
  const rows = ctx.state.scenes.filter((s) => rv.scenes[s.id])
  return (
    <div>
      <p className="small muted">So với lần {rv.approved ? 'chốt duyệt' : 'xem'} lúc {new Date((rv.approved ?? rv.last).at).toLocaleString('vi-VN')} bởi {(rv.approved ?? rv.last).by}.</p>
      {rv.audio_changed && <p className="warn small">Tệp nhạc đã thay sau lần duyệt — mọi cảnh cần nghe lại.</p>}
      {!rows.length && !rv.removed.length && <p className="ok">Không có cảnh nào đổi sau lần duyệt.</p>}
      <table className="table small">
        <tbody>
          {rows.map((s) => (
            <tr key={s.id} className="clickable" onClick={() => { ctx.select(s.id); pb.play() }}>
              <td><b>{s.number}</b></td>
              <td>{fmt(s.start)}</td>
              <td>{rv.scenes[s.id].map((r) => r.text).join(' · ')}</td>
            </tr>
          ))}
          {rv.removed.map((r) => (
            <tr key={r.scene_id}><td><b>{r.number}</b></td><td /><td className="muted">Cảnh “{r.label}” đã xóa / gộp</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** "So sánh": chỉ mở hai ảnh lớn khi cần. */
function CompareModal({ scene, cand, onClose }: { scene: Scene; cand: ImageVersion | null; onClose: () => void }) {
  const ctx = useProject()
  const auth = useAuth()
  const vs = [...scene.images].sort((a, b) => a.version - b.version)
  const approvedImg = vs.find((i) => i.approved)
  const right0 = cand ?? vs[vs.length - 1]
  const left0 = approvedImg && approvedImg.id !== right0?.id ? approvedImg : vs.filter((i) => i.id !== right0?.id).slice(-1)[0]
  const [l, setL] = useState(left0?.id ?? '')
  const [r, setR] = useState(right0?.id ?? '')
  const choose = async (iid: string) => {
    if (scene.image_locked && scene.approved_image_id && scene.approved_image_id !== iid) await ctx.run(api.unlock(ctx.pid, scene.id))
    if (await ctx.run(api.approveImage(ctx.pid, scene.id, iid, scene.approved_image_id ?? ''), 'Đã duyệt ảnh')) onClose()
  }
  const pane = (id: string, set: (x: string) => void) => {
    const im = vs.find((i) => i.id === id)
    return (
      <div className="cmp-pane">
        <select value={id} onChange={(e) => set(e.target.value)}>
          {vs.map((i) => <option key={i.id} value={i.id}>v{i.version}{i.approved ? ' (đang duyệt)' : ''} · {i.provider ?? i.source}</option>)}
        </select>
        {im && <ZoomImg src={im.url} />}
        {im && auth.canEdit && (im.approved ? <span className="ok small">✓ Ảnh đang duyệt</span> : <button className="primary" onClick={() => choose(im.id)}>Chọn v{im.version}</button>)}
      </div>
    )
  }
  return (
    <Modal title={`So sánh ảnh — cảnh ${scene.number}`} onClose={onClose} wide>
      <div className="cmp">{pane(l, setL)}{pane(r, setR)}</div>
      <p className="muted small">Bấm vào ảnh để phóng vùng (mặt, mắt, tay, áo); bấm lần nữa để thu lại.</p>
    </Modal>
  )
}

function ZoomImg({ src }: { src: string }) {
  const [z, setZ] = useState<{ x: number; y: number } | null>(null)
  return (
    <div className="zoom-img" onClick={(e) => {
      if (z) return setZ(null)
      const r = e.currentTarget.getBoundingClientRect()
      setZ({ x: ((e.clientX - r.left) / r.width) * 100, y: ((e.clientY - r.top) / r.height) * 100 })
    }}>
      <img src={src} alt="" style={z ? { transform: 'scale(2.6)', transformOrigin: `${z.x}% ${z.y}%` } : undefined} />
    </div>
  )
}

/** Lưu quyết định duyệt toàn bài: gắn với ảnh + điểm cắt + nhạc đang có. */
function DecisionModal({ heard, onClose }: { heard: number; onClose: () => void }) {
  const ctx = useProject()
  const [note, setNote] = useState('')
  const scenes = ctx.state.scenes
  const rv = ctx.state.review
  const approved = scenes.filter((s) => s.approved_image_id).length
  const fixes = (ctx.state.comments ?? []).filter((c) => c.status === 'open' && c.kind === 'fix').length
  const dur = ctx.duration || 1
  const pct = Math.min(100, Math.round((heard / dur) * 100))
  const blockers = [
    approved < scenes.length ? `${scenes.length - approved} cảnh chưa duyệt ảnh` : '',
    fixes ? `còn ${fixes} ghi chú cần sửa` : '',
  ].filter(Boolean)
  const save = async (decision: 'approved' | 'needs_fix') => {
    if (decision === 'approved' && pct < 90 && !confirm(`Mới nghe ${pct}% bài trong lần mở này. Vẫn chốt duyệt toàn bài?`)) return
    const r = await ctx.run(api.saveReview(ctx.pid, decision, note, { seconds: heard, duration: Math.round(dur), percent: pct }),
      decision === 'approved' ? 'Đã chốt duyệt toàn bài' : 'Đã lưu lượt xem: còn cần sửa')
    if (r) onClose()
  }
  return (
    <Modal title="Quyết định duyệt toàn bài" onClose={onClose}>
      <ul className="small">
        <li>{scenes.length} cảnh · ảnh đã duyệt <b>{approved}/{scenes.length}</b></li>
        <li>Ghi chú cần sửa đang mở: <b className={fixes ? 'warn' : 'ok'}>{fixes}</b></li>
        <li>Đã nghe trong lần mở này: <b>{heard}s / {Math.round(dur)}s ({pct}%)</b></li>
        <li className="muted">Quyết định lưu kèm đúng phiên bản ảnh, điểm cắt từng cảnh và tệp nhạc hiện tại. Đổi ảnh / điểm cắt / nhạc sau đó sẽ đánh dấu cảnh cần duyệt lại.</li>
      </ul>
      <textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Ý kiến chung (tùy chọn)" />
      <div className="gen-row">
        <button className="primary" disabled={blockers.length > 0} title={blockers.join('; ')} onClick={() => save('approved')}>✓ Chốt duyệt toàn bài</button>
        <button onClick={() => save('needs_fix')}>Lưu lượt xem: còn cần sửa</button>
      </div>
      {blockers.length > 0 && <p className="warn small">Chưa chốt được: {blockers.join('; ')}.</p>}
      {rv?.history.length ? (
        <>
          <h4>Lịch sử quyết định</h4>
          <table className="table small">
            <tbody>
              {rv.history.map((h) => (
                <tr key={h.id}>
                  <td>{new Date(h.at).toLocaleString('vi-VN')}</td>
                  <td>{h.by}</td>
                  <td>{h.decision === 'approved' ? <span className="ok">Chốt duyệt</span> : <span className="warn">Còn cần sửa ({h.open_fixes})</span>}</td>
                  <td className="muted">{h.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      ) : null}
    </Modal>
  )
}

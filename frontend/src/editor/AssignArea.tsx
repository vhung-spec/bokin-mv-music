import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import FlowBoard from '../components/FlowBoard'
import Player from '../components/Player'
import { useProject } from '../project'
import { CostDialog } from '../components/OpsCard'
import type { AssignBoard, AssignRow, ClipVersion, Person, Round, Scene, SceneTicket, ToolPreset, OpsReport } from '../types'
import { Modal, ProviderSelect, fmt, timeAgo, usePlayback, useToast } from '../util'
import Editor from './Editor'

/**
 * Khu vực 4 — Giao việc & nhận clip (1.4 Đợt 2).
 * Bảng cảnh: ảnh · mã · loại · người phụ trách · hạn · trạng thái công việc · trạng thái nguồn (tách riêng).
 * Luồng: Sẵn sàng giao → Đã giao → Đã nộp → Đã duyệt; Đã nộp → Trả sửa (lý do, ghi chú, mốc) → lượt mới.
 */

type Filter = 'tat-ca' | 'cua-toi' | 'san-sang' | 'da-giao' | 'cho-duyet' | 'can-sua' | 'nguon-doi'

const FILTERS: [Filter, string, (r: AssignRow, me: Me) => boolean][] = [
  ['tat-ca', 'Tất cả', () => true],
  ['cua-toi', 'Việc của tôi', (r, me) => ['da_giao', 'can_sua'].includes(r.work) && me.match(r)],
  ['san-sang', 'Sẵn sàng giao', (r) => r.work === 'san_sang'],
  ['da-giao', 'Đã giao', (r) => r.work === 'da_giao'],
  ['cho-duyet', 'Chờ duyệt', (r) => r.work === 'da_nop'],
  ['can-sua', 'Cần sửa', (r) => r.work === 'can_sua'],
  ['nguon-doi', 'Nguồn đổi sau khi giao', (r) => r.source_state === 'doi'],
]

interface Me { id: string | null; name: string; match: (r: AssignRow) => boolean }

const WORK_CLS: Record<string, string> = {
  chua_san_sang: 'muted', anh_tinh: 'muted', san_sang: 'ready', da_giao: 'blue', can_sua: 'red', da_nop: 'amber',
  da_duyet: 'green', da_co_clip: 'green',
}

export default function AssignArea({ sub }: { sub: string }) {
  const ctx = useProject()
  const auth = useAuth()
  const toast = useToast()
  const [board, setBoard] = useState<AssignBoard | null>(null)
  const [err, setErr] = useState('')
  const [people, setPeople] = useState<Person[]>([])
  const [filter, setFilter] = useState<Filter>((FILTERS.find((f) => f[0] === sub)?.[0]) ?? 'tat-ca')
  const [sel, setSel] = useState<Set<string>>(new Set())
  const [open, setOpen] = useState<string | null>(null)
  const [dialog, setDialog] = useState<null | 'assign' | 'presets'>(null)
  const [costOps, setCostOps] = useState<OpsReport | null>(null)
  const [assignIds, setAssignIds] = useState<string[]>([])
  const [importing, setImporting] = useState(false)
  const [view, setView] = useState<'bang' | 'timeline'>(() => (sessionStorage.getItem(`gv-view:${ctx.pid}`) as 'bang') || 'bang')
  const [myName, setMyName] = useState(() => localStorage.getItem('bokin-my-name') || '')

  const load = useCallback(() => api.assignBoard(ctx.pid).then((b) => { setBoard(b); setErr('') }).catch((e) => setErr(e.message)), [ctx.pid])
  useEffect(() => { load() }, [load, ctx.state.project.rev])
  useEffect(() => { api.people().then(setPeople).catch(() => setPeople([])) }, [])
  useEffect(() => {
    const f = FILTERS.find((x) => x[0] === sub)?.[0]
    if (f) setFilter(f)
  }, [sub])
  useEffect(() => { sessionStorage.setItem(`gv-view:${ctx.pid}`, view) }, [view])

  const me: Me = useMemo(() => {
    const id = board?.me ?? null
    const name = id ? auth.user?.display_name ?? '' : myName
    return { id, name, match: (r) => (id ? r.assignee_id === id : !!name && (r.assignee ?? '').toLowerCase() === name.toLowerCase()) }
  }, [board?.me, auth.user, myName])

  if (view === 'timeline') {
    return (
      <div className="area-split">
        <AreaTabs view={view} setView={setView} />
        <Editor mode="chuyen-dong" />
      </div>
    )
  }
  if (!board) return <div className="center-msg muted">{err || 'Đang tải bảng giao việc…'}</div>

  const rows = board.rows
  const pred = FILTERS.find((f) => f[0] === filter)![2]
  const shown = rows.filter((r) => pred(r, me))
  const count = (f: Filter) => rows.filter((r) => FILTERS.find((x) => x[0] === f)![2](r, me)).length
  const row = rows.find((r) => r.scene_id === open) ?? null
  const selRows = rows.filter((r) => sel.has(r.scene_id))
  const packIds = (selRows.length ? selRows : shown).map((r) => r.current).filter((a): a is Round => !!a && a.status === 'giao').map((a) => a.id)
  const assignable = selRows.filter((r) => ['san_sang', 'da_giao', 'can_sua', 'da_co_clip', 'da_duyet'].includes(r.work))
  const toggle = (sid: string) => setSel((s) => { const n = new Set(s); n.has(sid) ? n.delete(sid) : n.add(sid); return n })
  const after = (b: AssignBoard) => { setBoard(b); ctx.refresh() }
  const openRow = (r: AssignRow) => { setOpen(r.scene_id); ctx.select(r.scene_id) }
  const translateSel = async () => {
    const ids = (selRows.length ? selRows : shown).filter((r) => r.work !== 'chua_san_sang' && r.work !== 'anh_tinh').map((r) => r.scene_id)
    const prov = ctx.settings?.providers.script.find((p) => p.default && p.available)?.name ?? null
    await ctx.run(api.translate(ctx.pid, ids, prov), `Đang dịch chỉ dẫn ${ids.length} cảnh…`)
    ctx.watchJobs()
  }

  return (
    <div className="assign-area">
      <AreaTabs view={view} setView={setView} />
      <div className="assign-bar">
        <div className="chips">
          {FILTERS.map(([k, label]) => (
            <button key={k} className={`chip ${filter === k ? 'sel' : ''}`} onClick={() => { setFilter(k); location.hash = `#/p/${ctx.pid}/giao-viec/${k}` }}>
              {label} <b>{count(k)}</b>
            </button>
          ))}
          {filter === 'cua-toi' && !board.me && (
            <select value={myName} onChange={(e) => { setMyName(e.target.value); localStorage.setItem('bokin-my-name', e.target.value) }} title="Chưa bật đăng nhập: chọn tên của bạn">
              <option value="">— Tôi là… —</option>
              {[...new Set(rows.map((r) => r.assignee).filter(Boolean) as string[])].map((n) => <option key={n}>{n}</option>)}
            </select>
          )}
        </div>
        <div className="assign-actions">
          {auth.canEdit && (
            <button className={assignable.length ? 'primary' : ''} disabled={!assignable.length}
              onClick={() => { setAssignIds(assignable.map((r) => r.scene_id)); setDialog('assign') }}
              title="Chọn cảnh ở cột ☐ rồi giao cùng lúc">Giao {assignable.length || ''} cảnh…</button>
          )}
          <a className={`btn ${packIds.length ? '' : 'disabled'}`} href={packIds.length ? api.assignPackUrl(ctx.pid, packIds) : undefined}
            title="Gói làm clip theo lượt đang giao: ảnh khung đầu, đoạn nhạc/giọng đúng mốc, phiếu việc, prompt tiếng Anh">⇩ Tải gói ({packIds.length})</a>
          {auth.canEdit && <button onClick={() => setImporting(true)} title="Kéo clip nhân viên nộp về; tên tệp sai thì app so khung đầu để bạn chọn cảnh">⇪ Nhập clip nộp về</button>}
          {auth.canEdit && <button className="ghost" onClick={translateSel} title="Dịch chỉ dẫn chuyển động tiếng Việt sang tiếng Anh (lời hát không đưa vào prompt)">Dịch chỉ dẫn</button>}
          {auth.canEdit && <button className="ghost" onClick={() => setDialog('presets')}>Preset công cụ</button>}
          {auth.canEdit && <button className="ghost" onClick={() => api.ops(ctx.pid).then(setCostOps).catch((e) => toast(e.message, 'error'))}
            title="Ghi credit / tiền của lô clip vừa nộp (công cụ, số take). Ghi lại cùng lô không cộng hai lần.">Ghi chi phí lô</button>}
          {costOps && <CostDialog report={costOps} onClose={() => setCostOps(null)} onSaved={() => setCostOps(null)} />}
        </div>
      </div>
      <div className={`assign-body ${row ? 'with-panel' : ''}`}>
        <div className="assign-table-wrap">
          <table className="assign-table">
            <thead>
              <tr>
                <th><input type="checkbox" checked={!!shown.length && shown.every((r) => sel.has(r.scene_id))}
                  onChange={(e) => setSel(e.target.checked ? new Set(shown.map((r) => r.scene_id)) : new Set())} /></th>
                <th>Ảnh</th><th>Cảnh</th><th>Loại</th><th>Dài</th><th>Người phụ trách</th><th>Hạn</th><th>Trạng thái</th><th>Nguồn</th><th>Lượt</th><th>Prompt EN</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.scene_id} className={`clickable ${open === r.scene_id ? 'on' : ''}`} onClick={() => openRow(r)}>
                  <td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={sel.has(r.scene_id)} onChange={() => toggle(r.scene_id)} /></td>
                  <td>{r.thumb ? <img className="a-thumb" src={r.thumb} alt="" /> : <div className="a-thumb empty" />}</td>
                  <td><b>{r.code}</b>{r.image_version ? <span className="muted small"> · ảnh v{r.image_version}</span> : null}<div className="muted small ellip">{r.label}</div></td>
                  <td className="small">{r.kind === 'hat_nhep' ? '🎤 ' : ''}{r.kind_text}</td>
                  <td className="small">{r.seconds.toFixed(2)}s</td>
                  <td className="small">{r.assignee ?? <span className="muted">—</span>}</td>
                  <td className={`small ${r.overdue ? 'error' : ''}`}>{r.due ? r.due.slice(5).split('-').reverse().join('/') : <span className="muted">—</span>}{r.overdue ? ' ⚠' : ''}</td>
                  <td><span className={`wchip ${WORK_CLS[r.work] ?? ''}`}>{r.work_text}</span></td>
                  <td>{r.source_state === 'doi'
                    ? <span className="wchip amber" title={r.source_changes.map((c) => c.text).join('\n')}>⚠ Đổi: {r.source_changes.map((c) => SRC_SHORT[c.code] ?? c.code).join(', ')}</span>
                    : r.source_state === 'ok' ? <span className="muted small">Khớp lúc giao</span> : <span className="muted small">—</span>}</td>
                  <td className="small">{r.round ? `L${r.round}` : '—'}{r.returns ? <span className="error"> ↩{r.returns}</span> : null}</td>
                  <td className={`small ${r.translation_status === 'loi' ? 'error' : r.translation_status === 'cu' ? 'warn' : r.translation_status === 'chua_dich' ? 'muted' : ''}`}>{r.translation}</td>
                </tr>
              ))}
              {!shown.length && <tr><td colSpan={11} className="muted center-cell">Không có cảnh nào ở mục này.</td></tr>}
            </tbody>
          </table>
        </div>
        {row && <RoundPanel key={row.scene_id} row={row} board={board} onBoard={after} onClose={() => setOpen(null)} reload={load}
          onAssign={() => { setAssignIds([row.scene_id]); setDialog('assign') }} />}
      </div>
      {dialog === 'assign' && (
        <AssignDialog ids={assignIds} rows={rows} people={people} presets={board.presets}
          onClose={() => setDialog(null)}
          onDone={(b, msg) => { setBoard(b); setSel(new Set()); setDialog(null); toast(msg, 'ok') }} />
      )}
      {dialog === 'presets' && <PresetDialog presets={board.presets} tools={board.tools} onClose={() => { setDialog(null); load() }} />}
      {importing && <FlowBoard mode="video" onClose={() => { setImporting(false); load() }} />}
    </div>
  )
}

const SRC_SHORT: Record<string, string> = { anh: 'ảnh', diem_cat: 'điểm cắt', nhac: 'nhạc', chi_dan: 'chỉ dẫn', anh_tinh: 'ảnh tĩnh', xoa: 'đã xóa' }

function AreaTabs({ view, setView }: { view: 'bang' | 'timeline'; setView: (v: 'bang' | 'timeline') => void }) {
  return (
    <div className="subtabs">
      <a className={view === 'bang' ? 'on' : ''} onClick={() => setView('bang')} href={undefined} role="button">Bảng giao việc</a>
      <a className={view === 'timeline' ? 'on' : ''} onClick={() => setView('timeline')} role="button">Timeline clip (căn khẩu hình, nối clip)</a>
    </div>
  )
}

// ------------------------------------------------------------------ bảng phải: duyệt clip, phiếu việc, lịch sử lượt

function RoundPanel({ row, board, onBoard, onClose, reload, onAssign }: {
  row: AssignRow; board: AssignBoard; onBoard: (b: AssignBoard) => void; onClose: () => void; reload: () => void; onAssign: () => void
}) {
  const ctx = useProject()
  const auth = useAuth()
  const pb = usePlayback()
  const toast = useToast()
  const scene = ctx.state.scenes.find((s) => s.id === row.scene_id) ?? null
  const cur = row.current
  const [ret, setRet] = useState(false)
  const [tab, setTab] = useState<'duyet' | 'phieu' | 'luot'>(cur?.status === 'nop' ? 'duyet' : 'phieu')
  const reviewing = cur?.status === 'nop' && !!cur.clip_id
  const clipFor = (s: Scene): ClipVersion | null => (reviewing && s.id === row.scene_id ? s.clips.find((c) => c.id === cur!.clip_id) ?? null : null)
  const act = async (p: Promise<AssignBoard>, ok: string) => {
    try {
      onBoard(await p)
      toast(ok, 'ok')
    } catch (e: any) {
      toast(e.message, 'error')
      if (e.status === 409) reload()  // người khác vừa duyệt / trả sửa: tải lại để thấy quyết định của họ
    }
  }
  const approve = () => {
    if (!cur) return
    const changed = row.source_changes.length > 0
    if (changed && !confirm(`Nguồn đã đổi sau khi giao:\n- ${row.source_changes.map((c) => c.text).join('\n- ')}\n\nClip vẫn dùng được? Bấm OK để vẫn duyệt.`)) return
    act(api.approveRound(cur.id, cur.rev, changed), `Đã duyệt clip ${row.code} lượt ${cur.round}`)
  }
  return (
    <aside className="round-panel">
      <div className="rp-head">
        <div>
          <h3>{row.code} · {row.kind_text} · {row.seconds.toFixed(2)}s</h3>
          <div className="muted small">{fmt(row.start)} – {fmt(row.end)}{cur ? <> · Lượt {cur.round} · <code className="copy" onClick={() => navigator.clipboard?.writeText(cur.code)} title="Bấm để chép mã">{cur.code}</code></> : null}</div>
        </div>
        <button className="ghost icon" onClick={onClose} title="Đóng">✕</button>
      </div>
      <div className="rp-status">
        <span className={`wchip ${WORK_CLS[row.work] ?? ''}`}>{row.work_text}</span>
        {row.source_state === 'doi' && <span className="wchip amber">Nguồn đổi sau khi giao</span>}
        {cur?.assignee && <span className="small">👤 {cur.assignee}{cur.due ? ` · hạn ${cur.due}` : ''}</span>}
      </div>
      {row.source_changes.length > 0 && (
        <ul className="src-changes">{row.source_changes.map((c) => <li key={c.code}>⚠ {c.text}</li>)}</ul>
      )}
      <div className="tabs">
        <button className={tab === 'duyet' ? 'on' : ''} onClick={() => setTab('duyet')}>Xem / duyệt clip</button>
        <button className={tab === 'phieu' ? 'on' : ''} onClick={() => setTab('phieu')}>Phiếu việc & prompt</button>
        <button className={tab === 'luot' ? 'on' : ''} onClick={() => setTab('luot')}>Các lượt ({row.rounds.length})</button>
      </div>
      {tab === 'duyet' && (
        <div className="rp-body">
          <Player preferClips clipFor={clipFor} zoomable />
          {scene && <LipLoops scene={scene} />}
          {row.missing && <MissingBar row={row} />}
          {reviewing ? (
            <div className="rp-actions">
              <button className="primary" onClick={approve}>✓ Duyệt clip lượt {cur!.round}</button>
              <button className="danger" onClick={() => { pb.pause(); setRet(true) }}>↩ Trả sửa tại {fmt(pb.time)}…</button>
            </div>
          ) : (
            <p className="muted small">
              {cur?.status === 'giao' ? 'Chưa có clip nộp về cho lượt này — đang phát clip đã chọn (nếu có) hoặc ảnh tĩnh.' :
                cur?.status === 'duyet' ? `Đã duyệt bởi ${cur.reviewed_by ?? '—'} ${cur.reviewed_at ? timeAgo(cur.reviewed_at) : ''}.` :
                  row.legacy ? 'Clip có từ trước 1.4 (chưa qua giao việc) — vẫn dùng bình thường.' : 'Cảnh chưa giao.'}
            </p>
          )}
          {auth.canEdit && (!cur || cur.status === 'duyet' || cur.status === 'huy') && row.work !== 'chua_san_sang' && row.work !== 'anh_tinh' && (
            <button className={row.work === 'san_sang' ? 'primary' : ''} onClick={onAssign}>{row.work === 'san_sang' ? 'Giao cảnh này…' : 'Giao làm lại…'}</button>
          )}
        </div>
      )}
      {tab === 'phieu' && <TicketView row={row} />}
      {tab === 'luot' && <RoundsView row={row} onBoard={onBoard} reload={reload} onAssign={onAssign} />}
      {ret && cur && <ReturnDialog round={cur} reasons={board.reasons} t={pb.time} onClose={() => setRet(false)}
        onDone={(b) => { onBoard(b); setRet(false); toast(`Đã trả sửa ${row.code} — lượt ${cur.round + 1} đã giao lại cho ${cur.assignee ?? 'người làm'}`, 'ok') }}
        on409={() => { setRet(false); reload() }} />}
    </aside>
  )
}

/** Vòng lặp nghe khẩu hình (luôn phát 1×, đồng hồ là nhạc gốc): đầu câu, cuối câu, chữ ngân, qua điểm nối. */
function LipLoops({ scene }: { scene: Scene }) {
  const ctx = useProject()
  const pb = usePlayback()
  const scenes = ctx.state.scenes
  const idx = scenes.findIndex((s) => s.id === scene.id)
  const lines = scene.lyrics.filter((l) => l.start !== null)
  const first = lines[0]
  const last = lines[lines.length - 1]
  const sus = (ctx.state.project.audio?.voice?.sustains ?? []).filter((v) => v.end > scene.start && v.start < scene.end)
  const clamp = (a: number, b: number) => ({ a: Math.max(0, a), b: Math.min(ctx.duration || b, b) })
  const loops: [string, { a: number; b: number } | null, string][] = [
    ['Đầu câu', first ? clamp(Math.max(scene.start, first.start! - 0.3), first.start! + 1.6) : null, 'Chữ đầu câu: môi mở đúng lúc tiếng bắt đầu?'],
    ['Cuối câu', last ? clamp((last.end ?? Math.min(scene.end, last.start! + 3)) - 1.6, Math.min(scene.end, (last.end ?? last.start! + 3) + 0.3)) : null, 'Chữ cuối câu: môi khép đúng lúc tiếng dứt?'],
    ['Chữ ngân', sus[0] ? clamp(Math.max(scene.start, sus[0].start - 0.3), Math.min(scene.end, sus[0].end + 0.3)) : null, sus.length ? 'Nốt ngân: miệng giữ hình, không nhép thêm chữ' : 'Chưa phân tích giọng (khu vực 1) — chưa biết chỗ ngân'],
    ['Qua điểm nối', idx < scenes.length - 1 ? clamp(scene.end - 1.5, scene.end + 1.0) : idx > 0 ? clamp(scene.start - 1.0, scene.start + 1.5) : null, 'Nghe qua điểm cắt: động tác / ánh sáng nối được với cảnh kề?'],
  ]
  return (
    <div className="lip-loops">
      <span className="small muted">Nghe lặp (1×):</span>
      {loops.map(([label, l, tip]) => (
        <button key={label} className={`small ${pb.loop && l && pb.loop.a === l.a && pb.loop.b === l.b ? 'on' : ''}`} disabled={!l || !ctx.state.project.audio} title={tip}
          onClick={() => { if (!l) return; pb.setLoop(l); pb.seek(l.a); pb.play() }}>⟲ {label}</button>
      ))}
      <button className="small" onClick={() => { pb.setLoop({ a: scene.start, b: scene.end }); pb.seek(scene.start); pb.play() }} disabled={!ctx.state.project.audio}>⟲ Cả cảnh</button>
      {pb.loop && <button className="small ghost" onClick={() => { pb.setLoop(null); pb.pause() }}>Dừng lặp</button>}
    </div>
  )
}

function MissingBar({ row }: { row: AssignRow }) {
  const pb = usePlayback()
  const m = row.missing!
  const total = row.end - row.start
  const have = (m.from - row.start) / total
  return (
    <div className="missing">
      <div className="mbar" title="Xanh: clip có hình · Đỏ: clip hết trước khi cảnh hết" onClick={() => { pb.seek(Math.max(row.start, m.from - 1)); pb.play() }}>
        <span className="have" style={{ width: `${have * 100}%` }} />
        <span className="gap" style={{ width: `${(1 - have) * 100}%` }} />
      </div>
      <span className={m.while_singing ? 'error small' : 'warn small'}>
        ⚠ Clip ngắn hơn cảnh {m.seconds.toFixed(2)}s ({fmt(m.from)}–{fmt(m.to)}){m.while_singing ? ` — thiếu ${m.sung_seconds ? m.sung_seconds.toFixed(2) + 's ' : ''}đoạn đang hát: nên trả sửa “Clip thiếu đoạn hát”` : ''}
      </span>
    </div>
  )
}

function TicketView({ row }: { row: AssignRow }) {
  const ctx = useProject()
  const auth = useAuth()
  const [live, setLive] = useState<SceneTicket | null>(null)
  const [err, setErr] = useState('')
  const [edit, setEdit] = useState(false)
  const [f, setF] = useState<Record<string, string>>({})
  const providers = ctx.settings?.providers.script ?? []
  const [prov, setProv] = useState('')
  useEffect(() => {
    if (!prov && providers.length) setProv((providers.find((p) => p.default && p.available) ?? providers.find((p) => p.available) ?? providers[0]).name)
  }, [providers.length])
  const load = () => api.sceneTicket(ctx.pid, row.scene_id, row.current?.tool).then((t) => { setLive(t); setErr('') }).catch((e) => setErr(e.message))
  useEffect(() => { if (row.work !== 'chua_san_sang') load() }, [row.scene_id, ctx.state.project.rev])
  if (row.work === 'chua_san_sang') return <p className="muted small rp-body">Cảnh chưa duyệt ảnh — chưa có phiếu việc.</p>
  if (!live) return <p className="muted small rp-body">{err || 'Đang tải phiếu việc…'}</p>
  const open = row.current && ['giao', 'nop'].includes(row.current.status) ? row.current : null
  const tk = open?.ticket ?? live.ticket
  const tr = live.translation
  const src = open?.source ?? live.source
  const img = ctx.state.scenes.find((s) => s.id === row.scene_id)?.images.find((i) => i.id === src.image_id)
  const FIELDS: [keyof typeof live.motion_vi, string][] = [['subject', 'Chủ thể'], ['environment', 'Môi trường'], ['camera', 'Máy quay'], ['action', 'Nội dung cảnh'], ['keep', 'Giữ nguyên']]
  const startEdit = () => { setF({ ...Object.fromEntries(FIELDS.map(([k]) => [k, tr.fields[k] ?? ''])) }); setEdit(true) }
  return (
    <div className="rp-body ticket">
      {tk.tra_sua && (
        <div className="notice">↩ <b>Trả sửa lượt {tk.tra_sua.round}</b>: {tk.tra_sua.reason}{tk.tra_sua.note ? ` — ${tk.tra_sua.note}` : ''}{tk.tra_sua.t != null ? ` (mốc ${fmt(tk.tra_sua.t)})` : ''}</div>
      )}
      <dl>
        <dt>Cần tạo</dt><dd>{tk.can_tao}</dd>
        <dt>Độ dài</dt><dd>{tk.do_dai}</dd>
        <dt>Giữ nguyên</dt><dd><ul>{tk.giu.map((g, i) => <li key={i}>{g}</li>)}</ul></dd>
        <dt>Tệp</dt>
        <dd className="files">
          {img && <a href={img.url} target="_blank" rel="noreferrer">🖼 Ảnh khung đầu v{src.image_version}</a>}
          <a href={`/api/projects/${ctx.pid}/scenes/${row.scene_id}/audio-slice?source=mix`}>♪ Đoạn nhạc đúng mốc</a>
          {ctx.state.project.audio?.vocal_path && <a href={`/api/projects/${ctx.pid}/scenes/${row.scene_id}/audio-slice?source=vocal`}>🎤 Đoạn giọng tách</a>}
          <span className="muted small">Khung {src.frame_start}–{src.frame_end} @{src.fps} fps ({src.frames} khung)</span>
          {src.end_frame && <span className="small">+ ảnh cuối (cảnh sau)</span>}
          {src.ref_clip && <span className="small">+ clip tham chiếu (cảnh trước)</span>}
        </dd>
      </dl>
      <div className="prompt-en">
        <div className="pe-head">
          <b>Prompt tiếng Anh</b>
          <span className={`wchip ${tr.status === 'loi' ? 'red' : tr.status === 'cu' ? 'amber' : tr.status === 'chua_dich' ? 'muted' : 'green'}`}>{live.ticket.translation.text}</span>
          {live.ticket.prompt_en && <button className="small ghost" onClick={() => navigator.clipboard?.writeText(live.ticket.prompt_en!)}>Chép</button>}
        </div>
        {tr.error && <div className="error small">✗ {tr.error}</div>}
        {!edit && <pre className="pe-text">{live.ticket.prompt_en ?? 'Chưa có bản dịch dùng được — bấm “Dịch” hoặc “Sửa tay”. Gói vẫn có prompt khuôn mẫu cũ.'}</pre>}
        {edit && (
          <div className="pe-edit">
            {FIELDS.map(([k, label]) => (
              <label key={k}>
                <span className="small muted">{label} — tiếng Việt: <i>{live.motion_vi[k] || '(trống)'}</i></span>
                <textarea rows={2} value={f[k] ?? ''} onChange={(e) => setF({ ...f, [k]: e.target.value })} placeholder="English" />
              </label>
            ))}
            <div className="row-end">
              <button className="ghost" onClick={() => setEdit(false)}>Hủy</button>
              <button className="primary" onClick={async () => { const t = await ctx.run(api.setMotionEn(ctx.pid, row.scene_id, f), 'Đã lưu bản tiếng Anh'); if (t) { setLive(t); setEdit(false) } }}>Lưu bản tiếng Anh</button>
            </div>
          </div>
        )}
        {auth.canEdit && !edit && (
          <div className="gen-row">
            <ProviderSelect list={providers} value={prov} onChange={setProv} />
            <button className="small" onClick={async () => { await ctx.run(api.translate(ctx.pid, [row.scene_id], prov || null), 'Đang dịch…'); ctx.watchJobs() }}>{tr.status === 'loi' ? 'Dịch lại' : 'Dịch'}</button>
            <button className="small" onClick={startEdit}>Sửa tay</button>
          </div>
        )}
      </div>
      <div className="lyrics-vi">
        <b>Lời tiếng Việt</b> <span className="muted small">(để nhân viên đối chiếu khẩu hình — KHÔNG đưa vào prompt)</span>
        <div>{tk.lyrics_vi || <span className="muted">Không lời</span>}</div>
      </div>
    </div>
  )
}

function RoundsView({ row, onBoard, reload, onAssign }: { row: AssignRow; onBoard: (b: AssignBoard) => void; reload: () => void; onAssign: () => void }) {
  const ctx = useProject()
  const auth = useAuth()
  const pb = usePlayback()
  const toast = useToast()
  const scene = ctx.state.scenes.find((s) => s.id === row.scene_id)
  const rounds = [...row.rounds].reverse()
  return (
    <div className="rp-body rounds">
      {!rounds.length && <p className="muted small">Chưa giao lần nào.{row.legacy ? ' Cảnh đã có clip từ trước 1.4.' : ''}</p>}
      {rounds.map((a) => {
        const clip = scene?.clips.find((c) => c.id === a.clip_id)
        return (
          <div key={a.id} className={`round st-${a.status}`}>
            <div className="r-head">
              <b>Lượt {a.round}</b> <span className={`wchip ${a.status === 'tra' ? 'red' : a.status === 'nop' ? 'amber' : a.status === 'duyet' ? 'green' : a.status === 'giao' ? 'blue' : 'muted'}`}>{a.status_text}</span>
              <code className="small">{a.code}</code>
            </div>
            <div className="small muted">
              {a.assignee ?? '—'}{a.due ? ` · hạn ${a.due}` : ''}{a.tool ? ` · ${a.tool}` : ''} · ảnh v{a.source.image_version} · khung {a.source.frame_start}–{a.source.frame_end}
            </div>
            {clip && <div className="small">🎞 Clip v{clip.version} ({clip.duration.toFixed(2)}s) nộp {a.submitted_at ? timeAgo(a.submitted_at) : ''}{a.submitted_by ? ` bởi ${a.submitted_by}` : ''}</div>}
            {a.status === 'tra' && (
              <div className="small error">↩ {a.return_reason_text}{a.return_note ? ` — ${a.return_note}` : ''}
                {a.return_t != null && <button className="ghost small tc" onClick={() => { ctx.select(row.scene_id, false); pb.seek(Math.max(0, a.return_t! - 1.5)); pb.play() }}>▶ {fmt(a.return_t)}</button>}
                <span className="muted"> · {a.reviewed_by}</span>
              </div>
            )}
            <details>
              <summary className="small muted">Lịch sử ({a.history.length})</summary>
              <ul className="small">{a.history.map((h, i) => <li key={i}>{h.at.slice(0, 16).replace('T', ' ')} · {h.by} · {EV[h.action] ?? h.action}{h.note ? ` — ${h.note}` : ''}{Array.isArray(h.source_changes) && h.source_changes.length ? ` (nguồn đổi: ${(h.source_changes as string[]).join('; ')})` : ''}</li>)}</ul>
            </details>
            {auth.canEdit && ['giao', 'nop'].includes(a.status) && (
              <div className="insp-actions">
                <button className="small" onClick={onAssign}>Đổi người / hạn</button>
                <button className="small danger ghost" onClick={async () => {
                  if (!confirm(`Hủy lượt ${a.round} (${a.code})? Clip đã nộp (nếu có) vẫn còn trong lịch sử cảnh.`)) return
                  try { onBoard(await api.cancelRound(a.id, a.rev)); toast('Đã hủy lượt', 'ok') } catch (e: any) { toast(e.message, 'error'); if (e.status === 409) reload() }
                }}>Hủy lượt</button>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

const EV: Record<string, string> = { giao: 'giao', doi_nguoi: 'đổi người / hạn', nop: 'nộp clip', duyet: 'duyệt', tra: 'trả sửa', huy: 'hủy' }

function ReturnDialog({ round, reasons, t, onClose, onDone, on409 }: {
  round: Round; reasons: Record<string, string>; t: number; onClose: () => void; onDone: (b: AssignBoard) => void; on409: () => void
}) {
  const toast = useToast()
  const [reason, setReason] = useState('')
  const [note, setNote] = useState('')
  const [useT, setUseT] = useState(true)
  const [due, setDue] = useState(round.due ?? '')
  const [busy, setBusy] = useState(false)
  const send = async () => {
    setBusy(true)
    try {
      const r = await api.returnRound(round.id, { expected_rev: round.rev, reason, note, t: useT ? Math.round(t * 100) / 100 : null, due: due || null })
      onDone(r.board)
    } catch (e: any) {
      toast(e.message, 'error')
      if (e.status === 409) on409()
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title={`Trả sửa lượt ${round.round} · ${round.code}`} onClose={onClose}>
      <div className="chips">
        {Object.entries(reasons).map(([k, v]) => <button key={k} className={`chip ${reason === k ? 'on' : ''}`} onClick={() => setReason(k)}>{v}</button>)}
      </div>
      <label className="inline small"><input type="checkbox" checked={useT} onChange={(e) => setUseT(e.target.checked)} /> Gắn mốc phát {fmt(t)} (người làm mở đúng chỗ)</label>
      <textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Ghi chú cụ thể: chữ nào lệch, tay nào méo, cần giữ gì…" autoFocus />
      <label className="inline small">Hạn lượt mới <input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></label>
      <p className="muted small">Lượt {round.round} được ghi “Đã trả sửa”; app tạo lượt {round.round + 1} (mã take mới) giao lại cho {round.assignee ?? 'người làm'}, phiếu việc ghi lý do + mốc.</p>
      <div className="row-end">
        <button className="ghost" onClick={onClose}>Hủy</button>
        <button className="primary" disabled={!reason || busy} onClick={send}>Trả sửa & giao lượt mới</button>
      </div>
    </Modal>
  )
}

function AssignDialog({ ids, rows, people, presets, onClose, onDone }: {
  ids: string[]; rows: AssignRow[]; people: Person[]; presets: ToolPreset[]; onClose: () => void; onDone: (b: AssignBoard, msg: string) => void
}) {
  const ctx = useProject()
  const toast = useToast()
  const first = rows.find((r) => r.scene_id === ids[0])?.current
  const [pid, setPid] = useState(first?.assignee_id ?? '')
  const [name, setName] = useState(first?.assignee ?? '')
  const [due, setDue] = useState(first?.due ?? new Date(Date.now() + 2 * 86400e3).toISOString().slice(0, 10))
  const [tool, setTool] = useState(first?.tool ?? localStorage.getItem('bokin-tool') ?? presets[0]?.tool ?? '')
  const pre = presets.find((p) => p.tool === tool || p.id === tool)
  const [endFrame, setEndFrame] = useState(!!pre?.end_frame)
  const [refClip, setRefClip] = useState(!!pre?.ref_clip)
  useEffect(() => { setEndFrame(!!pre?.end_frame); setRefClip(!!pre?.ref_clip) }, [pre?.id])
  const [busy, setBusy] = useState(false)
  const chosen = rows.filter((r) => ids.includes(r.scene_id))
  const reopen = chosen.filter((r) => r.current && ['giao', 'nop'].includes(r.current.status)).length
  const send = async () => {
    setBusy(true)
    try {
      localStorage.setItem('bokin-tool', tool)
      const res = await api.assign(ctx.pid, { scene_ids: ids, assignee_id: pid || null, assignee: pid ? null : name, due: due || null, tool, end_frame: endFrame, ref_clip: refClip })
      const msg = [res.created.length && `Đã giao ${res.created.length} cảnh`, res.updated.length && `đổi người/hạn ${res.updated.length} lượt đang mở`,
        res.skipped.length && `bỏ qua: ${res.skipped.map((s) => s.reason).join('; ')}`].filter(Boolean).join(' · ')
      onDone(res.board, msg || 'Không có gì thay đổi')
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title={`Giao ${ids.length} cảnh`} onClose={onClose}>
      <div className="muted small">{chosen.map((r) => r.code).join(', ')}{reopen ? ` · ${reopen} cảnh đang có lượt mở: chỉ đổi người / hạn, không tạo lượt trùng` : ''}</div>
      <div className="grid2">
        <label>Người phụ trách
          {people.length ? (
            <select value={pid} onChange={(e) => { setPid(e.target.value); setName(people.find((p) => p.id === e.target.value)?.display_name ?? '') }}>
              <option value="">— chọn —</option>
              {people.map((p) => <option key={p.id} value={p.id}>{p.display_name}</option>)}
            </select>
          ) : (
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên nhân viên" list="assignees" />
          )}
          <datalist id="assignees">{[...new Set(rows.map((r) => r.assignee).filter(Boolean) as string[])].map((n) => <option key={n} value={n} />)}</datalist>
        </label>
        <label>Hạn nộp <input type="date" value={due} onChange={(e) => setDue(e.target.value)} /></label>
        <label>Công cụ / preset
          <select value={tool} onChange={(e) => setTool(e.target.value)}>
            {presets.map((p) => <option key={p.id} value={p.tool}>{p.name}</option>)}
          </select>
        </label>
        <div className="small muted">{pre?.note}{pre?.max_seconds ? ` · tối đa ${pre.max_seconds}s/lần` : ''}</div>
      </div>
      <label className="inline small"><input type="checkbox" checked={endFrame} onChange={(e) => setEndFrame(e.target.checked)} /> Kèm ảnh cuối (ảnh duyệt của cảnh sau) — tùy chọn, để nối động tác</label>
      <label className="inline small"><input type="checkbox" checked={refClip} onChange={(e) => setRefClip(e.target.checked)} /> Kèm clip tham chiếu (clip đã chọn của cảnh trước) — tùy chọn</label>
      <p className="muted small">Lượt giao lưu nguyên ảnh khung đầu, mốc + khoảng khung, đoạn nhạc/giọng, chỉ dẫn tại lúc này. Đổi ảnh / điểm cắt sau đó không làm mất lượt — clip nộp muộn vẫn gắn đúng lượt và app báo nguồn đã đổi.</p>
      <div className="row-end">
        <button className="ghost" onClick={onClose}>Hủy</button>
        <button className="primary" disabled={busy || !(pid || name.trim())} onClick={send}>Giao</button>
      </div>
    </Modal>
  )
}

function PresetDialog({ presets, tools, onClose }: { presets: ToolPreset[]; tools: Record<string, string>; onClose: () => void }) {
  const toast = useToast()
  const [list, setList] = useState(presets)
  const [cur, setCur] = useState<ToolPreset>(presets[0] ?? { id: '', tool: 'kling', name: '' })
  const set = (k: keyof ToolPreset, v: unknown) => setCur({ ...cur, [k]: v })
  const save = async (extra: object = {}) => {
    try {
      const l = await api.saveToolPreset({ ...cur, ...extra })
      setList(l)
      toast('Đã lưu preset', 'ok')
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  return (
    <Modal title="Preset công cụ làm clip" onClose={onClose} wide>
      <div className="preset-grid">
        <div className="preset-list">
          {list.map((p) => <button key={p.id} className={cur.id === p.id ? 'on' : ''} onClick={() => setCur(p)}>{p.name}<span className="muted small"> · {p.updated_by}</span></button>)}
          <button className="ghost" onClick={() => setCur({ id: '', tool: 'kling', name: '', max_seconds: 10, fps: 24, resolution: '1080p' })}>+ Preset mới</button>
        </div>
        <div className="preset-form">
          <div className="grid2">
            <label>Tên <input value={cur.name} onChange={(e) => set('name', e.target.value)} /></label>
            <label>Công cụ <select value={cur.tool} onChange={(e) => set('tool', e.target.value)}>{Object.entries(tools).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <label>Tối đa giây / lần <input type="number" value={cur.max_seconds ?? ''} onChange={(e) => set('max_seconds', +e.target.value || null)} /></label>
            <label>Độ phân giải <input value={cur.resolution ?? ''} onChange={(e) => set('resolution', e.target.value)} /></label>
          </div>
          <label>Đầu prompt (thêm trước) <input value={cur.prompt_prefix ?? ''} onChange={(e) => set('prompt_prefix', e.target.value)} placeholder="vd. cinematic, 35mm" /></label>
          <label>Cuối prompt (thêm sau) <input value={cur.prompt_suffix ?? ''} onChange={(e) => set('prompt_suffix', e.target.value)} /></label>
          <label>Hướng dẫn cho nhân viên <textarea rows={2} value={cur.note ?? ''} onChange={(e) => set('note', e.target.value)} /></label>
          <label className="inline small"><input type="checkbox" checked={!!cur.end_frame} onChange={(e) => set('end_frame', e.target.checked)} /> Mặc định kèm ảnh cuối</label>
          <label className="inline small"><input type="checkbox" checked={!!cur.ref_clip} onChange={(e) => set('ref_clip', e.target.checked)} /> Mặc định kèm clip tham chiếu</label>
          <label className="inline small"><input type="checkbox" checked={!!cur.lipsync} onChange={(e) => set('lipsync', e.target.checked)} /> Công cụ có hát nhép</label>
          <div className="row-end">
            {cur.id && <button className="danger ghost" onClick={() => confirm(`Xóa preset “${cur.name}”?`) && save({ delete: true }).then(() => setCur(list[0]))}>Xóa</button>}
            <button className="primary" onClick={() => save()}>Lưu preset</button>
          </div>
        </div>
      </div>
    </Modal>
  )
}

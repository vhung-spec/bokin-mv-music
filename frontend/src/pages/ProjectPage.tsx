import { useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { api, onSaveStatus, saveStatus } from '../api'
import { ACTIVE, Ctx, clipOn, type ProjectCtx } from '../project'
import type { ProjectState, Settings } from '../types'
import { PlaybackProvider, usePlayback, useToast } from '../util'
import StepSong from '../steps/StepSong'
import StepStory from '../steps/StepStory'
import Editor from '../editor/Editor'
import ReviewArea from '../editor/ReviewArea'
import AssignArea from '../editor/AssignArea'
import ArcPanel from '../editor/ArcPanel'
import StepExport from '../steps/StepExport'
import StepHandoff from '../steps/StepHandoff'
import JobsPanel from '../components/JobsPanel'
import CommentsPanel from '../components/CommentsPanel'
import { UserMenu, useAuth } from '../auth'

/** 1.4: 7 bước cũ gom thành 5 khu vực. Đường dẫn cũ (#/p/…/canh, /anh, /xem-thu, /chuyen-dong…) vẫn mở đúng chỗ. */
export const AREAS_CLIP = [
  { key: 'bai-hat', n: 1, label: 'Bài hát & ca sĩ', short: 'Bài hát', old: 'B1' },
  { key: 'kich-ban', n: 2, label: 'Kịch bản & phân cảnh', short: 'Kịch bản', old: 'B2–B3' },
  { key: 'duyet', n: 3, label: 'Ảnh & duyệt toàn bài', short: 'Duyệt ảnh', old: 'B4–B5' },
  { key: 'giao-viec', n: 4, label: 'Giao việc & nhận clip', short: 'Giao clip', old: 'B6' },
  { key: 'xuat', n: 5, label: 'Kiểm tra & xuất MV', short: 'Xuất MV', old: 'B7' },
]
/** 1.5 (mặc định): app chỉ lên ý tưởng + tạo ảnh -> 4 khu vực, khu cuối là Bàn giao (gói ảnh + prompt + nhạc, bộ Premiere ảnh tĩnh). */
export const AREAS_IMAGES = [
  ...AREAS_CLIP.slice(0, 3),
  { key: 'ban-giao', n: 4, label: 'Bàn giao (gói ảnh & Premiere)', short: 'Bàn giao', old: 'B6–B7' },
]
export const areasFor = (clip: boolean) => (clip ? AREAS_CLIP : AREAS_IMAGES)
export const LEGACY: Record<string, [string, string]> = {
  'cach-ke': ['kich-ban', 'cach-ke'], canh: ['kich-ban', 'canh'], anh: ['duyet', ''], 'xem-thu': ['duyet', 'ca-bai'], 'chuyen-dong': ['giao-viec', ''],
}
export function resolveArea(step: string, sub: string, clip = false): [string, string] {
  if (LEGACY[step]) [step, sub] = [LEGACY[step][0], sub || LEGACY[step][1]]
  if (!clip && (step === 'giao-viec' || step === 'xuat')) return ['ban-giao', '']
  if (clip && step === 'ban-giao') return ['xuat', '']
  return [areasFor(clip).some((a) => a.key === step) ? step : 'bai-hat', sub]
}

function SaveIndicator() {
  const [, force] = useState(0)
  useEffect(() => onSaveStatus(() => force((x) => x + 1)), [])
  const { pending, lastSaved } = saveStatus()
  return (
    <span className={`save ${pending ? 'saving' : ''}`}>
      {pending ? 'Đang lưu…' : lastSaved ? `Đã lưu ${lastSaved.toLocaleTimeString('vi-VN')}` : 'Tự động lưu'}
    </span>
  )
}

export default function ProjectPage({ pid, step, sub = '' }: { pid: string; step: string; sub?: string }) {
  const [state, setState] = useState<ProjectState | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)
  const [settingsTried, setSettingsTried] = useState(false)  // chờ cấu hình để biết bố cục 4 hay 5 khu vực (1.5)
  const [err, setErr] = useState('')
  const toast = useToast()

  const refresh = useCallback(async () => {
    try {
      setState(await api.project(pid))
    } catch (e: any) {
      setErr(e.message)
    }
  }, [pid])

  useEffect(() => {
    refresh()
    api.settings().then(setSettings).catch(() => {}).finally(() => setSettingsTried(true))
  }, [refresh])

  if (err) return <div className="center-msg error">{err} — <a href="#/">về trang chủ</a></div>
  if (!state || !settingsTried) return <div className="center-msg muted">Đang mở dự án…</div>
  return (
    <PlaybackProvider src={state.project.audio?.url ?? null}>
      <ProjectInner state={state} setState={setState} settings={settings} refresh={refresh} step={step} sub={sub} toast={toast} />
    </PlaybackProvider>
  )
}

function ProjectInner(props: {
  state: ProjectState
  setState: React.Dispatch<React.SetStateAction<ProjectState | null>>
  settings: Settings | null
  refresh: () => Promise<void>
  step: string
  sub: string
  toast: ReturnType<typeof useToast>
}) {
  const { state, settings, refresh, toast } = props
  const clip = clipOn(settings)
  const AREAS = areasFor(clip)
  const [area, sub] = resolveArea(props.step, props.sub, clip)
  const setState = props.setState as (s: ProjectState) => void
  // chỉ cập nhật danh sách tác vụ, không ghi đè dữ liệu dự án mới hơn
  const setJobsOnly = (jobs: ProjectState['jobs']) => props.setState((prev) => (prev ? { ...prev, jobs } : prev))
  const pid = state.project.id
  const pb = usePlayback()
  const [selected, setSelected] = useState<string | null>(() => sessionStorage.getItem(`sel:${pid}`))
  const [jobsOpen, setJobsOpen] = useState(false)
  const [notesOpen, setNotesOpen] = useState(false)
  const auth = useAuth()
  const openNotes = (state.comments ?? []).filter((c) => c.status === 'open').length
  const known = useRef<Record<string, string>>({})
  const [pollTick, setPollTick] = useState(0)

  // ---------------- theo dõi tác vụ (khôi phục sau khi tải lại trang)
  const active = state.jobs.filter((j) => ACTIVE.includes(j.status))
  useEffect(() => {
    for (const j of state.jobs) if (!known.current[j.id]) known.current[j.id] = j.status
  }, [state.jobs])
  useEffect(() => {
    if (!active.length && !pollTick) return
    let stop = false
    const iv = setInterval(async () => {
      try {
        const jobs = await api.jobs(pid)
        let changed = false
        for (const j of jobs) {
          const prev = known.current[j.id] ?? j.status // job do trang này tạo đã được ghi 'queued' trong run()
          if (ACTIVE.includes(prev) && !ACTIVE.includes(j.status)) {
            changed = true
            if (j.status === 'succeeded') toast(j.message || 'Xong', 'ok')
            else if (j.status === 'failed') toast(`Lỗi: ${j.error || j.message}`, 'error')
            else if (j.status === 'unknown') toast(j.message || 'Chưa rõ trạng thái tác vụ', 'error')
          }
          known.current[j.id] = j.status
        }
        if (stop) return
        if (changed) setState(await api.project(pid))
        else setJobsOnly(jobs)
        if (!jobs.some((j) => ACTIVE.includes(j.status))) setPollTick(0)
      } catch {
        /* thử lại lần sau */
      }
    }, 1500)
    return () => {
      stop = true
      clearInterval(iv)
    }
  }, [active.length, pollTick, pid, state])

  const ctx: ProjectCtx = useMemo(() => {
    const scenes = state.scenes
    const scene = scenes.find((s) => s.id === selected) ?? null
    return {
      pid,
      state,
      settings,
      setState,
      refresh,
      run: async (p, okMsg) => {
        try {
          const r: any = await p
          if (r && r.project && r.scenes) setState(r)
          if (r && r.kind && r.id && !known.current[r.id]) known.current[r.id] = 'queued'
          if (r && Array.isArray(r.jobs)) for (const j of r.jobs) if (!known.current[j.id]) known.current[j.id] = 'queued'
          if (r && (r.jobs || r.kind)) setPollTick((x) => x + 1)
          if (okMsg) toast(okMsg, 'ok')
          return r
        } catch (e: any) {
          toast(e.message, 'error')
          if (e.status === 409) refresh()  // người khác vừa đổi: tải lại để xem phiên bản mới nhất
          return undefined
        }
      },
      selected,
      select: (sid, seek = true) => {
        setSelected(sid)
        if (sid) sessionStorage.setItem(`sel:${pid}`, sid)
        const s = scenes.find((x) => x.id === sid)
        if (s && seek) pb.seek(s.start + 0.001)
      },
      scene,
      duration: state.project.audio?.duration ?? (scenes.length ? scenes[scenes.length - 1].end : 0),
      jobsFor: (sceneId, kinds) =>
        state.jobs.filter((j) => (sceneId === null || j.scene_id === sceneId) && (!kinds || kinds.includes(j.kind))),
      watchJobs: () => setPollTick((x) => x + 1),
    }
  }, [state, settings, selected, pid, refresh, setState, toast, pb])

  const sc = state.scenes
  const rv = state.review
  const done: Record<string, boolean> = {
    'bai-hat': !!state.project.audio && state.project.lyrics.lines.length > 0,
    'kich-ban': sc.length > 0 && sc.every((s) => s.data.desc?.action),
    duyet: rv?.state === 'da_duyet',
    'giao-viec': sc.length > 0 && sc.every((s) => s.approved_clip_id || s.data.hold_still),
    xuat: state.exports.some((e) => e.kind === 'final'),
    'ban-giao': state.exports.some((e) => e.kind === 'premiere'),
  }
  const badge: Record<string, string> = {
    duyet: rv?.state === 'da_duyet_co_thay_doi' ? `${Object.keys(rv.scenes).length} đổi` : rv?.state === 'can_sua' ? 'cần sửa' : '',
  }
  const openFixes = (state.comments ?? []).filter((c) => c.status === 'open' && c.kind === 'fix').length
  if (openFixes) badge.duyet = `${openFixes} cần sửa`

  return (
    <Ctx.Provider value={ctx}>
      <div className={`app ${auth.canEdit ? '' : 'read-only'}`}>
        <header className="topbar">
          <a className="brand" href="#/" title="Về danh sách dự án"><span className="logo">▶</span> BOKIN MV Studio</a>
          <div className="proj-name">{state.project.name}</div>
          <nav className="steps areas">
            {AREAS.map((s) => (
              <a key={s.key} href={`#/p/${pid}/${s.key}`} className={`step ${s.key === area ? 'active' : ''} ${done[s.key] ? 'done' : ''}`} title={`${s.label} (bước ${s.old} cũ)`}>
                <span className="n">{done[s.key] ? '✓' : s.n}</span>
                <span className="lbl">{s.label}</span>
                <span className="lbl-short">{s.short}</span>
                {badge[s.key] && <span className="area-badge">{badge[s.key]}</span>}
              </a>
            ))}
          </nav>
          <SaveIndicator />
          <a className="btn ghost small" href={`/api/projects/${pid}/bundle`} title="Tải gói .bokin.zip để mở lại dự án ở máy khác">Đóng gói</a>
          <button className={`jobs-btn ${openNotes ? 'busy' : ''}`} onClick={() => { setNotesOpen(true); setJobsOpen(false) }} title="Góp ý theo mốc thời gian và nhật ký thao tác">
            Góp ý {openNotes ? `(${openNotes})` : ''}
          </button>
          <button className={`jobs-btn ${active.length ? 'busy' : ''}`} onClick={() => { setJobsOpen(true); setNotesOpen(false) }}>
            Tác vụ {active.length ? `(${active.length} đang chạy)` : ''}
          </button>
          <UserMenu compact />
        </header>
        {!auth.canEdit && (
          <div className="ro-banner">Bạn đang ở vai trò <b>Người duyệt</b>: xem, nghe và góp ý theo mốc thời gian (nút “Góp ý”). Các thao tác sửa sẽ bị máy chủ từ chối.</div>
        )}
        <div className="content">
          {area === 'bai-hat' && <StepSong />}
          {area === 'kich-ban' && <ScriptArea sub={sub} />}
          {area === 'duyet' && <ReviewArea sub={sub} />}
          {clip && area === 'giao-viec' && <AssignArea sub={sub} />}
          {clip && area === 'xuat' && <StepExport />}
          {!clip && area === 'ban-giao' && <StepHandoff />}
        </div>
        {jobsOpen && <JobsPanel onClose={() => setJobsOpen(false)} />}
        {notesOpen && <CommentsPanel onClose={() => setNotesOpen(false)} />}
      </div>
    </Ctx.Provider>
  )
}

/** Khu vực 2: cách kể + hồ sơ hình ảnh, rồi chia cảnh / chọn phương án từng cảnh. */
function ScriptArea({ sub }: { sub: string }) {
  const ctx = useContext(Ctx)!
  const hasArc = !!(ctx.state.project.story as any).arc?.items?.length
  const tab = sub === 'canh' || sub === 'dien-bien' ? sub
    : (!sub && ctx.state.project.story.chosen && ctx.state.scenes.length) ? (hasArc ? 'canh' : 'dien-bien') : 'cach-ke'
  return (
    <div className="area-split">
      <div className="subtabs">
        <a className={tab === 'cach-ke' ? 'on' : ''} href={`#/p/${ctx.pid}/kich-ban/cach-ke`}>① Cách kể & hồ sơ hình ảnh</a>
        <a className={tab === 'dien-bien' ? 'on' : ''} href={`#/p/${ctx.pid}/kich-ban/dien-bien`}>② Diễn biến cảm xúc{hasArc ? ' ✓' : ''}</a>
        <a className={tab === 'canh' ? 'on' : ''} href={`#/p/${ctx.pid}/kich-ban/canh`}>③ Chia cảnh & phương án từng cảnh</a>
      </div>
      {tab === 'cach-ke' ? <StepStory /> : tab === 'dien-bien' ? <ArcPanel /> : <Editor mode="canh" />}
    </div>
  )
}

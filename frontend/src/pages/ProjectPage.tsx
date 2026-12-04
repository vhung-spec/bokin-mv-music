import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, onSaveStatus, saveStatus } from '../api'
import { ACTIVE, Ctx, type ProjectCtx } from '../project'
import type { ProjectState, Settings } from '../types'
import { PlaybackProvider, usePlayback, useToast } from '../util'
import StepSong from '../steps/StepSong'
import StepStory from '../steps/StepStory'
import Editor from '../editor/Editor'
import StepExport from '../steps/StepExport'
import JobsPanel from '../components/JobsPanel'
import CommentsPanel from '../components/CommentsPanel'
import { UserMenu, useAuth } from '../auth'

export const STEPS = [
  { key: 'bai-hat', n: 1, label: 'Bài hát' },
  { key: 'cach-ke', n: 2, label: 'Cách kể' },
  { key: 'canh', n: 3, label: 'Chọn cảnh' },
  { key: 'anh', n: 4, label: 'Tạo & duyệt ảnh' },
  { key: 'xem-thu', n: 5, label: 'Xem thử' },
  { key: 'chuyen-dong', n: 6, label: 'Làm chuyển động' },
  { key: 'xuat', n: 7, label: 'Xuất MV' },
]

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

export default function ProjectPage({ pid, step }: { pid: string; step: string }) {
  const [state, setState] = useState<ProjectState | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)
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
    api.settings().then(setSettings).catch(() => {})
  }, [refresh])

  if (err) return <div className="center-msg error">{err} — <a href="#/">về trang chủ</a></div>
  if (!state) return <div className="center-msg muted">Đang mở dự án…</div>
  return (
    <PlaybackProvider src={state.project.audio?.url ?? null}>
      <ProjectInner state={state} setState={setState} settings={settings} refresh={refresh} step={step} toast={toast} />
    </PlaybackProvider>
  )
}

function ProjectInner(props: {
  state: ProjectState
  setState: React.Dispatch<React.SetStateAction<ProjectState | null>>
  settings: Settings | null
  refresh: () => Promise<void>
  step: string
  toast: ReturnType<typeof useToast>
}) {
  const { state, settings, refresh, step, toast } = props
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

  const stepDef = STEPS.find((s) => s.key === step) ?? STEPS[0]
  const sc = state.scenes
  const done: Record<string, boolean> = {
    'bai-hat': !!state.project.audio && state.project.lyrics.lines.length > 0,
    'cach-ke': !!state.project.story.chosen,
    canh: sc.length > 0 && sc.every((s) => s.data.desc?.action),
    anh: sc.length > 0 && sc.every((s) => s.approved_image_id),
    'xem-thu': false,
    'chuyen-dong': sc.length > 0 && sc.every((s) => s.approved_clip_id || s.data.hold_still),
    xuat: state.exports.some((e) => e.kind === 'final'),
  }

  return (
    <Ctx.Provider value={ctx}>
      <div className={`app ${auth.canEdit ? '' : 'read-only'}`}>
        <header className="topbar">
          <a className="brand" href="#/" title="Về danh sách dự án"><span className="logo">▶</span> BOKIN MV Studio</a>
          <div className="proj-name">{state.project.name}</div>
          <nav className="steps">
            {STEPS.map((s) => (
              <a key={s.key} href={`#/p/${pid}/${s.key}`} className={`step ${s.key === stepDef.key ? 'active' : ''} ${done[s.key] ? 'done' : ''}`} title={s.label}>
                <span className="n">{done[s.key] ? '✓' : s.n}</span>
                <span className="lbl">{s.label}</span>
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
          {stepDef.key === 'bai-hat' && <StepSong />}
          {stepDef.key === 'cach-ke' && <StepStory />}
          {['canh', 'anh', 'xem-thu', 'chuyen-dong'].includes(stepDef.key) && <Editor mode={stepDef.key as any} />}
          {stepDef.key === 'xuat' && <StepExport />}
        </div>
        {jobsOpen && <JobsPanel onClose={() => setJobsOpen(false)} />}
        {notesOpen && <CommentsPanel onClose={() => setNotesOpen(false)} />}
      </div>
    </Ctx.Provider>
  )
}

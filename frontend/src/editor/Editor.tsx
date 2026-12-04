import { useEffect, useState } from 'react'
import { api, newKey } from '../api'
import Player from '../components/Player'
import SceneStrip from '../components/SceneStrip'
import Timeline from '../components/Timeline'
import MotionDialog from '../components/MotionDialog'
import FlowBoard from '../components/FlowBoard'
import LipsyncReview from '../components/LipsyncReview'
import { useProject } from '../project'
import { ProviderSelect, usePlayback } from '../util'
import Inspector from './Inspector'
import ViewToggle, { useView } from '../components/ViewToggle'

type Mode = 'canh' | 'anh' | 'xem-thu' | 'chuyen-dong'

export default function Editor({ mode }: { mode: Mode }) {
  const ctx = useProject()
  const pb = usePlayback()
  const { state } = ctx
  const [checked, setChecked] = useState<string[]>([])
  const [motionFor, setMotionFor] = useState<string[] | null>(null)
  const [view, setView] = useView(ctx.pid, mode, mode === 'canh' ? 'timeline' : 'bang')

  useEffect(() => {
    if (!ctx.selected && state.scenes.length) ctx.select(state.scenes[0].id, false)
  }, [state.scenes.length])

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      if (e.code === 'Space') {
        e.preventDefault()
        pb.toggle()
      }
    }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [pb])

  const noScenes = state.scenes.length === 0
  return (
    <div className={`editor mode-${mode} view-${view}`}>
      <div className="ed-toolbar">
        {mode === 'canh' && <SceneToolbar />}
        {mode === 'anh' && <ImageToolbar />}
        {mode === 'xem-thu' && <PreviewToolbar />}
        {mode === 'chuyen-dong' && (
          <MotionToolbar checked={checked} setChecked={setChecked} onGenerate={(ids) => setMotionFor(ids)} />
        )}
      </div>
      {noScenes ? (
        <div className="empty-state">
          <h3>Chưa có cảnh</h3>
          <p className="muted">
            {state.project.audio ? 'Bấm "Chia cảnh theo nhạc" ở trên để app gợi ý điểm cắt theo lời và nhịp.' : 'Chưa có nhạc: bạn vẫn có thể phác thảo cảnh trước rồi gắn thời gian khi có nhạc.'}
          </p>
        </div>
      ) : (
        <div className="ed-main">
          <div className="ed-left">
            <Player preferClips={mode === 'chuyen-dong'} />
          </div>
          <div className="ed-right">
            <Inspector mode={mode} onMotion={(ids) => setMotionFor(ids)} />
          </div>
        </div>
      )}
      <div className="ed-bottom">
        <div className="ed-bottom-head"><ViewToggle view={view} setView={setView} /></div>
        {view === 'timeline' && <Timeline mode="scenes" />}
        <SceneStrip mode={mode} checked={checked} setChecked={setChecked} board={view === 'bang'} />
      </div>
      {motionFor && <MotionDialog sceneIds={motionFor} onClose={() => setMotionFor(null)} />}
    </div>
  )
}

function SceneToolbar() {
  const ctx = useProject()
  const providers = ctx.settings?.providers.script ?? []
  const [prov, setProv] = useState('')
  const [count, setCount] = useState<number | ''>('')
  const [n, setN] = useState(3)
  useEffect(() => {
    if (!prov && providers.length) setProv((providers.find((p) => p.default && p.available) ?? providers.find((p) => p.available) ?? providers[0]).name)
  }, [providers.length])
  const hasAudio = !!ctx.state.project.audio
  const busy = ctx.jobsFor(null, ['script_scenes']).some((j) => ['queued', 'running'].includes(j.status))
  return (
    <>
      {hasAudio ? (
        <>
          <label className="inline small">Số cảnh <input type="number" min={2} max={80} placeholder="tự động" value={count} onChange={(e) => setCount(e.target.value ? +e.target.value : '')} style={{ width: 80 }} /></label>
          <button
            onClick={() => {
              if (ctx.state.scenes.length && !confirm('Chia lại sẽ thay toàn bộ cảnh hiện tại (ảnh/clip cũ vẫn lưu trong lịch sử). Tiếp tục?')) return
              ctx.run(api.segment(ctx.pid, count || null), 'Đã chia cảnh theo nhạc')
            }}
          >
            Chia cảnh theo nhạc
          </button>
          {ctx.state.scenes.some((s) => s.label === 'Cảnh phác thảo') && <button onClick={() => ctx.run(api.fitAudio(ctx.pid), 'Đã gắn thời gian theo nhạc')}>Gắn thời gian theo nhạc</button>}
        </>
      ) : (
        <button onClick={() => ctx.run(api.draftScenes(ctx.pid, 6, 5), 'Đã tạo 6 cảnh phác thảo')}>Phác thảo 6 cảnh (chưa có nhạc)</button>
      )}
      <span className="sep" />
      <ProviderSelect list={providers} value={prov} onChange={setProv} />
      <label className="inline small">Phương án/cảnh <select value={n} onChange={(e) => setN(+e.target.value)}><option>2</option><option>3</option></select></label>
      <button
        className="primary"
        disabled={busy || !ctx.state.scenes.length}
        onClick={() => ctx.run(api.script(ctx.pid, 'scenes', { provider: prov, idempotency_key: newKey(), n }), 'Đang gợi ý cảnh…')}
      >
        {busy ? 'Đang gợi ý…' : 'Gợi ý cảnh cho toàn MV'}
      </button>
      {!ctx.state.project.story.chosen && <span className="warn small">Chưa chốt cách kể ở bước 2 — gợi ý sẽ kém mạch lạc.</span>}
    </>
  )
}

export function ImageToolbar() {
  const ctx = useProject()
  const providers = ctx.settings?.providers.image ?? []
  const [prov, setProv] = useState('')
  useEffect(() => {
    if (!prov && providers.length) setProv((providers.find((p) => p.default && p.available) ?? providers.find((p) => p.available) ?? providers[0]).name)
  }, [providers.length])
  const missing = ctx.state.scenes.filter((s) => !s.images.length && (s.data.desc?.action || s.data.image_prompt))
  const approved = ctx.state.scenes.filter((s) => s.approved_image_id).length
  const manual = providers.find((p) => p.name === prov)?.manual
  const [board, setBoard] = useState(false)
  return (
    <>
      <ProviderSelect list={providers} value={prov} onChange={setProv} />
      {manual ? (
        <button className="primary" onClick={() => setBoard(true)}>Làm ảnh trong Google Flow ({ctx.state.scenes.length - approved} cảnh chưa duyệt)…</button>
      ) : (
        <button
          className="primary"
          disabled={!missing.length}
          onClick={async () => {
            const k = newKey()
            for (const s of missing) await ctx.run(api.genImages(ctx.pid, s.id, { provider: prov, count: 1, idempotency_key: `${k}:${s.id}` }))
            ctx.watchJobs()
          }}
        >
          Tạo ảnh cho {missing.length} cảnh chưa có ảnh
        </button>
      )}
      {!manual && <button onClick={() => setBoard(true)} title="Làm ảnh trong Google Flow bằng credit gói rồi nhập về">Google Flow…</button>}
      {board && <FlowBoard mode="image" onClose={() => setBoard(false)} />}
      <QaButton />
      <span className="muted small">Đã duyệt {approved}/{ctx.state.scenes.length} ảnh. Dải cảnh bên dưới giúp phát hiện đổi mặt, đổi áo, lệch màu.</span>
    </>
  )
}

function PreviewToolbar() {
  const ctx = useProject()
  const pb = usePlayback()
  const draftJobs = ctx.jobsFor(null, ['export']).filter((j) => j.request?.kind === 'draft' && ['queued', 'running'].includes(j.status))
  const lastDraft = ctx.state.exports.find((e) => e.kind === 'draft')
  const unapproved = ctx.state.scenes.filter((s) => !s.approved_image_id).length
  return (
    <>
      <button className="primary" onClick={() => { pb.seek(0); pb.play() }}>▶ Phát toàn bài từ đầu</button>
      <button disabled={draftJobs.length > 0} onClick={() => ctx.run(api.exportJob(ctx.pid, 'draft', newKey()), 'Đang xuất MP4 nháp…')}>
        {draftJobs.length ? 'Đang xuất nháp…' : 'Xuất MP4 nháp (ảnh tĩnh, 720p)'}
      </button>
      {lastDraft && <a className="btn ghost" href={lastDraft.url} target="_blank">Mở bản nháp mới nhất</a>}
      <span className="muted small">
        Duyệt câu chuyện và nhịp chuyển cảnh ở đây trước khi làm chuyển động. {unapproved ? `${unapproved} cảnh chưa duyệt ảnh.` : 'Tất cả cảnh đã duyệt ảnh.'}
      </span>
    </>
  )
}

function MotionToolbar({ checked, setChecked, onGenerate }: { checked: string[]; setChecked: (x: string[]) => void; onGenerate: (ids: string[]) => void }) {
  const ctx = useProject()
  const ready = ctx.state.scenes.filter((s) => s.approved_image_id && !s.data.hold_still)
  const noClip = ready.filter((s) => !s.approved_clip_id)
  const [flowOpen, setFlowOpen] = useState(false)
  const [review, setReview] = useState(false)
  const sung = ctx.state.scenes.filter((s) => s.data.section === 'hat')
  const appGen = ctx.settings?.video_generation === true
  const packIds = (checked.length ? ready.filter((s) => checked.includes(s.id)) : ready).map((s) => s.id)
  return (
    <>
      <button onClick={() => setChecked(ready.map((s) => s.id))}>Chọn mọi cảnh đã duyệt ảnh ({ready.length})</button>
      <button onClick={() => setChecked(noClip.map((s) => s.id))}>Chọn cảnh chưa có clip ({noClip.length})</button>
      <button className="ghost" onClick={() => setChecked([])}>Bỏ chọn</button>
      {appGen ? (
        <button className="primary" disabled={!checked.length} onClick={() => onGenerate(checked)}>
          Tạo chuyển động cho {checked.length} cảnh…
        </button>
      ) : packIds.length ? (
        <a className="btn primary" href={api.flowPackUrl(ctx.pid, packIds, 'video')} download
          title="Ảnh khung đầu đã duyệt + đoạn nhạc / giọng đúng mốc + chỉ dẫn chuyển động + bảng Excel cho người làm">
          Tải gói làm chuyển động ({packIds.length} cảnh)
        </a>
      ) : (
        <button className="primary" disabled>Tải gói làm chuyển động (chưa có cảnh duyệt ảnh)</button>
      )}
      <button onClick={() => setFlowOpen(true)}
        title={appGen ? 'Làm tay bằng Google Flow / Kling / Runway… rồi kéo clip về' : 'Kéo clip nhân viên đã làm (mọi công cụ) vào — app gắn đúng cảnh theo mã lượt'}>
        {appGen ? `Làm tay / Google Flow${checked.length ? ` (${checked.length} cảnh)` : ''}…` : `Nhập clip đã làm${checked.length ? ` (${checked.length} cảnh)` : ''}…`}
      </button>
      <QaButton />
      <span className="muted small">
        {appGen
          ? 'Clip luôn được tạo từ đúng tệp ảnh đã duyệt. Cảnh "giữ ảnh tĩnh" sẽ bỏ qua.'
          : <>App không tự tạo video: nhân viên làm chuyển động bằng công cụ của mình theo gói, rồi <b>nhập clip</b> về theo mã lượt
            — hoặc xuất <b>bộ Premiere</b> (bước Xuất) và thay ảnh tĩnh bằng clip. Cảnh chưa có clip được xuất bằng ảnh tĩnh.</>}
      </span>
      {sung.length > 0 && <button onClick={() => setReview(true)}>Duyệt hát nhép ({sung.filter((s) => (s.data.lipsync_review as any)?.approved).length}/{sung.length})</button>}
      {flowOpen && <FlowBoard mode="video" sceneIds={checked.length ? checked : undefined} onClose={() => setFlowOpen(false)} />}
      {review && <LipsyncReview onClose={() => setReview(false)} />}
    </>
  )
}

export function QaButton() {
  const ctx = useProject()
  const busy = ctx.jobsFor(null, ['qa']).some((j) => ['queued', 'running'].includes(j.status))
  const n = ctx.state.scenes.reduce((t, s) => t + (s.data.qa?.warnings?.length ?? 0), 0)
  return (
    <button disabled={busy} title="Đếm khuôn mặt (thừa người), so gương mặt với ảnh tham chiếu, tìm khung đen / đứng hình trong clip"
      onClick={() => ctx.run(api.runQa(ctx.pid, newKey()), 'Đang kiểm tra chất lượng…')}>
      {busy ? 'Đang kiểm tra…' : `Kiểm tra chất lượng${n ? ` (${n} cảnh báo)` : ''}`}
    </button>
  )
}

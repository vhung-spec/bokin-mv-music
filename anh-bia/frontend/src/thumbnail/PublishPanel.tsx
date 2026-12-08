/** "Phiên bản & đăng": cỡ xuất, "Xuất 3 tông màu", danh sách phiên bản đã xuất, "Đặt làm ảnh bìa YouTube" (hộp xác
 *  nhận riêng: kênh đã cấp quyền, video đích, ảnh phiên bản sẽ đặt — xem trước rồi mới đăng). */
import { useEffect, useRef, useState } from 'react'
import { Modal, timeAgo, useToast } from '../util'
import { thumbApi } from './thumbApi'
import type { ThumbRecord, ThumbVersion, YtPreview } from './thumbApi'

const kb = (n: number) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(2)} MB` : `${Math.round(n / 1024)} KB`)

interface Props {
  rec: ThumbRecord
  ro: boolean
  size: 1920 | 1280
  setSize: (s: 1920 | 1280) => void
  busy: string
  canExport: boolean
  onExport3: () => void
  onDuplicate: () => void
  onRec: (r: ThumbRecord) => void
  onClose: () => void
}

export default function PublishPanel({ rec, ro, size, setSize, busy, canExport, onExport3, onDuplicate, onRec, onClose }: Props) {
  const [yt, setYt] = useState<{ configured: boolean; status: string } | null>(null)
  const [ytFor, setYtFor] = useState<number | null>(null)
  const root = useRef<HTMLDivElement>(null)
  useEffect(() => {
    thumbApi.youtubeStatus().then(setYt).catch(() => setYt(null))
  }, [])
  useEffect(() => {
    if (ytFor !== null) return
    const down = (e: MouseEvent) => {
      const t = e.target as HTMLElement
      if (!root.current?.contains(t) && !t.closest('.publish-toggle')) onClose()
    }
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && !e.isComposing && onClose()
    document.addEventListener('mousedown', down)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('mousedown', down)
      document.removeEventListener('keydown', esc)
    }
  }, [ytFor, onClose])
  const vs = [...rec.versions].reverse()
  return (
    <div className="publish-pop" ref={root} role="dialog" aria-label="Phiên bản và đăng">
      {!ro && (
        <section>
          <h4>Xuất</h4>
          <div className="row">
            <span className="lbl">Cỡ ảnh</span>
            <div className="seg">
              <button aria-pressed={size === 1920} className={size === 1920 ? 'on' : ''} onClick={() => setSize(1920)}>1920×1080</button>
              <button aria-pressed={size === 1280} className={size === 1280 ? 'on' : ''} onClick={() => setSize(1280)}>1280×720</button>
            </div>
          </div>
          <div className="row">
            <button className="small" disabled={!!busy || !canExport} onClick={onExport3}
              title="3 phiên bản tím / xanh / vàng để thử A/B (Thử nghiệm & So sánh trong YouTube Studio). Thiết kế đang dùng giữ nguyên tông.">
              {busy === 'export3' ? 'Đang xuất 3 tông…' : 'Xuất 3 tông màu (thử A/B)'}</button>
            <button className="ghost small" onClick={onDuplicate} title="Tạo bản sao để làm biến thể khác">Nhân bản ảnh bìa</button>
          </div>
          <p className="muted small">JPG ≤ 2 MB, đúng 16:9 — đạt yêu cầu ảnh bìa YouTube.</p>
        </section>
      )}
      <section>
        <h4>Phiên bản đã xuất ({vs.length})</h4>
        {vs.length ? (
          <ul className="versions">
            {vs.map((v) => (
              <li key={v.n}>
                <a href={v.url} target="_blank" rel="noreferrer"><img src={v.url} alt={`v${v.n}`} /></a>
                <div>
                  <b>v{v.n}</b> <span className="muted small">{v.width}×{v.height} · {kb(v.bytes)}</span>
                  <div className="muted small">{timeAgo(v.created_at)}{v.created_by ? ` · ${v.created_by}` : ''}</div>
                </div>
                <div className="v-actions">
                  <a className="btn small" href={v.download_url} download>Tải</a>
                  {!ro && <button className="small" onClick={() => setYtFor(v.n)} title="Đặt phiên bản này làm ảnh bìa một video YouTube">YouTube…</button>}
                </div>
              </li>
            ))}
          </ul>
        ) : <p className="muted small">Chưa xuất phiên bản nào — bấm "Xuất JPG".</p>}
        {!ro && (
          <p className="muted small">
            {yt?.configured ? 'Đặt ảnh bìa YouTube: bấm "YouTube…" ở phiên bản muốn đặt, kiểm tra kênh / video rồi xác nhận.'
              : `${yt?.status || 'Chưa cấu hình OAuth YouTube'} — tải JPG lên YouTube Studio bằng tay.`}
          </p>
        )}
        {rec.youtube?.length ? <p className="muted small">Đã đặt: {rec.youtube.slice(-3).map((y) => `${y.video_id} (v${y.version})`).join(', ')}</p> : null}
      </section>
      {ytFor !== null && (
        <YoutubeConfirm rec={rec} version={rec.versions.find((v) => v.n === ytFor)!} configured={!!yt?.configured} status={yt?.status ?? ''}
          onDone={(r) => {
            onRec(r)
            setYtFor(null)
          }} onClose={() => setYtFor(null)} />
      )}
    </div>
  )
}

function YoutubeConfirm({ rec, version, configured, status, onDone, onClose }: {
  rec: ThumbRecord; version: ThumbVersion; configured: boolean; status: string; onDone: (r: ThumbRecord) => void; onClose: () => void
}) {
  const toast = useToast()
  const [video, setVideo] = useState('')
  const [n, setN] = useState(version.n)
  const [pv, setPv] = useState<YtPreview | null>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [sure, setSure] = useState(false)
  const v = rec.versions.find((x) => x.n === n) ?? version
  const check = async () => {
    setBusy('check')
    setErr('')
    setPv(null)
    setSure(false)
    try {
      setPv(await thumbApi.youtubePreview(rec.id, video.trim(), n))
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy('')
    }
  }
  const post = async () => {
    if (!pv) return
    setBusy('post')
    try {
      const r = await thumbApi.setYoutube(rec.id, pv.video_id, n)
      toast(`${r.message} (v${n})`, 'ok')
      onDone(r.thumbnail)
    } catch (e: any) {
      setErr(e.message)
    } finally {
      setBusy('')
    }
  }
  const blocked = pv?.same_channel === false
  const unsure = !!pv && !blocked && (pv.same_channel !== true || !pv.video)
  return (
    <Modal title="Đặt làm ảnh bìa YouTube" onClose={onClose} wide>
      {!configured ? <p className="error small">{status || 'Chưa cấu hình OAuth YouTube'} — tải JPG lên YouTube Studio bằng tay.</p> : (
        <div className="yt-confirm">
          <div className="row">
            <label className="grow">Video đích (link hoặc mã)
              <input value={video} autoFocus onChange={(e) => {
                setVideo(e.target.value)
                setPv(null)
              }} onKeyDown={(e) => e.key === 'Enter' && video.trim() && check()} placeholder="https://www.youtube.com/watch?v=…" /></label>
            <label>Phiên bản
              <select value={n} onChange={(e) => {
                setN(Number(e.target.value))
                setPv(null)
              }}>
                {[...rec.versions].reverse().map((x) => <option key={x.n} value={x.n}>v{x.n} · {x.width}×{x.height}</option>)}
              </select></label>
            <button className="primary" disabled={!video.trim() || !!busy} onClick={check}>{busy === 'check' ? 'Đang kiểm tra…' : 'Kiểm tra'}</button>
          </div>
          {err && <p className="error small">{err}</p>}
          {pv && (
            <div className="yt-preview">
              <dl>
                <dt>Kênh đăng</dt>
                <dd>{pv.channel?.title ? <b>{pv.channel.title}</b> : <span className="muted">không đọc được (token chỉ có quyền tải ảnh lên)</span>}
                  {pv.channel?.source === 'config' && <span className="muted small"> (theo cấu hình)</span>}</dd>
                <dt>Video</dt>
                <dd>{pv.video ? <><b>{pv.video.title || pv.video_id}</b><div className="muted small">mã {pv.video_id} · kênh của video: {pv.video.channel_title || 'không rõ'}{pv.video.privacy ? ` · ${pv.video.privacy}` : ''}</div></>
                  : <span className="muted">không đọc được thông tin video {pv.video_id} (video riêng tư hoặc sai mã)</span>}</dd>
              </dl>
              <div className="yt-imgs">
                <figure>
                  {pv.video?.thumbnail ? <img src={pv.video.thumbnail} alt="ảnh bìa hiện tại" onError={(e) => (e.currentTarget.style.visibility = 'hidden')} /> : <div className="yt-noimg">?</div>}
                  <figcaption>Ảnh bìa hiện tại</figcaption>
                </figure>
                <span className="yt-arrow">→</span>
                <figure>
                  <img src={v.url} alt={`phiên bản v${v.n}`} />
                  <figcaption>Sẽ đặt: <b>v{v.n}</b> ({v.width}×{v.height}, {kb(v.bytes)})</figcaption>
                </figure>
              </div>
              {blocked && <p className="error small">⛔ Video này thuộc kênh khác ({pv.video?.channel_title}) — không đặt được ảnh bìa bằng tài khoản kênh "{pv.channel?.title}".</p>}
              {unsure && (
                <label className="inline small warn-box"><input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} />
                  Không xác nhận được video thuộc kênh đã cấp quyền — tôi đã kiểm tra đúng video {pv.video_id}</label>)}
              <div className="row">
                <span className="grow" />
                <button className="ghost" onClick={onClose}>Hủy</button>
                <button className="primary" disabled={!!busy || blocked || (unsure && !sure)} onClick={post}>
                  {busy === 'post' ? 'Đang đặt…' : `Đặt v${v.n} làm ảnh bìa video`}</button>
              </div>
            </div>
          )}
          {!pv && <p className="muted small">Bấm "Kiểm tra" để xem kênh, video và ảnh sẽ đặt trước khi đăng. Chưa đăng gì cho tới khi bấm xác nhận.</p>}
        </div>
      )}
    </Modal>
  )
}

/** "✨ Claude đề xuất": Claude xem ảnh nền + tên bài / ca sĩ / dự án, đưa 3 phương án bố cục chữ đúng phong cách kênh.
 *  Mỗi phương án được vẽ thử bằng chính bộ vẽ của trang (font, hiệu ứng, logo đã duyệt) — bấm là áp dụng, vẫn sửa
 *  tiếp được như thường. Kèm nhận xét ảnh nền + prompt tiếng Anh để tạo lại ảnh nền tốt hơn. */
import { useEffect, useRef, useState } from 'react'
import { useAuth } from '../auth'
import { timeAgo, useToast } from '../util'
import { THEMES, designFonts, ensureFonts } from './engine/brand'
import { TEMPLATE_LABELS } from './engine/design'
import type { Design } from './engine/design'
import { createCanvas, renderDesign } from './engine/render'
import type { Assets } from './engine/render'
import { thumbApi } from './thumbApi'
import type { AiProposal, AiRun, AiStatus, ThumbRecord } from './thumbApi'

/** Phương án của Claude → thiết kế: giữ những gì nhân viên đã làm mà Claude không đụng tới (danh sách bài, cắt ảnh nền,
 *  font dòng nhỏ, gạch hai bên, logo, nền mới); khối chữ về chỗ chuẩn. Hiệu ứng ca sĩ (chữ sau ca sĩ, viền sáng, làm tối
 *  nền) chỉ có khi ảnh bìa đã tách nền — đề xuất cũ không có các trường này thì giữ như đang có. */
export function proposalToDesign(p: AiProposal, cur: Design): Design {
  return {
    ...cur,
    template: p.template,
    side: p.side,
    theme: p.theme,
    fields: {
      ...cur.fields,
      kicker: p.kicker,
      title: p.title_lines,
      singer: p.singer || cur.fields.singer,
      creditLabel: p.credit_label || cur.fields.creditLabel,
      composer: p.composer || cur.fields.composer,
      albumLabel: p.album_label || cur.fields.albumLabel,
      subtitle: p.subtitle || cur.fields.subtitle,
    },
    style: {
      ...cur.style, serif: p.serif_font, script: p.script_font, textScale: p.text_scale, glow: p.glow, shade: p.shade,
      sparkle: p.sparkle, swash: p.swash,
    },
    offset: { x: 0, y: 0 },
    person: {
      ...cur.person,
      behind: p.person_behind ?? cur.person.behind,
      rim: p.rim_light ?? cur.person.rim,
      dim: p.background_dim ?? cur.person.dim,
    },
  }
}

/** Hiệu ứng ca sĩ của một phương án, để ghi dưới tên phương án. */
function personNote(p: AiProposal): string {
  const out: string[] = []
  if (p.person_behind) out.push('chữ sau ca sĩ')
  if (p.rim_light) out.push('viền sáng ca sĩ')
  if (p.background_dim) out.push('tối nền giữ ca sĩ')
  return out.length ? ` · ${out.join(', ')}` : ''
}

interface Props {
  rec: ThumbRecord
  design: Design
  /** ảnh nền, logo, khung mặt, ca sĩ đã tách nền, nền mới — như khung chính */
  assets: Assets
  fontsOk: boolean
  onApply: (d: Design) => void
  onRun: (ai: NonNullable<ThumbRecord['ai']>) => void
}

export default function AiSuggest({ rec, design, assets, fontsOk, onApply, onRun }: Props) {
  const bg = assets.bg
  const toast = useToast()
  const [st, setSt] = useState<AiStatus | null>(null)
  const { isAdmin } = useAuth()
  const [keyIn, setKeyIn] = useState('')
  const [keyBusy, setKeyBusy] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [secs, setSecs] = useState(0)
  const [err, setErr] = useState('')
  const [run, setRun] = useState<AiRun | null>(rec.ai?.last ?? null)
  const [imgs, setImgs] = useState<string[]>([])
  const [applied, setApplied] = useState<number | null>(null)
  const before = useRef<Design | null>(null)
  const designRef = useRef(design)
  designRef.current = design
  const promptEl = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    thumbApi.aiStatus().then(setSt).catch(() => setSt(null))
  }, [])

  useEffect(() => {
    if (!busy) return
    const t0 = Date.now()
    setSecs(0)
    const iv = window.setInterval(() => setSecs(Math.round((Date.now() - t0) / 1000)), 1000)
    return () => window.clearInterval(iv)
  }, [busy])

  // vẽ thử 3 phương án (khung 480×270) trên một canvas ẩn
  useEffect(() => {
    if (!run || !bg || !fontsOk) return
    let dead = false
    const designs = run.result.proposals.map((p) => proposalToDesign(p, designRef.current))
    // mỗi phương án có thể dùng font khác: tải xong mới vẽ
    Promise.all(designs.map((d) => ensureFonts(designFonts(d.style)))).then(() => {
      if (dead) return
      const el = document.createElement('canvas')
      const c = createCanvas(el)
      try {
        setImgs(designs.map((d) => {
          renderDesign(c, d, assets)
          return c.toDataURL({ format: 'jpeg', quality: 0.85, multiplier: 0.375, enableRetinaScaling: false })
        }))
      } catch {
        setImgs([])
      } finally {
        c.dispose()
      }
    })
    return () => {
      dead = true
    }
  }, [run, assets, fontsOk])

  const ask = async () => {
    setBusy(true)
    setErr('')
    try {
      const r = await thumbApi.suggest(rec.id, note.trim() || undefined)
      setRun(r)
      setApplied(null)
      onRun({ last: r, calls: r.calls, cost_usd: r.total_cost_usd })
    } catch (e: any) {
      setErr(e.message)
      toast(e.message, 'error')
    } finally {
      setBusy(false)
    }
  }
  const apply = (i: number) => {
    if (!run) return
    if (applied === null) before.current = designRef.current
    onApply(proposalToDesign(run.result.proposals[i], designRef.current))
    setApplied(i)
  }
  const undo = () => {
    if (before.current) onApply(before.current)
    before.current = null
    setApplied(null)
  }
  const copyPrompt = async () => {
    const text = run?.result.background_prompt ?? ''
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      promptEl.current?.select()
      document.execCommand('copy')
    }
    toast('Đã chép prompt ảnh nền', 'ok')
  }

  const saveKey = async (k: string) => {
    setKeyBusy(true)
    try {
      const r = await thumbApi.saveAiKey(k)
      setSt(r)
      setKeyIn('')
      toast(r.configured ? 'Đã lưu khóa Claude API' : 'Đã xóa khóa Claude API', 'ok')
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setKeyBusy(false)
    }
  }

  const off = st !== null && !st.configured
  const res = run?.result
  return (
    <div className="card ai-card">
      <h3>✨ Claude đề xuất</h3>
      {off ? (
        isAdmin ? (
          <div className="ai-key">
            <p className="muted small">Chưa có khóa Claude API. Tạo khóa ở console.anthropic.com → API Keys rồi dán vào đây (khóa chỉ lưu trên máy chạy app, không hiện lại).</p>
            <div className="row">
              <input type="password" autoComplete="off" value={keyIn} onChange={(e) => setKeyIn(e.target.value)} placeholder="sk-ant-…" />
              <button className="primary" disabled={keyBusy || !keyIn.trim()} onClick={() => saveKey(keyIn)}>Lưu khóa</button>
            </div>
          </div>
        ) : <p className="muted small">{st!.status}. Nhờ quản trị nhập khóa Claude API là dùng được.</p>
      ) : (
        <p className="muted small">Claude xem ảnh nền và tên bài, đưa 3 phương án chữ đúng phong cách kênh. Bấm một phương án để dùng, rồi sửa tiếp như thường.</p>
      )}
      <textarea className="ai-note" rows={2} maxLength={500} value={note} disabled={busy || off}
        onChange={(e) => setNote(e.target.value)}
        placeholder="Ghi chú cho Claude (không bắt buộc): vd. muốn tông ấm, có nêu tên nhạc sĩ, đây là liên khúc…" />
      <div className="row">
        <button className="primary" disabled={busy || off || !bg} onClick={ask}>
          {busy ? `Claude đang xem ảnh… ${secs} giây` : run ? 'Đề xuất lại' : '✨ Đề xuất bố cục'}
        </button>
        {applied !== null && <button className="ghost small" onClick={undo} title="Bỏ phương án vừa chọn, về thiết kế trước đó">↶ Về thiết kế trước</button>}
      </div>
      {busy && <p className="muted small">Thường mất 15–60 giây.</p>}
      {err && !busy && <p className="error small">{err}</p>}

      {res && (
        <>
          {res.image_notes && <p className="small ai-notes">{res.image_notes}</p>}
          <ul className="ai-props">
            {res.proposals.map((p, i) => (
              <li key={i} className={applied === i ? 'on' : ''}>
                <button className="ai-thumb" onClick={() => apply(i)} title="Dùng phương án này">
                  {imgs[i] ? <img src={imgs[i]} alt={p.label} /> : <span className="muted small">…</span>}
                </button>
                <div>
                  <b>{i === 0 ? '★ ' : ''}{p.label}</b>
                  <div className="muted small">{TEMPLATE_LABELS[p.template]} · {THEMES[p.theme].label} · chữ bên {p.side === 'right' ? 'phải' : 'trái'}{personNote(p)}</div>
                  {p.why && <div className="small">{p.why}</div>}
                  <button className="small" disabled={applied === i} onClick={() => apply(i)}>{applied === i ? '✓ Đang dùng' : 'Dùng phương án này'}</button>
                </div>
              </li>
            ))}
          </ul>
          {(res.background_advice || res.background_prompt) && (
            <details className="ai-bg">
              <summary>Nhận xét ảnh nền + prompt tạo lại</summary>
              {res.background_advice && <p className="small">{res.background_advice}</p>}
              {res.background_prompt && (
                <>
                  <textarea ref={promptEl} readOnly rows={4} value={res.background_prompt} />
                  <button className="small" onClick={copyPrompt}>Chép prompt (Google Flow / Gemini)</button>
                </>
              )}
            </details>
          )}
          <p className="muted small">
            {timeAgo(run!.at)}{run!.by ? ` · ${run!.by}` : ''} · {run!.seconds} giây · ~{run!.cost_usd.toFixed(3)} USD
            {rec.ai?.calls ? ` · ảnh bìa này: ${rec.ai.calls} lần, ~${(rec.ai.cost_usd ?? 0).toFixed(3)} USD` : ''}
          </p>
        </>
      )}
      {isAdmin && st?.key_source === 'file' && (
        <details className="ai-bg">
          <summary>Khóa Claude API (đã nhập trong app)</summary>
          <div className="row">
            <input type="password" autoComplete="off" value={keyIn} onChange={(e) => setKeyIn(e.target.value)} placeholder="Khóa mới sk-ant-…" />
            <button className="small" disabled={keyBusy || !keyIn.trim()} onClick={() => saveKey(keyIn)}>Đổi khóa</button>
            <button className="ghost small" disabled={keyBusy} onClick={() => saveKey('')}>Xóa khóa</button>
          </div>
        </details>
      )}
    </div>
  )
}

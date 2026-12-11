/** "✨ Claude đề xuất": Claude xem ảnh nền + tên bài / ca sĩ / dự án, đưa 3 phương án bố cục chữ đúng phong cách kênh.
 *  Mỗi phương án được vẽ thử bằng chính bộ vẽ của trang (font, hiệu ứng, logo đã duyệt) — bấm là áp dụng, vẫn sửa
 *  tiếp được như thường. Kèm nhận xét ảnh nền + prompt tiếng Anh để tạo lại ảnh nền tốt hơn. */
import { useEffect, useRef, useState } from 'react'
import { useAuth } from '../auth'
import { timeAgo, useToast } from '../util'
import { THEMES, designFonts, ensureFonts } from './engine/brand'
import { H, TEMPLATE_LABELS, W, titleText } from './engine/design'
import type { Design } from './engine/design'
import { createCanvas, renderDesign } from './engine/render'
import type { Assets, LayoutInfo, Src } from './engine/render'
import type { Issue } from './engine/checks'
import { autoFix } from './engine/aifix'
import type { Fixed } from './engine/aifix'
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
      tagline: p.tagline ?? cur.fields.tagline,
    },
    style: {
      ...cur.style, serif: p.serif_font, script: p.script_font, textScale: p.text_scale, glow: p.glow, shade: p.shade,
      sparkle: p.sparkle, swash: p.swash,
      caps: p.caps_font ?? cur.style.caps,
      lineGap: p.line_gap ?? cur.style.lineGap,
      ornament: p.ornament ?? cur.style.ornament,
      kickerBelow: p.kicker_below ?? cur.style.kickerBelow,
      dropShadow: p.drop_shadow ?? cur.style.dropShadow,
      outline: p.outline ?? cur.style.outline,
      // dòng nhấn: -1 / tông trùng tông chung = bỏ nhấn; đề xuất cũ không có trường này thì giữ như đang có
      ...(p.accent_line === undefined ? {}
        : p.accent_line >= 0 && p.accent_theme && p.accent_theme !== p.theme ? { accentLine: p.accent_line, accentTheme: p.accent_theme }
          : { accentLine: undefined, accentTheme: undefined }),
    },
    offset: { x: 0, y: 0 },
    moves: {},
    person: {
      ...cur.person,
      behind: p.person_behind ?? cur.person.behind,
      rim: p.rim_light ?? cur.person.rim,
      dim: p.background_dim ?? cur.person.dim,
      // nền vẽ sẵn Claude chọn (chỉ khi đã tách nền): ghép ca sĩ lên nền đó. '' = Claude thấy ảnh gốc đã đẹp → bỏ nền vẽ
      // sẵn đang ghép (nếu có) để hiện đúng ảnh gốc như Claude đã xem; nền nhân viên tự tải lên thì giữ.
      // Đề xuất cũ không có trường này (undefined) thì giữ như đang có.
      // ca sĩ ghép lên nền mới: dời / phóng / lật theo Claude (tỉ lệ khung → điểm ảnh 1280×720)
      ...(p.background_scene ? { swap: true, scene: p.background_scene,
        x: p.person_x === undefined ? cur.person.x : Math.round(p.person_x * W), y: p.person_y === undefined ? cur.person.y : Math.round(p.person_y * H),
        scale: p.person_scale ?? cur.person.scale, flip: p.person_flip ?? cur.person.flip }
        : p.background_scene === '' && cur.person.swap && cur.person.scene !== 'upload' ? { swap: false } : {}),
    },
  }
}

/** Kết quả tự kiểm tra một phương án: đạt / cảnh báo còn lại, và các bước công cụ đã tự sửa. */
function AiCheck({ ev }: { ev: Fixed }) {
  const left = ev.issues.filter((x) => x.level !== 'info')
  return (
    <div className={`small ai-check ${left.length ? 'warn' : 'ok'}`}>
      {left.length ? `⚠ ${left.map((x) => x.text).join('; ')}` : '✓ Đạt kiểm tra (không đè mặt, không chồng dòng, đọc rõ)'}
      {ev.fixed.length > 0 && <span className="muted"> · đã tự sửa: {[...new Set(ev.fixed)].join(', ').toLowerCase()}</span>}
    </div>
  )
}

/** Hiệu ứng ca sĩ của một phương án, để ghi dưới tên phương án. */
function personNote(p: AiProposal): string {
  const out: string[] = []
  if (p.person_behind) out.push('chữ sau ca sĩ')
  if (p.rim_light) out.push('viền sáng ca sĩ')
  if (p.background_dim) out.push('tối nền giữ ca sĩ')
  if (p.background_scene) out.push('nền mới')
  return out.length ? ` · ${out.join(', ')}` : ''
}

/** Giữ chữ đang có (tên bài, ca sĩ, mẫu…), chỉ lấy bố cục / màu / font của phương án — dùng cho đề xuất của bản trước. */
export function proposalLayoutOnly(p: AiProposal, cur: Design): Design {
  const d = proposalToDesign({ ...p, template: cur.template }, cur)
  return { ...d, fields: cur.fields }
}

/** Bản đang mở, để biết đề xuất về sau có còn đúng bản này không. */
export interface Basis {
  bg: string | null
  title: string
  singer: string
  template: string
}
const norm = (s: string | null | undefined) => (s ?? '').normalize('NFC').trim().toLocaleLowerCase('vi')
/** Lý do đề xuất không còn khớp bản đang mở ('' = khớp / không rõ). */
export function staleReason(made: Partial<Basis> | null | undefined, now: Basis): string {
  if (!made) return ''
  const why: string[] = []
  if (made.bg && now.bg && made.bg !== now.bg) why.push('ảnh gốc')
  if ((made.title != null && norm(made.title) !== norm(now.title)) || (made.singer != null && made.singer !== '' && norm(made.singer) !== norm(now.singer))
    // mv ⇄ mv-credit là lựa chọn bố cục của chính các phương án (bấm dùng phương án là đổi) — chỉ đổi sang / khỏi album mới khác
    || (made.template && (made.template === 'album') !== (now.template === 'album'))) why.push('nội dung')
  return why.join(' và ')
}

type Phase = 'idle' | 'sending' | 'queued' | 'segmenting' | 'running' | 'done' | 'error'
const PHASE_TEXT: Record<Phase, string> = {
  idle: '', sending: 'Đang gửi yêu cầu…', queued: 'Đang chờ lượt (máy chủ đang làm đề xuất khác)…',
  segmenting: 'Đang tách nền ca sĩ (để Claude biết chính xác người ở đâu, được đổi nền / dời ca sĩ)…',
  running: 'Claude đang xem ảnh và soạn 3 phương án…', done: 'Đã có đề xuất', error: 'Đề xuất lỗi',
}

interface Props {
  rec: ThumbRecord
  design: Design
  /** ảnh nền, logo, khung mặt, ca sĩ đã tách nền, nền mới — như khung chính */
  assets: Assets
  fontsOk: boolean
  /** bản đang mở (mã ảnh gốc + nội dung) */
  basis: Basis
  onApply: (d: Design) => void
  onRun: (ai: NonNullable<ThumbRecord['ai']>) => void
  /** máy chủ tự tách nền ca sĩ trước khi gửi Claude: báo bản ghi mới (mục cutout) để khung chính tải mặt nạ */
  onCut?: (r: ThumbRecord) => void
  /** bộ kiểm tra của khung chính (chồng dòng, đè mặt / người, ô giờ video…) cho một thiết kế đã vẽ */
  check?: (d: Design, li: LayoutInfo, a: Assets) => Issue[]
  /** ảnh nền vẽ sẵn theo mã (để vẽ thử phương án có nền mới) */
  sceneFor?: (id: string) => Src | null
}

/** Ảnh nền + ca sĩ cho một thiết kế: phương án có nền vẽ sẵn khác nền đang dùng thì vẽ nền đó. */
function assetsFor(d: Design, a: Assets, sceneFor?: (id: string) => Src | null): Assets {
  if (!d.person?.swap || d.person.scene === 'upload' || !sceneFor) return a
  return { ...a, backdrop: sceneFor(d.person.scene) ?? a.backdrop }
}

export default function AiSuggest({ rec, design, assets, fontsOk, basis, onApply, onRun, onCut, check, sceneFor }: Props) {
  const bg = assets.bg
  const toast = useToast()
  const [st, setSt] = useState<AiStatus | null>(null)
  const { isAdmin } = useAuth()
  const [keyIn, setKeyIn] = useState('')
  const [keyBusy, setKeyBusy] = useState(false)
  const [note, setNote] = useState('')
  const [phase, setPhase] = useState<Phase>('idle')
  const [secs, setSecs] = useState(0)
  const [err, setErr] = useState('')
  const [run, setRun] = useState<AiRun | null>(rec.ai?.last ?? null)
  /** bản đề xuất được làm cho: lần gửi trong phiên này = bản lúc bấm; đề xuất cũ đã lưu = basis máy chủ ghi */
  const [made, setMade] = useState<Partial<Basis> | null>((rec.ai?.last?.basis as Partial<Basis>) ?? null)
  const [imgs, setImgs] = useState<string[]>([])
  /** mỗi phương án sau khi tự kiểm tra + tự sửa (thiết kế sẽ áp dụng, cảnh báo còn lại, bước đã sửa) */
  const [evals, setEvals] = useState<Fixed[]>([])
  /** ảnh vẽ thử 640×360 gửi Claude xem lại */
  const reviewImgs = useRef<string[]>([])
  const lastReview = useRef(false)
  const [applied, setApplied] = useState<number | null>(null)
  const designRef = useRef(design)
  designRef.current = design
  const basisRef = useRef(basis)
  basisRef.current = basis
  const promptEl = useRef<HTMLTextAreaElement>(null)
  const alive = useRef(true)
  const busy = phase === 'sending' || phase === 'queued' || phase === 'segmenting' || phase === 'running'
  const stale = run ? staleReason(made, basis) : ''

  useEffect(() => {
    alive.current = true
    thumbApi.aiStatus().then(setSt).catch(() => setSt(null))
    return () => {
      alive.current = false
    }
  }, [])

  useEffect(() => {
    if (!busy) return
    const t0 = Date.now()
    setSecs(0)
    const iv = window.setInterval(() => setSecs(Math.round((Date.now() - t0) / 1000)), 1000)
    return () => window.clearInterval(iv)
  }, [busy])

  // vẽ thử 3 phương án (khung 480×270) trên một canvas ẩn — đề xuất của bản trước: vẽ đúng cách sẽ áp dụng (giữ chữ)
  useEffect(() => {
    if (!run || !bg || !fontsOk) return
    let dead = false
    const designs = run.result.proposals.map((p) => (stale ? proposalLayoutOnly(p, designRef.current) : proposalToDesign(p, designRef.current)))
    // mỗi phương án có thể dùng font khác: tải xong mới vẽ
    Promise.all(designs.map((d) => ensureFonts(designFonts(d.style)))).then(() => {
      if (dead) return
      const el = document.createElement('canvas')
      const c = createCanvas(el)
      try {
        const ev: Fixed[] = [], out: string[] = [], big: string[] = []
        for (const d0 of designs) {
          // vẽ thử + kiểm tra + tự sửa (dãn dòng, đổi bên, dời chữ khỏi ô giờ…) như nhân viên bấm nút sửa
          const r = check
            ? autoFix(d0, (d) => {
              const a = assetsFor(d, assets, sceneFor)
              return check(d, renderDesign(c, d, a), a)
            })
            : { design: d0, issues: [], fixed: [] }
          renderDesign(c, r.design, assetsFor(r.design, assets, sceneFor))
          ev.push(r)
          out.push(c.toDataURL({ format: 'jpeg', quality: 0.85, multiplier: 0.375, enableRetinaScaling: false }))
          big.push(c.toDataURL({ format: 'jpeg', quality: 0.82, multiplier: 0.5, enableRetinaScaling: false }))
        }
        setEvals(ev)
        setImgs(out)
        reviewImgs.current = big
      } catch {
        setImgs([])
        setEvals([])
        reviewImgs.current = []
      } finally {
        c.dispose()
      }
    })
    return () => {
      dead = true
    }
  }, [run, assets, fontsOk, !!stale, check, sceneFor])

  const ask = async (review = false) => {
    lastReview.current = review
    const snap = { ...basisRef.current }
    // xem lại: gửi kèm ảnh vẽ thử + phương án + cảnh báo còn lại / bước đã tự sửa của từng bản
    const rv = review && run && reviewImgs.current.length === run.result.proposals.length ? {
      images: reviewImgs.current,
      proposals: run.result.proposals,
      issues: run.result.proposals.map((_, i) => [
        ...(evals[i]?.issues ?? []).filter((x) => x.level !== 'info').map((x) => x.text),
        ...(evals[i]?.fixed ?? []).map((f) => `(công cụ đã tự sửa: ${f})`),
      ]),
    } : undefined
    if (review && !rv) return
    setPhase('sending')
    setErr('')
    try {
      let job = await thumbApi.suggestJob(rec.id, note.trim() || undefined, rv)
      let fails = 0, cut = false
      const refreshCut = () => thumbApi.get(rec.id).then((r) => alive.current && onCut?.(r)).catch(() => {})
      while (alive.current && (job.status === 'queued' || job.status === 'segmenting' || job.status === 'running')) {
        setPhase(job.status)
        // máy chủ bắt đầu tự tách nền: khung chính theo dõi để hiện ca sĩ đã tách ngay khi xong
        if (job.status === 'segmenting' && !cut) {
          cut = true
          refreshCut()
        }
        await new Promise((r) => setTimeout(r, 1000))
        if (!alive.current) return
        try {
          job = await thumbApi.suggestJobStatus(rec.id, job.id)
          fails = 0
        } catch (e: any) {
          if (e?.status === 404 || ++fails >= 5) throw e
        }
      }
      if (!alive.current) return
      if (cut) refreshCut()
      if (job.status === 'error' || !job.result) throw new Error(job.error || 'Claude không trả về kết quả')
      const r = job.result
      setRun(r)
      // đề xuất làm cho bản lúc bấm (ảnh / chữ có thể đã đổi trong lúc chờ)
      setMade(snap)
      setApplied(null)
      setPhase('done')
      onRun({ last: r, calls: r.calls, cost_usd: r.total_cost_usd })
    } catch (e: any) {
      if (!alive.current) return
      setErr(e.message)
      setPhase('error')
      toast(e.message, 'error')
    }
  }
  const apply = (i: number) => {
    if (!run) return
    const p = run.result.proposals[i]
    // áp dụng đúng bản đã tự sửa (như ảnh vẽ thử); chưa vẽ xong thì bản gốc của Claude
    const d = evals[i]?.design ?? (stale ? proposalLayoutOnly(p, designRef.current) : proposalToDesign(p, designRef.current))
    onApply(d)
    setApplied(i)
    // chữ của phương án (Claude có thể sửa đúng chính tả theo danh mục) giờ là bản đang mở: các phương án còn lại vẫn là
    // đề xuất cho bản này, không bị coi là "của bản trước" chỉ vì vừa bấm dùng một phương án
    if (!stale) setMade((m) => m && { ...m, title: titleText(d.fields.title), singer: d.fields.singer, template: d.template })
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
      <h3>✨ Gợi ý bố cục (Claude)</h3>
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
        <p className="muted small">Claude chỉ chạy khi bấm nút. Trong lúc chờ (15–60 giây) vẫn sửa ảnh bìa bình thường; xong sẽ có 3 phương án, bấm "Dùng phương án này" để áp dụng (Ctrl+Z để hoàn tác).</p>
      )}
      <textarea className="ai-note" rows={2} maxLength={500} value={note} disabled={busy || off}
        onChange={(e) => setNote(e.target.value)}
        placeholder="Ghi chú cho Claude (không bắt buộc): vd. muốn tông ấm, có nêu tên nhạc sĩ, đây là liên khúc…" />
      <div className="row">
        <button className="primary" disabled={busy || off || !bg} onClick={() => ask()}>
          {busy ? `Đang đề xuất… ${secs} giây` : run ? 'Gợi ý bố cục lại' : '✨ Gợi ý bố cục'}
        </button>
      </div>
      {phase !== 'idle' && phase !== 'done' && (
        <p className={`small ai-phase ${phase}`} role="status" aria-live="polite">
          {phase === 'error' ? `⛔ ${PHASE_TEXT.error}: ${err}` : `⏳ ${PHASE_TEXT[phase]}`}
          {phase === 'error' && !off && <button className="small" onClick={() => ask(lastReview.current)}>Thử lại</button>}
        </p>
      )}

      {res && (
        <>
          {stale && (
            <div className="ai-stale small" role="note">
              ⚠ Đề xuất này làm cho <b>bản trước</b> ({stale} đã đổi sau khi gửi). Bấm dùng sẽ chỉ lấy bố cục, màu, font — giữ nguyên chữ đang có.
              <button className="small" disabled={busy || off} onClick={() => ask()}>Gợi ý cho bản hiện tại</button>
            </div>
          )}
          {res.reviewed && <p className="small ai-reviewed">🎨 Claude đã xem các bản vẽ thử và chỉnh lại.</p>}
          {res.image_notes && <p className="small ai-notes">{res.image_notes}</p>}
          {!!res.refs?.length && (
            <details className="small ai-refs">
              <summary>📚 Đã tham khảo {res.refs.length} ảnh bìa nhiều lượt xem của kênh tương tự</summary>
              <ul>
                {res.refs.map(r => (
                  <li key={r.video}>
                    <a href={`https://www.youtube.com/watch?v=${r.video}`} target="_blank" rel="noreferrer">{r.title}</a>
                    {' '}<span className="muted">— {r.channel}, {fmtViews(r.views)}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <ul className="ai-props">
            {res.proposals.map((p, i) => (
              <li key={i} className={applied === i ? 'on' : ''}>
                <button className="ai-thumb" onClick={() => apply(i)} title="Dùng phương án này">
                  {imgs[i] ? <img src={imgs[i]} alt={p.label} /> : <span className="muted small">…</span>}
                </button>
                <div>
                  <b>{i === 0 ? '★ ' : ''}{p.label}</b>
                  <div className="muted small">{TEMPLATE_LABELS[p.template]} · {THEMES[p.theme].label} · chữ bên {(evals[i]?.design.side ?? p.side) === 'right' ? 'phải' : 'trái'}{personNote(p)}</div>
                  {p.why && <div className="small">{p.why}</div>}
                  {evals[i] && <AiCheck ev={evals[i]} />}
                  <button className="small" onClick={() => apply(i)}>{applied === i ? '✓ Đã dùng — dùng lại' : stale ? 'Dùng bố cục này' : 'Dùng phương án này'}</button>
                </div>
              </li>
            ))}
          </ul>
          {!stale && check && (
            <div className="row ai-review">
              <button disabled={busy || off || imgs.length !== res.proposals.length} onClick={() => ask(true)}
                title="Gửi 3 ảnh vẽ thử (kèm cảnh báo) cho Claude xem rồi chỉnh lại cho đẹp, dễ đọc hơn — thêm một lần gọi Claude">
                🎨 Nhờ Claude xem bản vẽ thử và chỉnh đẹp hơn
              </button>
            </div>
          )}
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

function fmtViews(n: number): string {
  if (n >= 1e6) return `${(n / 1e6).toFixed(1).replace(/\.0$/, '').replace('.', ',')} triệu lượt xem`
  return `${Math.round(n / 1000)} nghìn lượt xem`
}

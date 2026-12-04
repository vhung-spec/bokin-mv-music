import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { useProject } from '../project'
import type { OpsReport, Stat } from '../types'
import { Modal, money, timeAgo, useToast } from '../util'

const h = (v: number | null | undefined) => (v === null || v === undefined ? '—' : v < 1 ? `${Math.round(v * 60)} phút` : `${v.toFixed(1)} giờ`)
const pct = (v: number | null) => (v === null || v === undefined ? '—' : `${Math.round(v * 100)}%`)
const stat = (s: Stat) => (s.so ? `${h(s.trung_vi)} (tb ${h(s.tb)}, lâu nhất ${h(s.max)})` : 'chưa có')

/** Đo lường sản xuất: giờ làm thật / giờ máy / chờ duyệt, lượt ảnh & trả sửa, chi phí ba nhóm tách riêng.
 *  imagesOnly (1.5): app chỉ lên ý tưởng + tạo ảnh -> chỉ giờ làm, giờ máy, lượt ảnh và tiền API. */
export default function OpsCard({ imagesOnly = false }: { imagesOnly?: boolean }) {
  const ctx = useProject()
  const auth = useAuth()
  const [o, setO] = useState<OpsReport | null>(null)
  const [err, setErr] = useState('')
  const [dlg, setDlg] = useState(false)
  const load = () => api.ops(ctx.pid).then((x) => { setO(x); setErr('') }).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [ctx.pid, ctx.state.project.rev])
  if (!o) return <section className="card ops-card"><h3>Đo lường sản xuất</h3><p className="muted">{err || 'Đang tính…'}</p></section>
  const t = o.thoi_gian, l = o.luot, c = o.chi_phi
  const cur = c.tien_api.don_vi
  const unconverted = Object.entries(c.cong_cu_ngoai.credit_chua_quy_doi)
  return (
    <section className="card ops-card">
      <div className="gen-row">
        <h3 style={{ margin: 0 }}>Đo lường sản xuất</h3>
        <span className="muted small">{o.so_canh} cảnh · {(o.thoi_luong_giay / 60).toFixed(1)} phút nhạc</span>
        <span style={{ flex: 1 }} />
        {auth.canEdit && !imagesOnly && <button className={c.chua_ghi.clip ? 'primary' : ''} onClick={() => setDlg(true)}>Ghi chi phí lô…</button>}
      </div>

      <h4>Thời gian</h4>
      <div className="kpis ops-kpis">
        <div><b>{h(t.gio_lam_that)}</b><span>giờ làm thật của người ({t.so_phien} phiên)</span></div>
        <div><b>{h(t.gio_may)}</b><span>giờ máy chạy tác vụ</span></div>
        {!imagesOnly && <div><b>{h(t.cho_duyet_gio.trung_vi)}</b><span>chờ duyệt clip (trung vị, {t.cho_duyet_gio.so} lượt)</span></div>}
        {!imagesOnly && <div className={t.dang_cho_duyet.so ? 'amber' : ''}><b>{t.dang_cho_duyet.so}</b><span>clip đang chờ duyệt{t.dang_cho_duyet.so ? ` · lâu nhất ${h(t.dang_cho_duyet.lau_nhat_gio)}` : ''}</span></div>}
      </div>
      <p className="muted small">{!imagesOnly && <>Nhân viên làm clip (giao → nộp): {stat(t.lam_clip_gio)}. </>}{Object.keys(t.theo_nguoi_phut).length > 0 &&
        <>Theo người: {Object.entries(t.theo_nguoi_phut).map(([u, m]) => `${u} ${m} phút`).join(' · ')}. </>}</p>
      <details><summary className="small">Cách tính</summary><p className="muted small">{t.ghi_chu}</p></details>

      <h4>Lượt làm</h4>
      <div className="kpis ops-kpis">
        <div><b>{l.anh_moi_canh_duyet ?? '—'}</b><span>ảnh tạo / cảnh đã duyệt ({l.anh_tao} ảnh · {l.canh_da_duyet_anh} cảnh)</span></div>
        <div><b>{l.canh_duyet_ngay_anh_dau}</b><span>cảnh duyệt ngay ảnh đầu</span></div>
        {!imagesOnly && <div className={(l.ty_le_tra_sua ?? 0) > 0.3 ? 'amber' : ''}><b>{pct(l.ty_le_tra_sua)}</b><span>clip trả sửa ({l.clip_tra_sua}/{l.clip_nop} clip nộp)</span></div>}
        {!imagesOnly && <div><b>{l.canh_lam_lai_sau_giao.length}</b><span>cảnh làm lại sau khi giao</span></div>}
      </div>
      {!imagesOnly && l.ly_do_tra_sua.length > 0 && (
        <p className="small">Lý do trả sửa: {l.ly_do_tra_sua.map((r) => <span key={r.ma} className="tag">{r.ly_do} × {r.so}</span>)}</p>
      )}
      {!imagesOnly && l.canh_lam_lai_sau_giao.length > 0 && (
        <p className="small muted">Làm lại: {l.canh_lam_lai_sau_giao.map((r) => {
          const n = ctx.state.scenes.findIndex((s) => s.id === r.scene_id) + 1
          return <span key={r.scene_id} className="tag">{n ? `C${String(n).padStart(2, '0')}` : 'cảnh đã xóa'} · {r.rounds} lượt · {r.ly_do}</span>
        })}</p>
      )}

      <h4>{imagesOnly ? 'Chi phí trong app' : 'Chi phí — ba nhóm tính riêng'}</h4>
      <div className="ops-buckets">
        <div className="bucket">
          <span className="small muted">Tiền API trong app</span>
          <b>{money(c.tien_api.so_tien, cur)}</b>
          <span className="small muted">{c.tien_api.co_so}{c.tien_api.da_xac_minh ? ` · đã đối chiếu ${money(c.tien_api.da_xac_minh, cur)}` : ''}</span>
        </div>
        {!imagesOnly && <div className="bucket">
          <span className="small muted">Công cụ ngoài (ghi theo lô)</span>
          <b>{money(c.cong_cu_ngoai.tien + c.cong_cu_ngoai.quy_doi_tu_credit, cur)}</b>
          <span className="small muted">
            {c.cong_cu_ngoai.theo_cong_cu.length === 0 ? 'chưa ghi lô nào' : c.cong_cu_ngoai.theo_cong_cu.map((x) =>
              `${c.cong_cu[x.tool] ?? x.tool}: ${x.lo} lô, ${x.take} take${x.credit ? `, ${x.credit} credit` : ''}${x.tien ? `, ${money(x.tien, cur)}` : ''}`).join(' · ')}
          </span>
          {unconverted.length > 0 && <span className="small warn">Credit chưa có đơn giá (không cộng vào tiền): {unconverted.map(([k, v]) => `${c.cong_cu[k] ?? k} ${v}`).join(', ')}</span>}
        </div>}
        {!imagesOnly && <div className={`bucket ${c.chua_ghi.clip ? 'amber' : ''}`}>
          <span className="small muted">Chưa ghi chi phí</span>
          <b>{c.chua_ghi.clip} clip</b>
          <span className="small muted">clip làm ngoài đã nộp nhưng chưa thuộc lô nào{c.credit_flow_uoc_tinh ? ` · credit Flow ước tính theo lượt: ${c.credit_flow_uoc_tinh}` : ''}</span>
        </div>}
      </div>
      <div className="ops-perminute">
        <div><span className="small muted">Chi phí / phút MV (phần đã biết bằng tiền)</span> <b>{money(c.moi_phut_mv.so_tien, cur)}</b></div>
        <div className="small"><b className="ok">Gồm:</b> {c.moi_phut_mv.bao_gom.join('; ')}</div>
        <div className="small"><b className="warn">Không gồm:</b> {c.moi_phut_mv.khong_gom.join('; ')}</div>
      </div>
      {!imagesOnly && c.lo.length > 0 && (
        <details>
          <summary className="small">Các lô đã ghi ({c.lo.length})</summary>
          <table className="table small">
            <thead><tr><th>Công cụ</th><th>Take</th><th>Credit</th><th>Tiền</th><th>Đơn giá</th><th>Hóa đơn / lô</th><th>Ghi chú</th><th>Người ghi</th><th></th></tr></thead>
            <tbody>
              {c.lo.map((e) => (
                <tr key={e.id}>
                  <td>{c.cong_cu[e.tool] ?? e.tool}</td><td>{e.takes}</td><td>{e.credits ?? '—'}</td>
                  <td>{e.amount != null ? money(e.amount, e.currency ?? cur) : '—'}</td><td>{e.unit_price ?? '—'}</td>
                  <td>{e.invoice ?? <span className="muted">theo tệp ({e.clip_ids.length} clip)</span>}</td><td>{e.note}</td>
                  <td>{e.created_by} · {timeAgo(e.created_at)}</td>
                  <td>{auth.canEdit && <button className="ghost small" onClick={async () => {
                    if (!confirm('Xóa lô chi phí này?')) return
                    const x = await ctx.run(api.deleteCost(e.id), 'Đã xóa lô')
                    if (x) setO(x as OpsReport)
                  }}>Xóa</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      {dlg && <CostDialog report={o} onClose={() => setDlg(false)} onSaved={() => { setDlg(false); load() }} />}
    </section>
  )
}

/** Ghi chi phí một lô nộp: công cụ, số take, credit và/hoặc tiền. Lô đã ghi (cùng tệp / cùng mã hóa đơn) không cộng lại. */
export function CostDialog({ report, onClose, onSaved }: { report: OpsReport; onClose: () => void; onSaved: () => void }) {
  const ctx = useProject()
  const toast = useToast()
  const items = report.chi_phi.chua_ghi.items
  const tools = report.chi_phi.cong_cu
  const firstTool = items.find((i) => i.tool)?.tool ?? Object.keys(tools)[0]
  const [tool, setTool] = useState(firstTool)
  const [sel, setSel] = useState<Set<string>>(new Set(items.filter((i) => i.tool === firstTool).map((i) => i.clip_id)))
  const [credits, setCredits] = useState('')
  const [amount, setAmount] = useState('')
  const [price, setPrice] = useState('')
  const [invoice, setInvoice] = useState('')
  const [note, setNote] = useState('')
  const [takes, setTakes] = useState('')
  const [busy, setBusy] = useState(false)
  const cur = report.chi_phi.tien_api.don_vi
  const pickTool = (t: string) => { setTool(t); setSel(new Set(items.filter((i) => i.tool === t).map((i) => i.clip_id))) }
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n })
  const others = useMemo(() => items.filter((i) => i.tool && i.tool !== tool).length, [items, tool])
  const canSave = (credits.trim() !== '' || amount.trim() !== '') && (sel.size > 0 || invoice.trim() !== '')
  const save = async () => {
    setBusy(true)
    try {
      const num = (v: string) => (v.trim() === '' ? null : Number(v.replace(',', '.')))
      const r = await api.addCost(ctx.pid, {
        tool, clip_ids: [...sel], credits: num(credits), amount: num(amount), unit_price: num(price), currency: cur,
        invoice: invoice.trim() || null, note, takes: takes.trim() ? Number(takes) : null,
      })
      if (r.duplicate) toast(`Lô này đã ghi lúc ${new Date(r.created_at).toLocaleString('vi-VN')} (${r.created_by}) — không cộng thêm`, 'info')
      else toast('Đã ghi chi phí lô', 'ok')
      onSaved()
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Ghi chi phí lô nộp clip" onClose={onClose} wide>
      <p className="muted small">Mỗi lần nhân viên nộp một lô clip làm bằng công cụ ngoài, ghi số credit hoặc số tiền đã tiêu. Ghi lại cùng lô
        (cùng các tệp, kể cả khi nhập lại, hoặc cùng mã hóa đơn) sẽ được nhận ra và không cộng hai lần. Credit chỉ quy ra tiền khi có đơn giá.</p>
      <div className="grid2">
        <label>Công cụ
          <select value={tool} onChange={(e) => pickTool(e.target.value)}>
            {Object.entries(tools).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label>Số take <input type="number" min={0} value={takes} placeholder={String(sel.size || '')} onChange={(e) => setTakes(e.target.value)} /></label>
        <label>Credit đã tiêu <input type="number" min={0} step="any" value={credits} onChange={(e) => setCredits(e.target.value)} /></label>
        <label>Đơn giá 1 credit ({cur}) <input type="number" min={0} step="any" value={price} placeholder="theo cấu hình / để trống" onChange={(e) => setPrice(e.target.value)} /></label>
        <label>Hoặc số tiền ({cur}) <input type="number" min={0} step="any" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <label>Mã hóa đơn / mã lô <input value={invoice} placeholder="tùy chọn — ghi chi phí không kèm clip" onChange={(e) => setInvoice(e.target.value)} /></label>
      </div>
      <label>Ghi chú <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="vd. gói 1000 credit tháng 12, 3 lần thử khẩu hình" /></label>
      <h4>Clip của lô <span className="muted small">— {sel.size} chọn{others ? ` · ${others} clip công cụ khác ẩn bớt` : ''}</span></h4>
      {items.length === 0 ? <p className="muted small">Không còn clip nào chưa ghi chi phí. Có thể ghi theo mã hóa đơn.</p> : (
        <div className="cost-clips">
          {items.filter((i) => !i.tool || i.tool === tool || sel.has(i.clip_id)).map((i) => (
            <label key={i.clip_id} className="cost-clip">
              <input type="checkbox" checked={sel.has(i.clip_id)} onChange={() => toggle(i.clip_id)} />
              <b>{i.scene_number ? `C${String(i.scene_number).padStart(2, '0')}` : '—'}</b>
              <span className="small">{i.code ?? i.file_name ?? i.clip_id}</span>
              <span className="muted small">{i.tool ? tools[i.tool] ?? i.tool : 'chưa rõ công cụ'} · {timeAgo(i.created_at)}</span>
            </label>
          ))}
        </div>
      )}
      <div className="row-end">
        <button className="ghost" onClick={onClose}>Hủy</button>
        <button className="primary" disabled={!canSave || busy} onClick={save}
          title={canSave ? '' : 'Nhập credit hoặc tiền, và chọn clip hoặc nhập mã hóa đơn'}>{busy ? 'Đang ghi…' : 'Ghi lô'}</button>
      </div>
    </Modal>
  )
}

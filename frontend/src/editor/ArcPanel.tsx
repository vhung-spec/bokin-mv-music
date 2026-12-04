import { useEffect, useState } from 'react'
import { api, newKey } from '../api'
import { useProject } from '../project'
import type { ArcItem } from '../types'
import { ProviderSelect, fmt, usePlayback } from '../util'

/** Diễn biến cảm xúc theo đoạn — chốt TRƯỚC khi gợi ý phương án cảnh; sửa trực tiếp bằng tiếng Việt. */
export default function ArcPanel() {
  const ctx = useProject()
  const pb = usePlayback()
  const arc = ((ctx.state.project.story as any).arc ?? {}) as { items?: ArcItem[]; source?: string; at?: string; by?: string }
  const [items, setItems] = useState<ArcItem[]>(arc.items ?? [])
  const [dirty, setDirty] = useState(false)
  useEffect(() => { if (!dirty) setItems(arc.items ?? []) }, [arc.at])
  const providers = ctx.settings?.providers.script ?? []
  const [prov, setProv] = useState('')
  useEffect(() => {
    if (!prov && providers.length) setProv((providers.find((p) => p.default && p.available) ?? providers.find((p) => p.available) ?? providers[0]).name)
  }, [providers.length])
  const busy = ctx.jobsFor(null, ['script_arc']).some((j) => ['queued', 'running', 'submitting'].includes(j.status))
  const edit = (i: number, patch: Partial<ArcItem>) => { setItems(items.map((x, k) => (k === i ? { ...x, ...patch } : x))); setDirty(true) }
  const save = async () => { if (await ctx.run(api.saveArc(ctx.pid, items), 'Đã lưu diễn biến cảm xúc')) setDirty(false) }
  const sections = new Set(ctx.state.scenes.map((s) => s.label))
  const stale = items.length > 0 && items.some((a) => !sections.has(a.section))

  return (
    <div className="arc-panel card">
      <div className="gen-row">
        <h3 style={{ margin: 0 }}>Diễn biến cảm xúc</h3>
        <span className="muted small">Chốt mạch lên xuống của bài trước, rồi mới gợi ý phương án từng cảnh — phương án sẽ phục vụ đúng cảm xúc và cường độ của đoạn.</span>
      </div>
      <div className="gen-row">
        <ProviderSelect list={providers} value={prov} onChange={setProv} />
        <button className="primary" disabled={busy || !ctx.state.scenes.length}
          onClick={async () => { await ctx.run(api.script(ctx.pid, 'arc', { provider: prov, idempotency_key: newKey() }), 'Đang gợi ý diễn biến…'); ctx.watchJobs() }}>
          {busy ? 'Đang gợi ý…' : items.length ? 'Gợi ý lại' : 'Gợi ý diễn biến'}
        </button>
        <button onClick={() => ctx.run(api.arcTemplate(ctx.pid), 'Đã dựng diễn biến theo tên đoạn')} disabled={!ctx.state.scenes.length}
          title="Không dùng AI: dựng theo tên đoạn (intro / phiên khúc / điệp khúc / outro) để sửa tay">Dựng theo tên đoạn</button>
        {dirty && <button className="primary" onClick={save}>Lưu thay đổi</button>}
        {arc.at && <span className="muted small">Nguồn: {arc.source === 'user' ? `sửa tay (${arc.by ?? ''})` : arc.by ?? arc.source}</span>}
      </div>
      {!ctx.state.scenes.length && <p className="muted small">Chưa có cảnh — chia cảnh theo nhạc ở tab “Chia cảnh & phương án” trước.</p>}
      {stale && <p className="warn small">Tên đoạn đã đổi sau khi lập diễn biến — bấm “Dựng theo tên đoạn” hoặc “Gợi ý lại”.</p>}
      {items.length > 0 && (
        <table className="arc-table">
          <thead><tr><th>Đoạn</th><th>Thời gian</th><th>Cảm xúc</th><th>Cường độ</th><th>Hình ảnh / ánh sáng chủ đạo</th></tr></thead>
          <tbody>
            {items.map((a, i) => (
              <tr key={i}>
                <td><b>{a.section}</b></td>
                <td className="small"><button className="ghost small tc" onClick={() => { pb.seek(a.start); pb.play() }}>▶ {fmt(a.start, false)}–{fmt(a.end, false)}</button></td>
                <td><input value={a.cam_xuc} onChange={(e) => edit(i, { cam_xuc: e.target.value })} /></td>
                <td className="arc-level">
                  {[1, 2, 3, 4, 5].map((v) => <button key={v} className={`dot ${v <= a.cuong_do ? 'on' : ''}`} onClick={() => edit(i, { cuong_do: v })} title={`Cường độ ${v}/5`} />)}
                </td>
                <td><input value={a.hinh_anh} onChange={(e) => edit(i, { hinh_anh: e.target.value })} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {items.length > 0 && <ArcCurve items={items} total={ctx.duration} />}
    </div>
  )
}

function ArcCurve({ items, total }: { items: ArcItem[]; total: number }) {
  const T = Math.max(total, items[items.length - 1]?.end ?? 1)
  const pts = items.map((a) => `${(((a.start + a.end) / 2) / T) * 100},${100 - a.cuong_do * 18}`).join(' ')
  return (
    <svg className="arc-curve" viewBox="0 0 100 100" preserveAspectRatio="none" aria-label="Đường cường độ cảm xúc">
      {items.map((a, i) => <rect key={i} x={(a.start / T) * 100} width={((a.end - a.start) / T) * 100} y={100 - a.cuong_do * 18} height={a.cuong_do * 18} className="arc-bar" />)}
      <polyline points={pts} className="arc-line" />
    </svg>
  )
}

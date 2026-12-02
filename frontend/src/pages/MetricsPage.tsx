import { useEffect, useState } from 'react'
import { api } from '../api'
import { UserMenu } from '../auth'
import type { CostReport } from '../types'
import { kindText, money } from '../util'

type Row = Record<string, any>

export function MetricsTable({ m }: { m: Row }) {
  const pct = (v: number | null) => (v === null || v === undefined ? '—' : `${Math.round(v * 100)}%`)
  return (
    <div className="kpis">
      <div><b>{m.gio_tu_y_tuong_den_mv ?? '—'}</b><span>giờ từ ý tưởng đến MV</span></div>
      <div><b>{pct(m.ty_le_duyet_anh_dau)}</b><span>cảnh duyệt ngay ảnh đầu</span></div>
      <div><b>{m.luot_tao_lai_anh} / {m.luot_tao_lai_clip}</b><span>lượt tạo lại ảnh / clip</span></div>
      <div><b>{m.giay_video_moi_phut_mv ?? '—'}s</b><span>giây video tạo cho mỗi phút MV</span></div>
      <div><b>{m.anh_moi_phut_mv ?? '—'}</b><span>ảnh tạo cho mỗi phút MV</span></div>
      <div><b>{money(m.chi_phi_moi_phut_mv)}</b><span>chi phí / phút MV (gồm lượt hỏng)</span></div>
    </div>
  )
}

export function ProviderTable({ rows }: { rows: Row[] }) {
  const kind: Record<string, string> = { image: 'Ảnh', video: 'Video', export: 'Xuất', script_story: 'Cách kể', script_bible: 'Hồ sơ', script_scenes: 'Gợi ý cảnh', script_image_prompt: 'Prompt ảnh' }
  return (
    <table className="table small">
      <thead><tr><th>Việc</th><th>Dịch vụ</th><th>Số lần</th><th>Thành công</th><th>Lỗi</th><th>Chi phí ước tính</th><th>Thời gian xử lý</th></tr></thead>
      <tbody>
        {rows.map((d) => (
          <tr key={`${d.kind}:${d.provider}`}>
            <td>{kind[d.kind] ?? kindText(d.kind)}</td><td>{d.provider}</td><td>{d.so_lan}</td><td>{d.thanh_cong}</td>
            <td className={d.loi ? 'warn' : ''}>{d.loi}</td><td>{money(d.chi_phi)}</td>
            <td>{d.giay_xu_ly}s{d.giay_tb_moi_lan ? ` (tb ${d.giay_tb_moi_lan}s)` : ''}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function MetricsPage() {
  const [d, setD] = useState<Row | null>(null)
  useEffect(() => {
    fetch('/api/metrics').then((r) => r.json()).then(setD)
  }, [])
  return (
    <div className="home">
      <header className="topbar">
        <a className="brand" href="#/"><span className="logo">▶</span> BOKIN MV Studio</a>
        <span className="muted">Số liệu thí điểm</span>
        <span className="grow" />
        <a className="btn ghost" href="/api/metrics.csv">Tải CSV</a>
        <UserMenu />
      </header>
      <main className="settings-main">
        {!d && <p className="muted">Đang tính…</p>}
        {d && (
          <>
            <section className="card">
              <h3>Tổng hợp</h3>
              <p>
                {d.tong.so_du_an} dự án · {d.tong.phut_mv} phút MV đã dựng · chi phí ước tính {money(d.tong.chi_phi)} ·{' '}
                <b>{money(d.tong.chi_phi_moi_phut_mv)}/phút MV</b>
              </p>
              <p className="muted small">
                Chi phí lấy từ đơn giá trong config.toml ([pricing]) nhân với số lượt tạo thật, gồm cả lượt lỗi. Dùng bảng dưới để so sánh API với GPU
                theo chi phí trên mỗi phút MV đã duyệt.
              </p>
              <ProviderTable rows={d.theo_dich_vu} />
            </section>
            <MonthlyCosts />
            <section className="card">
              <h3>Theo dự án</h3>
              <table className="table small">
                <thead>
                  <tr><th>Dự án</th><th>Thời lượng</th><th>Cảnh</th><th>Duyệt ảnh đầu</th><th>Ảnh tạo / tạo lại</th><th>Clip tạo / tạo lại</th><th>Giây video/phút MV</th><th>Chi phí/phút MV</th><th>Giờ ý tưởng→MV</th></tr>
                </thead>
                <tbody>
                  {d.du_an.map((m: Row) => (
                    <tr key={m.project_id}>
                      <td><a href={`#/p/${m.project_id}/xuat`}>{m.ten}</a></td>
                      <td>{Math.round(m.thoi_luong_giay)}s</td>
                      <td>{m.so_canh}</td>
                      <td>{m.ty_le_duyet_anh_dau === null ? '—' : `${Math.round(m.ty_le_duyet_anh_dau * 100)}%`}</td>
                      <td>{m.so_anh_da_tao} / {m.luot_tao_lai_anh}</td>
                      <td>{m.so_clip_da_tao} / {m.luot_tao_lai_clip}</td>
                      <td>{m.giay_video_moi_phut_mv ?? '—'}</td>
                      <td>{money(m.chi_phi_moi_phut_mv)}</td>
                      <td>{m.gio_tu_y_tuong_den_mv ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </>
        )}
      </main>
    </div>
  )
}

function MonthlyCosts() {
  const [month, setMonth] = useState<string | null>(null)
  const [r, setR] = useState<CostReport | null>(null)
  useEffect(() => {
    api.costReport(month).then((x) => {
      setR(x)
      if (month === null && x.cac_thang.length) setMonth(x.cac_thang[0])
    }).catch(() => {})
  }, [month])
  if (!r) return null
  return (
    <section className="card">
      <div className="row-between">
        <h3>Báo cáo chi phí theo tháng</h3>
        <span>
          <select value={month ?? ''} onChange={(e) => setMonth(e.target.value || null)}>
            <option value="">Tất cả</option>
            {r.cac_thang.map((m) => <option key={m} value={m}>Tháng {m.slice(5)}/{m.slice(0, 4)}</option>)}
          </select>{' '}
          <a className="btn ghost small" href={`/api/reports/costs.csv${month ? `?month=${month}` : ''}`}>Tải CSV</a>
        </span>
      </div>
      <p>Tổng chi phí ước tính: <b>{money(r.tong)}</b> <span className="muted small">(theo đơn giá [pricing], gồm cả lượt lỗi; lượt hủy trước khi gửi không tính)</span></p>
      <table className="table small">
        <thead><tr><th>Dự án</th><th>Việc</th><th>Dịch vụ</th><th>Số lần</th><th>Lỗi</th><th>Chi phí</th></tr></thead>
        <tbody>
          {r.dong.filter((d) => d.chi_phi > 0 || d.so_lan > 0).map((d) => (
            <tr key={`${d.project_id}:${d.kind}:${d.provider}`}>
              <td>{d.project_id ? <a href={`#/p/${d.project_id}/xuat`}>{d.ten}</a> : '—'}</td>
              <td>{kindText(d.kind)}</td><td>{d.provider}</td><td>{d.so_lan}</td>
              <td className={d.loi ? 'warn' : ''}>{d.loi}</td><td>{money(d.chi_phi)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

import { useEffect, useState } from 'react'
import { api } from '../api'
import type { Settings } from '../types'

const SERVICE_NAMES: Record<string, string> = {
  script: 'Viết ý tưởng / kịch bản',
  image: 'Tạo ảnh',
  video: 'Tạo video từ ảnh',
}

export default function SettingsPage() {
  const [s, setS] = useState<Settings | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    api.settings().then(setS).catch((e) => setErr(e.message))
  }, [])
  return (
    <div className="home">
      <header className="topbar">
        <a className="brand" href="#/"><span className="logo">▶</span> BOKIN MV Studio</a>
        <span className="muted">Cài đặt dịch vụ</span>
      </header>
      <main className="settings-main">
        {err && <p className="error">{err}</p>}
        {!s && !err && <p className="muted">Đang kiểm tra các dịch vụ…</p>}
        {s && (
          <>
            <p className="muted">
              Cấu hình đọc từ <code>{s.config_file}</code> {s.config_exists ? '' : '(chưa có — đang dùng mặc định)'}. Khóa API đặt trong biến
              môi trường ở máy chủ, không bao giờ gửi về trình duyệt. Dữ liệu dự án: <code>{s.data_dir}</code>
            </p>
            {(['script', 'image', 'video'] as const).map((svc) => (
              <section key={svc} className="card">
                <h3>{SERVICE_NAMES[svc]}</h3>
                <table className="table">
                  <thead>
                    <tr><th>Dịch vụ</th><th>AI?</th><th>Tính phí</th><th>Đơn giá</th><th>Trạng thái</th></tr>
                  </thead>
                  <tbody>
                    {s.providers[svc].map((p) => (
                      <tr key={p.name} className={p.default ? 'row-default' : ''}>
                        <td>
                          <b>{p.label}</b> {p.default && <span className="tag">mặc định</span>}
                          <div className="muted small">{p.description}</div>
                          {p.model && <div className="small">Model: <code>{p.model}</code></div>}
                        </td>
                        <td>{p.is_ai ? 'AI' : 'Không AI'}</td>
                        <td>{p.paid ? 'Có' : 'Không'}</td>
                        <td>{p.price ? `${p.price} ${s.pricing.currency}${svc === 'video' ? '/giây' : svc === 'image' ? '/ảnh' : '/lần'}` : '—'}</td>
                        <td className={p.available ? 'ok' : 'warn'}>{p.available ? '✓ ' : '✗ '}{p.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            ))}
          </>
        )}
      </main>
    </div>
  )
}

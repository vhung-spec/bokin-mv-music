import { useEffect, useState } from 'react'
import { api } from '../api'
import type { Settings } from '../types'
import { UserMenu } from '../auth'

const SERVICE_NAMES: Record<string, string> = {
  script: 'Viết ý tưởng / kịch bản',
  image: 'Tạo ảnh',
  video: 'Tạo video từ ảnh',
}

export default function SettingsPage() {
  const [s, setS] = useState<Settings | null>(null)
  const [err, setErr] = useState('')
  const [comfy, setComfy] = useState<any>(null)
  const [checking, setChecking] = useState(false)
  const checkComfy = async () => {
    setChecking(true)
    try {
      setComfy(await (await fetch('/api/settings/check-comfyui', { method: 'POST' })).json())
    } finally {
      setChecking(false)
    }
  }
  useEffect(() => {
    api.settings().then(setS).catch((e) => setErr(e.message))
  }, [])
  return (
    <div className="home">
      <header className="topbar">
        <a className="brand" href="#/"><span className="logo">▶</span> BOKIN MV Studio</a>
        <span className="muted">Cài đặt dịch vụ</span>
        <span className="grow" />
        <UserMenu />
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
            <section className="card">
              <h3>Kiểm tra máy chủ ComfyUI (GPU)</h3>
              <p className="muted small">Đối chiếu từng workflow với máy chủ thật: nút có tồn tại, file model đã tải đủ, thông số hợp lệ — trước khi chạy tạo ảnh/video.</p>
              <button onClick={checkComfy} disabled={checking}>{checking ? 'Đang kiểm tra…' : 'Kiểm tra workflow ComfyUI'}</button>
              {comfy?.servers?.map((sv: any) => (
                <div key={sv.url} className="export-card">
                  <b>{sv.url}</b> {sv.connected ? <span className="ok">✓ kết nối được {sv.device ? `(${sv.device})` : ''} {sv.comfyui_version ?? ''}</span> : <span className="warn">✗ {sv.error}</span>}
                  {Object.entries(sv.workflows || {}).map(([name, w]: [string, any]) => (
                    <div key={name} className="small">
                      <span className={w.ok ? 'ok' : 'warn'}>{w.ok ? '✓' : '✗'} {name}</span> <code>{w.path.split('/').pop()}</code>
                      <ul>{w.issues.map((i: any, k: number) => <li key={k} className={i.level === 'error' ? 'error' : 'warn'}>{i.message}</li>)}</ul>
                    </div>
                  ))}
                </div>
              ))}
            </section>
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
                        <td className={p.available ? 'ok' : 'warn'}>
                          {p.available ? '✓ ' : '✗ '}{p.status}
                          {['gemini', 'google', 'openai'].includes(p.name) && <ModelList service={svc} provider={p.name} />}
                        </td>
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

function ModelList({ service, provider }: { service: string; provider: string }) {
  const [d, setD] = useState<{ models: string[]; selected: string | null; configured?: string; error?: string } | null>(null)
  const [busy, setBusy] = useState(false)
  if (!d)
    return (
      <div>
        <button className="ghost small" disabled={busy} onClick={async () => {
          setBusy(true)
          try { setD(await api.providerModels(service, provider)) } finally { setBusy(false) }
        }}>{busy ? 'Đang hỏi nhà cung cấp…' : 'Xem model khả dụng'}</button>
      </div>
    )
  return (
    <div className="small model-list">
      {d.error ? <span className="warn">{d.error}</span> : (
        <>
          <div>Cấu hình: <code>{d.configured}</code> → đang dùng <b>{d.selected}</b></div>
          <div className="muted">Có {d.models.length} model: {d.models.slice(0, 40).map((m) => <code key={m} className={m === d.selected ? 'sel' : ''}>{m}</code>)}</div>
          <div className="muted">Đổi model: sửa <code>model</code> trong mục [{service}.{provider}] của config.toml (để "auto" thì app tự chọn).</div>
        </>
      )}
    </div>
  )
}

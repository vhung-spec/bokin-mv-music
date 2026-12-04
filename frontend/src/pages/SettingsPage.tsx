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
              <h3>Phạm vi app</h3>
              {s.clip_workflow ? (
                <p className="small">Đang bật <b>cách làm cũ (bản 1.4)</b>: hát nhép, giao / nhận / duyệt clip và xuất MV có clip
                  (<code>[app] clip_workflow = true</code>).</p>
              ) : (
                <p className="small">App <b>chỉ lên ý tưởng và tạo ảnh</b> (mặc định từ bản 1.5): không hát nhép, không giao / nhận / duyệt clip,
                  không xuất MV hoàn chỉnh. Khu cuối của mỗi dự án là <b>Bàn giao</b>: gói ảnh + prompt + nhạc từng cảnh và bộ Premiere ảnh tĩnh.
                  Quản trị bật lại cách làm cũ bằng <code>[app] clip_workflow = true</code> trong <code>{s.config_file}</code> rồi khởi động lại web + worker.</p>
              )}
            </section>
            <FlowAgentCard />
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
                {svc === 'video' && !s.video_generation && s.clip_workflow && (
                  <p className="muted small">
                    App <b>không tự tạo video</b> (mặc định): nhân viên làm chuyển động bằng công cụ của mình theo gói làm chuyển động ở bước 6,
                    rồi nhập clip về hoặc dựng thẳng trong Premiere. Quản trị bật lại bằng <code>[video] app_generation = true</code> trong
                    <code> {s.config_file}</code> rồi khởi động lại web + worker.
                  </p>
                )}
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

function FlowAgentCard() {
  const [d, setD] = useState<any>(null)
  useEffect(() => {
    const load = () => fetch('/api/flow-agent-status').then((r) => r.json()).then(setD).catch(() => {})
    load()
    const iv = setInterval(load, 10000)
    return () => clearInterval(iv)
  }, [])
  if (!d) return null
  const server = window.location.origin
  const q = d.queue || {}
  return (
    <section className="card">
      <h3>Trình chạy Google Flow nền (credit gói)</h3>
      <p className="muted small">
        Một chương trình nhỏ chạy trên máy có Google Chrome đã đăng nhập tài khoản Google có gói AI Pro/Ultra. Nó mở Google Flow bằng
        Chrome chạy nền (không hiện giao diện), nhận việc tạo ảnh/video từ app, tạo bằng credit của gói và gửi kết quả về đúng cảnh.
        Flow không có API: tự động hóa trang web không được Google hỗ trợ chính thức — nên dùng một tài khoản Google riêng.
      </p>
      {!d.token_configured && <p className="warn small">Máy chủ chưa đặt biến môi trường <code>{d.token_env}</code> (mã bí mật dùng chung với trình chạy) — đặt rồi khởi động lại app.</p>}
      {d.agents.length === 0 ? <p className="warn">Chưa có trình chạy nào kết nối.</p> : d.agents.map((a: any) => (
        <div key={a.id} className="export-card small">
          <b>{a.machine || a.id}</b> {a.online ? <span className="ok">● đang chạy</span> : <span className="muted">○ mất kết nối {Math.round(a.age / 60)} phút</span>}
          {' · '}{a.logged_in === false ? <span className="warn">chưa đăng nhập Google</span> : a.logged_in ? <span className="ok">đã đăng nhập</span> : '—'}
          {a.credits && <> · {a.credits}</>} · chế độ {a.mode} · {a.busy ? 'đang làm việc' : 'rảnh'}
          {a.message && <div className={a.needs_attention ? 'warn' : 'muted'}>{a.message}</div>}
        </div>
      ))}
      <p className="small">Hàng việc: chờ {q.queued ?? 0} · đang làm {(q.claimed ?? 0) + (q.running ?? 0) + (q.submitting ?? 0) + (q.submitted ?? 0)} · xong {q.done ?? 0} · lỗi {q.failed ?? 0}</p>
      <details>
        <summary className="small">Cài trình chạy trên máy Windows có Chrome</summary>
        <ol className="small">
          <li>Chép thư mục <code>tools\flow_agent</code> và <code>scripts\flow_agent_*.bat</code> sang máy đó (hoặc dùng luôn thư mục cài app). Cần Python 3.10+ và Google Chrome.</li>
          <li>Chạy <code>scripts\flow_agent_cai_dat.bat</code> (một lần), rồi sửa tệp <code>%USERPROFILE%\BokinFlowAgent\cau_hinh.bat</code>: <code>BOKIN_SERVER={server}</code> và <code>BOKIN_FLOW_AGENT_TOKEN</code> giống trên máy chủ.</li>
          <li>Chạy <code>scripts\flow_agent_dang_nhap.bat</code>: Chrome hiện ra (hồ sơ riêng), đăng nhập Google, mở Flow một lần, đóng cửa sổ.</li>
          <li>Chạy <code>scripts\flow_agent_chay.bat</code> và để đó (Chrome chạy nền ngoài màn hình). Trạng thái hiện ở đây sau vài giây.</li>
        </ol>
        <p className="muted small">Máy chủ Linux: <code>python tools/flow_agent/flow_agent.py login</code> rồi <code>run --mode headless --server {server}</code> (cần màn hình cho bước đăng nhập).</p>
      </details>
    </section>
  )
}

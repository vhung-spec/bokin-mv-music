/** Thẻ "Ảnh bìa YouTube" ở khu Bàn giao: làm ảnh bìa từ ảnh cảnh đã duyệt + danh sách ảnh bìa của dự án.
 *  Không nạp Fabric/font — trình sửa nằm ở #/anh-bia (gói tách riêng). */
import { useEffect, useState } from 'react'
import { useAuth } from '../auth'
import type { Scene } from '../types'
import { timeAgo, useToast } from '../util'
import { thumbApi } from './thumbApi'
import type { ThumbSummary } from './thumbApi'

export default function HandoffThumbCard({ pid, scenes }: { pid: string; scenes: Scene[] }) {
  const toast = useToast()
  const auth = useAuth()
  const [items, setItems] = useState<ThumbSummary[] | null>(null)
  const [busy, setBusy] = useState(false)
  const approved = scenes.filter((s) => s.approved_image_id)
  // ưu tiên cảnh có ca sĩ (ảnh bìa cần mặt ca sĩ một bên)
  const choices = [...approved.filter((s) => s.has_singer), ...approved.filter((s) => !s.has_singer)]
  const [sceneId, setSceneId] = useState<string>('')
  const pick = sceneId || choices[0]?.id || ''
  const scene = choices.find((s) => s.id === pick)
  const thumb = scene?.images.find((i) => i.approved)?.thumb ?? scene?.current_image?.thumb ?? null

  useEffect(() => {
    thumbApi.list(pid).then((r) => setItems(r.items)).catch(() => setItems([]))
  }, [pid])

  const make = async () => {
    setBusy(true)
    try {
      const r = await thumbApi.fromScene(pid, pick || null)
      window.location.hash = `#/anh-bia/${r.id}`
    } catch (e: any) {
      toast(e.message, 'error')
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <h3>Ảnh bìa YouTube</h3>
      <p className="muted small">
        Ghép tên bài, ca sĩ, nhạc sĩ lên ảnh nền theo đúng phong cách kênh (font, bố cục, logo có sẵn). Có thể lấy ảnh một cảnh đã duyệt làm nền,
        hoặc mở <a href="#/anh-bia">trang Ảnh bìa</a> để tải ảnh nền riêng (nên dùng ảnh nền vẽ riêng cho bìa, ca sĩ một bên, bên kia chừa trống).
      </p>
      {auth.canEdit && (
        <div className="row-end" style={{ justifyContent: 'flex-start', gap: 10, flexWrap: 'wrap' }}>
          {choices.length > 0 ? (
            <>
              {thumb && <img src={thumb} alt="" style={{ width: 128, aspectRatio: '16 / 9', objectFit: 'cover', borderRadius: 4 }} />}
              <label className="inline">
                Cảnh làm nền
                <select value={pick} onChange={(e) => setSceneId(e.target.value)}>
                  {choices.map((s) => (
                    <option key={s.id} value={s.id}>
                      C{String(s.number).padStart(2, '0')}{s.label ? ` · ${s.label}` : ''}{s.has_singer ? ' · có ca sĩ' : ''}
                    </option>
                  ))}
                </select>
              </label>
              <button className="primary" disabled={busy} onClick={make}>{busy ? 'Đang tạo…' : 'Làm ảnh bìa từ ảnh cảnh này'}</button>
            </>
          ) : (
            <span className="muted small">Chưa có cảnh nào được duyệt ảnh.</span>
          )}
          <a className="btn ghost" href="#/anh-bia">Tải ảnh nền khác…</a>
        </div>
      )}
      {items && items.length > 0 && (
        <div className="thumb-mini-list" style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 12 }}>
          {items.map((t) => (
            <a key={t.id} href={`#/anh-bia/${t.id}`} title={t.name} style={{ width: 200 }}>
              <img src={t.latest_url || t.background_url} alt="" loading="lazy" style={{ width: '100%', aspectRatio: '16 / 9', objectFit: 'cover', borderRadius: 4, display: 'block' }} />
              <div className="small">{t.name}</div>
              <div className="muted small">{t.versions ? `${t.versions} phiên bản` : 'chưa xuất'} · {timeAgo(t.updated_at)}</div>
            </a>
          ))}
        </div>
      )}
    </section>
  )
}

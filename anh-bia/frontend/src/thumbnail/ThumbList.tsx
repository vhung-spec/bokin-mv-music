import { useEffect, useMemo, useRef, useState } from 'react'
import { UserMenu, useAuth } from '../auth'
import { Modal, timeAgo, useToast } from '../util'
import { DEFAULT_LOGO, THEMES } from './engine/brand'
import type { Catalog } from './engine/checks'
import { TEMPLATE_LABELS, plain } from './engine/design'
import { thumbApi } from './thumbApi'
import type { ChannelTemplate, ThumbSummary, TrashItem } from './thumbApi'

/** Tìm không dấu, không phân biệt hoa thường (cả đ / Đ): "mua chieu" thấy "Mưa Chiều"; mọi từ gõ vào đều phải có. */
export function matches(t: Pick<ThumbSummary, 'name' | 'title' | 'singer'>, q: string): boolean {
  const words = plain(q).split(' ').filter(Boolean)
  if (!words.length) return true
  const hay = ` ${plain(`${t.name} ${t.title ?? ''} ${t.singer ?? ''}`)} `
  return words.every((w) => hay.includes(w))
}

/** Ảnh nền từ clipboard / kéo thả / chọn tệp → tạo ảnh bìa mới → mở trình sửa. */
export default function ThumbList() {
  const toast = useToast()
  const auth = useAuth()
  const [items, setItems] = useState<ThumbSummary[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const [name, setName] = useState('')
  const [singer, setSinger] = useState('')
  const [composer, setComposer] = useState('')
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [modal, setModal] = useState<'' | 'logo' | 'catalog' | 'trash' | 'templates'>('')
  const [trash, setTrash] = useState({ n: 0, days: 30 })
  const [q, setQ] = useState('')
  const [tpls, setTpls] = useState<{ templates: ChannelTemplate[]; default: string | null }>({ templates: [], default: null })
  /** mẫu chọn khi tạo: '' = theo mẫu mặc định của kênh (máy chủ tự chọn), 'builtin' = mẫu chuẩn, còn lại = mã mẫu */
  const [tpl, setTpl] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const loadTpls = () => thumbApi.templates().then(setTpls).catch(() => {})

  const load = () => thumbApi.list().then((r) => {
    setItems(r.items)
    setTrash({ n: r.trash ?? 0, days: r.trash_days ?? 30 })
  }).catch((e) => toast(e.message, 'error'))
  useEffect(() => {
    load()
    loadTpls()
    thumbApi.catalog().then(setCatalog).catch(() => setCatalog(null))
  }, [])
  const shown = useMemo(() => (items ?? []).filter((t) => matches(t, q)), [items, q])

  const create = async (f: File) => {
    if (!auth.canEdit) return
    if (!/^image\/(jpeg|png|webp)$/.test(f.type)) return toast('Chỉ nhận ảnh JPG, PNG hoặc WebP', 'error')
    setBusy(true)
    try {
      const r = await thumbApi.create(f, { name: name.trim(), singer: singer.trim(), composer: composer.trim(), template_id: tpl || undefined })
      window.location.hash = `#/sua/${r.id}`
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy(false)
    }
  }
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      // dán vào ô chữ (tên bài, danh mục...) là dán chữ; hộp thoại đang mở thì không tạo ảnh bìa
      const el = e.target as HTMLElement | null
      if (el?.closest('input, textarea, [contenteditable="true"], .modal-bg')) return
      const it = Array.from(e.clipboardData?.items ?? []).find((i) => i.type.startsWith('image/'))
      const f = it?.getAsFile()
      if (f) {
        e.preventDefault()
        create(new File([f], 'anh-nen.png', { type: f.type }))
      }
    }
    window.addEventListener('paste', onPaste)
    return () => window.removeEventListener('paste', onPaste)
  }, [name, singer, composer, tpl, auth.canEdit])

  const remove = async (t: ThumbSummary) => {
    const keep = trash.days > 0 ? ` (lấy lại được trong Thùng rác ${trash.days} ngày)` : ' (xóa hẳn, không lấy lại được)'
    if (!window.confirm(`Xóa ảnh bìa "${t.name}"?${keep}`)) return
    try {
      await thumbApi.remove(t.id)
      toast(trash.days > 0 ? `Đã chuyển "${t.name}" vào Thùng rác` : `Đã xóa "${t.name}"`, 'ok')
      load()
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }

  return (
    <div className="thumb-page">
      <header className="topbar">
        <a className="brand" href="#/"><span className="logo">▣</span> Ảnh bìa YouTube</a>
        <span className="grow" />
        {trash.n > 0 && <button className="ghost" onClick={() => setModal('trash')} title="Ảnh bìa đã xóa, lấy lại được">🗑 Thùng rác ({trash.n})</button>}
        {auth.isAdmin && <button className="ghost" onClick={() => setModal('templates')}>Mẫu của kênh</button>}
        {auth.isAdmin && <button className="ghost" onClick={() => setModal('logo')}>Logo kênh</button>}
        {auth.isAdmin && <button className="ghost" onClick={() => setModal('catalog')}>Danh mục tên bài</button>}
        <UserMenu />
      </header>
      <main className="thumb-list-main">
        {auth.canEdit && (
          <section
            className={`card drop ${over ? 'over' : ''}`}
            onDragOver={(e) => {
              e.preventDefault()
              setOver(true)
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => {
              e.preventDefault()
              setOver(false)
              const f = e.dataTransfer.files?.[0]
              if (f) create(f)
            }}
          >
            <h2>Làm ảnh bìa mới</h2>
            <p className="muted">
              Tải <b>ảnh nền không có chữ</b> (16:9, từ 1280×720; ca sĩ một bên, bên kia chừa trống) — chọn tệp, <b>kéo thả</b> vào đây
              hoặc <b>dán</b> (Ctrl+V). Công cụ tự tìm mặt ca sĩ để gợi ý đặt chữ bên nào; trong trình sửa có <b>✨ Claude đề xuất</b> 3
              phương án chữ hợp ảnh.
            </p>
            <div className="row new-fields">
              <input value={name} list="tl-songs" onChange={(e) => setName(e.target.value.normalize('NFC'))} placeholder="Tên bài (không bắt buộc)" />
              <input value={singer} list="tl-singers" onChange={(e) => setSinger(e.target.value.normalize('NFC'))} placeholder="Ca sĩ" />
              <input value={composer} list="tl-composers" onChange={(e) => setComposer(e.target.value.normalize('NFC'))} placeholder="Nhạc sĩ" />
              <datalist id="tl-songs">{catalog?.songs.map((x) => <option key={x.title + (x.composer ?? '')} value={x.title} />)}</datalist>
              <datalist id="tl-singers">{catalog?.singers.map((x) => <option key={x} value={x} />)}</datalist>
              <datalist id="tl-composers">{catalog?.composers.map((x) => <option key={x} value={x} />)}</datalist>
            </div>
            <div className="row">
              <label className="inline">Mẫu
                <select value={tpl} onChange={(e) => setTpl(e.target.value)} aria-label="Mẫu của kênh">
                  {tpls.default
                    ? <option value="">{tpls.templates.find((x) => x.id === tpls.default)?.name} (mặc định)</option>
                    : <option value="">Mẫu chuẩn (mặc định)</option>}
                  {tpls.default && <option value="builtin">Mẫu chuẩn của app</option>}
                  {tpls.templates.filter((x) => x.id !== tpls.default).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                </select>
              </label>
              <span className="muted small">Mẫu chỉ đặt sẵn phong cách (font, màu, bên chữ…); tên bài, ca sĩ, ảnh lấy từ ô trên và ảnh bạn chọn.</span>
            </div>
            <div className="row">
              <button className="primary big" disabled={busy} onClick={() => fileRef.current?.click()}>{busy ? 'Đang tải ảnh…' : 'Chọn ảnh nền…'}</button>
              <input ref={fileRef} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => e.target.files?.[0] && create(e.target.files[0])} />
            </div>
            <p className="muted small">
              Gợi ý prompt ảnh nền (Flow / Gemini): <code>…, singer on the left third of the frame, the right 45% is soft bokeh stage lights with empty
              dark space, 16:9, no text, no letters, no logo, no watermark</code>
            </p>
          </section>
        )}
        <section>
          <div className="list-head">
            <h2>Ảnh bìa đã làm</h2>
            <input type="search" className="list-search" value={q} onChange={(e) => setQ(e.target.value)}
              placeholder="Tìm theo tên bài hoặc ca sĩ" aria-label="Tìm theo tên bài hoặc ca sĩ" />
            {q && items && <span className="muted small">{shown.length}/{items.length} ảnh bìa</span>}
          </div>
          {items === null && <p className="muted">Đang tải…</p>}
          {items?.length === 0 && <p className="muted">Chưa có ảnh bìa nào.</p>}
          {!!items?.length && !shown.length && <p className="muted">Không thấy ảnh bìa nào khớp "{q}".</p>}
          <div className="thumb-grid">
            {shown.map((t) => (
              <div key={t.id} className="thumb-card">
                <a href={`#/sua/${t.id}`}>
                  <img src={t.latest_url || t.background_url} alt="" loading="lazy" />
                </a>
                <div className="tc-body">
                  <a href={`#/sua/${t.id}`}><b>{t.name}</b></a>
                  {(t.title || t.singer) && <span className="small tc-song">{[t.title && t.title !== t.name ? t.title : '', t.singer].filter(Boolean).join(' – ')}</span>}
                  <span className="muted small">
                    {t.versions ? `${t.versions} phiên bản đã xuất` : 'chưa xuất'} · sửa {timeAgo(t.updated_at)}{t.updated_by ? ` · ${t.updated_by}` : ''}
                  </span>
                </div>
                {auth.canEdit && <button className="ghost small tc-del" title="Xóa" onClick={() => remove(t)}>✕</button>}
              </div>
            ))}
          </div>
        </section>
      </main>
      {modal === 'logo' && <LogoModal onClose={() => setModal('')} />}
      {modal === 'catalog' && <CatalogModal onClose={() => setModal('')} />}
      {modal === 'trash' && <TrashModal onClose={() => setModal('')} onChange={load} />}
      {modal === 'templates' && <TemplatesModal data={tpls} onChange={setTpls} onClose={() => setModal('')} />}
    </div>
  )
}

function LogoModal({ onClose }: { onClose: () => void }) {
  const toast = useToast()
  const [url, setUrl] = useState<string | null | undefined>(undefined)
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => {
    thumbApi.brand().then((b) => setUrl(b.logo_url)).catch(() => setUrl(null))
  }, [])
  const up = async (f: File) => {
    try {
      setUrl((await thumbApi.uploadLogo(f)).logo_url)
      toast('Đã thay logo kênh', 'ok')
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  return (
    <Modal title="Logo kênh trên ảnh bìa" onClose={onClose}>
      <div className="logo-preview"><img src={url || DEFAULT_LOGO} alt="logo" /></div>
      <p className="muted small">
        {url ? 'Đang dùng logo công ty đã tải lên.' : 'Đang dùng logo mặc định (bản tách từ ảnh bìa kênh, độ phân giải thấp).'} Nên tải
        <b> logo gốc PNG nền trong suốt</b>, rộng từ 400 px.
      </p>
      <div className="row">
        <button className="primary" onClick={() => ref.current?.click()}>Tải logo PNG…</button>
        <input ref={ref} type="file" accept="image/png,image/webp,image/jpeg" hidden onChange={(e) => e.target.files?.[0] && up(e.target.files[0])} />
        {url && <button className="ghost" onClick={() => thumbApi.resetLogo().then((b) => setUrl(b.logo_url)).catch((e) => toast(e.message, 'error'))}>Về logo mặc định</button>}
      </div>
    </Modal>
  )
}

function CatalogModal({ onClose }: { onClose: () => void }) {
  const toast = useToast()
  const [c, setC] = useState<{ songs: string; singers: string; composers: string } | null>(null)
  const [orig, setOrig] = useState('')
  useEffect(() => {
    thumbApi.catalog().then((x) => {
      const v = {
        songs: x.songs.map((s) => (s.composer ? `${s.title} | ${s.composer}` : s.title)).join('\n'),
        singers: x.singers.join('\n'), composers: x.composers.join('\n'),
      }
      setC(v)
      setOrig(JSON.stringify(v))
    }).catch((e) => toast(e.message, 'error'))
  }, [])
  const lines = (s: string) => s.normalize('NFC').split('\n').map((l) => l.trim()).filter(Boolean)
  const save = async () => {
    if (!c) return
    const body: Catalog = {
      songs: lines(c.songs).map((l) => {
        const [title, composer] = l.split('|').map((x) => x.trim())
        return composer ? { title, composer } : { title }
      }),
      singers: lines(c.singers),
      composers: lines(c.composers),
    }
    try {
      await thumbApi.saveCatalog(body)
      toast('Đã lưu danh mục', 'ok')
      onClose()
    } catch (e: any) {
      toast(e.message, 'error')
    }
  }
  return (
    <Modal title="Danh mục chuẩn chính tả" onClose={onClose} wide dirty={!!c && JSON.stringify(c) !== orig}>
      <p className="muted small">Công cụ dùng danh mục này để gợi ý khi gõ và cảnh báo tên sai dấu (vd. "Mua chieu" → "Mưa Chiều").</p>
      {!c ? <p className="muted">Đang tải…</p> : (
        <div className="catalog-grid">
          <label>Tên bài <span className="muted small">(mỗi dòng: Tên bài | Nhạc sĩ)</span>
            <textarea rows={16} value={c.songs} onChange={(e) => setC({ ...c, songs: e.target.value })} /></label>
          <label>Ca sĩ<textarea rows={16} value={c.singers} onChange={(e) => setC({ ...c, singers: e.target.value })} /></label>
          <label>Nhạc sĩ<textarea rows={16} value={c.composers} onChange={(e) => setC({ ...c, composers: e.target.value })} /></label>
        </div>
      )}
      <div className="row"><span className="grow" /><button className="primary" onClick={save} disabled={!c}>Lưu danh mục</button></div>
    </Modal>
  )
}

function TrashModal({ onClose, onChange }: { onClose: () => void; onChange: () => void }) {
  const toast = useToast()
  const auth = useAuth()
  const [items, setItems] = useState<TrashItem[] | null>(null)
  const [days, setDays] = useState(30)
  const [busy, setBusy] = useState('')
  const load = () => thumbApi.trash().then((r) => {
    setItems(r.items)
    setDays(r.days)
  }).catch((e) => toast(e.message, 'error'))
  useEffect(() => {
    load()
  }, [])
  const act = async (key: string, fn: () => Promise<unknown>, msg: string) => {
    setBusy(key)
    try {
      await fn()
      toast(msg, 'ok')
      load()
      onChange()
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
    }
  }
  const left = (iso: string) => {
    const d = Math.ceil((new Date(iso).getTime() - Date.now()) / 86400e3)
    return d <= 0 ? 'sắp xóa hẳn' : `còn ${d} ngày`
  }
  return (
    <Modal title="Thùng rác" onClose={onClose} wide>
      <p className="muted small">
        Ảnh bìa đã xóa nằm đây {days} ngày (kèm ảnh nền, bản xuất) rồi tự xóa hẳn để đỡ tốn ổ đĩa. Bấm <b>Lấy lại</b> để đưa về danh sách.
      </p>
      {items === null && <p className="muted">Đang tải…</p>}
      {items?.length === 0 && <p className="muted">Thùng rác trống.</p>}
      <ul className="trash-list">
        {items?.map((t) => (
          <li key={t.id}>
            <img src={t.latest_url || t.background_url} alt="" loading="lazy" />
            <div className="grow">
              <b>{t.name}</b>
              <div className="muted small">
                Xóa {timeAgo(t.deleted_at)}{t.deleted_by ? ` bởi ${t.deleted_by}` : ''} · {t.versions ? `${t.versions} phiên bản` : 'chưa xuất'} · {left(t.purge_at)}
              </div>
            </div>
            {auth.canEdit && (
              <button className="primary small" disabled={!!busy} onClick={() => act(t.id, async () => {
                await thumbApi.restore(t.id)
              }, `Đã lấy lại "${t.name}"`)}>Lấy lại</button>
            )}
            {auth.isAdmin && (
              <button className="ghost small" disabled={!!busy} onClick={() => window.confirm(`Xóa hẳn "${t.name}"? Không lấy lại được nữa.`)
                && act(t.id, () => thumbApi.purge(t.id), `Đã xóa hẳn "${t.name}"`)}>Xóa hẳn</button>
            )}
          </li>
        ))}
      </ul>
      {auth.isAdmin && !!items?.length && (
        <div className="row">
          <span className="grow" />
          <button className="ghost" disabled={!!busy} onClick={() => window.confirm(`Xóa hẳn cả ${items.length} ảnh bìa trong thùng rác? Không lấy lại được nữa.`)
            && act('all', () => thumbApi.emptyTrash(), 'Đã dọn sạch thùng rác')}>Dọn sạch thùng rác</button>
        </div>
      )}
    </Modal>
  )
}

/** (quản trị) Mẫu của kênh: đặt mặc định, đổi tên, xóa. Thêm mẫu: trong trình sửa, "Chữ & bố cục" → "Tùy chỉnh thêm" →
 *  "Lưu làm mẫu của kênh…". Đổi mẫu chỉ ảnh hưởng ảnh bìa tạo SAU đó (mẫu được chép vào ảnh bìa lúc tạo). */
function TemplatesModal({ data, onChange, onClose }: {
  data: { templates: ChannelTemplate[]; default: string | null }
  onChange: (d: { templates: ChannelTemplate[]; default: string | null }) => void
  onClose: () => void
}) {
  const toast = useToast()
  const [busy, setBusy] = useState('')
  const act = async (key: string, fn: () => Promise<{ templates: ChannelTemplate[]; default: string | null }>) => {
    setBusy(key)
    try {
      onChange(await fn())
    } catch (e: any) {
      toast(e.message, 'error')
    } finally {
      setBusy('')
    }
  }
  return (
    <Modal title="Mẫu của kênh" onClose={onClose} wide>
      <p className="muted small">
        Mẫu giữ phong cách (loại mẫu, bên chữ, tông màu, font, cỡ chữ, giãn dòng, trang trí, vị trí logo, hiệu ứng ca sĩ), không giữ tên bài,
        ca sĩ, nhạc sĩ, danh sách bài hay ảnh. Thêm mẫu: mở một ảnh bìa đã chỉnh đẹp → <b>Chữ & bố cục</b> → <b>Tùy chỉnh thêm</b> →
        <b> Lưu làm mẫu của kênh…</b>. Đổi mẫu mặc định chỉ áp dụng cho ảnh bìa tạo sau đó.
      </p>
      {!data.templates.length && <p className="muted">Chưa có mẫu nào — ảnh bìa mới dùng mẫu chuẩn của app.</p>}
      <ul className="tpl-list">
        {data.templates.map((t) => (
          <li key={t.id}>
            <div className="grow">
              <b>{t.name}</b> {data.default === t.id && <span className="tag green">mặc định</span>}
              <div className="muted small">
                {t.preset.template ? TEMPLATE_LABELS[t.preset.template] : 'giữ loại mẫu'} · chữ {t.preset.side === 'left' ? 'bên trái' : t.preset.side === 'right' ? 'bên phải' : 'tự động'}
                {' · '}{t.preset.theme && t.preset.theme !== 'auto' ? THEMES[t.preset.theme].label : 'tông theo ảnh'}
                {t.preset.style?.serif ? ` · ${t.preset.style.serif} + ${t.preset.style.script}` : ''} · tạo {timeAgo(t.created_at)}{t.created_by ? ` bởi ${t.created_by}` : ''}
              </div>
            </div>
            {data.default === t.id
              ? <button className="ghost small" disabled={!!busy} onClick={() => act(t.id, () => thumbApi.patchTemplate(t.id, { default: false }))}>Bỏ mặc định</button>
              : <button className="small" disabled={!!busy} onClick={() => act(t.id, () => thumbApi.patchTemplate(t.id, { default: true }))}>Đặt mặc định</button>}
            <button className="ghost small" disabled={!!busy} onClick={() => {
              const n = window.prompt('Tên mới', t.name)
              if (n?.trim()) act(t.id, () => thumbApi.patchTemplate(t.id, { name: n.trim() }))
            }}>Đổi tên</button>
            <button className="ghost small" disabled={!!busy} onClick={() => window.confirm(`Xóa mẫu "${t.name}"? Ảnh bìa đã tạo từ mẫu này không đổi.`)
              && act(t.id, () => thumbApi.removeTemplate(t.id))}>Xóa</button>
          </li>
        ))}
      </ul>
    </Modal>
  )
}

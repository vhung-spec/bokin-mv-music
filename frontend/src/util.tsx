import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'

export function fmt(t: number | null | undefined, ms = true): string {
  if (t === null || t === undefined || isNaN(t)) return '--:--'
  const m = Math.floor(t / 60)
  const s = t - m * 60
  return `${m}:${ms ? s.toFixed(2).padStart(5, '0') : Math.floor(s).toString().padStart(2, '0')}`
}

export function parseTime(s: string): number | null {
  const t = s.trim().replace(',', '.')
  if (!t) return null
  if (t.includes(':')) {
    const [m, sec] = t.split(':')
    const v = parseInt(m, 10) * 60 + parseFloat(sec)
    return isNaN(v) ? null : v
  }
  const v = parseFloat(t)
  return isNaN(v) ? null : v
}

export function money(v: number | null | undefined, cur = 'USD') {
  if (v === null || v === undefined) return '—'
  if (!v) return `0 ${cur}`
  return `${v.toFixed(v < 1 ? 3 : 2)} ${cur}`
}

export function timeAgo(iso: string) {
  const d = new Date(iso)
  return d.toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' })
}

// ---------------------------------------------------------------- thông báo
type Toast = { id: number; text: string; kind: 'info' | 'error' | 'ok' }
const ToastCtx = createContext<(text: string, kind?: Toast['kind']) => void>(() => {})
export const useToast = () => useContext(ToastCtx)

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([])
  const push = useCallback((text: string, kind: Toast['kind'] = 'info') => {
    const id = Date.now() + Math.random()
    setItems((x) => [...x, { id, text, kind }])
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === 'error' ? 7000 : 3500)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`} onClick={() => setItems((x) => x.filter((y) => y.id !== t.id))}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

// ---------------------------------------------------------------- phát nhạc dùng chung
export interface Playback {
  audio: HTMLAudioElement | null
  time: number
  playing: boolean
  duration: number
  play: () => void
  pause: () => void
  toggle: () => void
  seek: (t: number) => void
  playRange: (a: number, b: number) => void
  loop: { a: number; b: number } | null
  setLoop: (l: { a: number; b: number } | null) => void
}
const PlaybackCtx = createContext<Playback | null>(null)
export const usePlayback = () => useContext(PlaybackCtx)!

export function PlaybackProvider({ src, children }: { src: string | null; children: React.ReactNode }) {
  const ref = useRef<HTMLAudioElement | null>(null)
  const [time, setTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [duration, setDuration] = useState(0)
  const [loop, setLoop] = useState<{ a: number; b: number } | null>(null)
  const stopAt = useRef<number | null>(null)
  const loopRef = useRef(loop)
  loopRef.current = loop

  useEffect(() => {
    let raf = 0
    const tick = () => {
      const a = ref.current
      if (a) {
        const t = a.currentTime
        if (stopAt.current !== null && t >= stopAt.current) {
          a.pause()
          stopAt.current = null
        }
        const l = loopRef.current
        if (l && !a.paused && t >= l.b) a.currentTime = l.a
        setTime(t)
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [])

  const value: Playback = {
    audio: ref.current,
    time,
    playing,
    duration,
    play: () => ref.current?.play().catch(() => {}),
    pause: () => ref.current?.pause(),
    toggle: () => {
      const a = ref.current
      if (!a) return
      if (a.paused) a.play().catch(() => {})
      else a.pause()
    },
    seek: (t) => {
      if (ref.current) {
        ref.current.currentTime = Math.max(0, t)
        setTime(ref.current.currentTime)
      }
    },
    playRange: (a, b) => {
      if (!ref.current) return
      ref.current.currentTime = a
      stopAt.current = b
      ref.current.play().catch(() => {})
    },
    loop,
    setLoop,
  }
  return (
    <PlaybackCtx.Provider value={value}>
      {src && (
        <audio
          ref={ref}
          src={src}
          preload="auto"
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onLoadedMetadata={(e) => setDuration((e.target as HTMLAudioElement).duration)}
        />
      )}
      {children}
    </PlaybackCtx.Provider>
  )
}

// ---------------------------------------------------------------- ô nhập tự lưu
export function useDebounced<T>(fn: (v: T) => void, ms = 600) {
  const t = useRef<number | null>(null)
  const last = useRef<T | null>(null)
  const fnRef = useRef(fn)
  fnRef.current = fn
  const flush = useCallback(() => {
    if (t.current !== null) {
      clearTimeout(t.current)
      t.current = null
      if (last.current !== null) fnRef.current(last.current)
    }
  }, [])
  const call = useCallback(
    (v: T) => {
      last.current = v
      if (t.current !== null) clearTimeout(t.current)
      t.current = window.setTimeout(() => {
        t.current = null
        fnRef.current(v)
      }, ms)
    },
    [ms],
  )
  useEffect(() => () => flush(), [flush])
  return { call, flush }
}

export function AutoField(props: {
  value: string
  onSave: (v: string) => void
  multiline?: boolean
  rows?: number
  placeholder?: string
  className?: string
  disabled?: boolean
}) {
  const [v, setV] = useState(props.value ?? '')
  const focused = useRef(false)
  const { call, flush } = useDebounced<string>(props.onSave, 700)
  useEffect(() => {
    if (!focused.current) setV(props.value ?? '')
  }, [props.value])
  const common = {
    value: v,
    placeholder: props.placeholder,
    className: props.className,
    disabled: props.disabled,
    onFocus: () => (focused.current = true),
    onBlur: () => {
      focused.current = false
      flush()
    },
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      setV(e.target.value)
      call(e.target.value)
    },
  }
  return props.multiline ? <textarea rows={props.rows ?? 3} {...common} /> : <input {...common} />
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'wide' : ''}`}>
        <div className="modal-head">
          <h3>{title}</h3>
          <button className="ghost" onClick={onClose} aria-label="Đóng">✕</button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  )
}

export function ProviderSelect({ list, value, onChange }: { list: { name: string; label: string; available: boolean; is_ai: boolean }[]; value: string; onChange: (v: string) => void }) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className="provider-select">
      {list.map((p) => (
        <option key={p.name} value={p.name} disabled={!p.available}>
          {p.label}
          {!p.available ? ' — chưa sẵn sàng' : ''}
        </option>
      ))}
    </select>
  )
}

export const SHOT_SIZES = ['toàn cảnh', 'trung cảnh', 'cận cảnh', 'đặc tả']

/** Nhãn trạng thái việc. Việc ảnh/video tách rõ: chưa gửi / đã gửi có mã (theo dõi tiếp) / chờ đối soát / đã tải về. */
export function statusText(s: string, job?: { kind?: string; provider_job_id?: string | null }) {
  const media = job?.kind === 'image' || job?.kind === 'video'
  if (s === 'queued' && job?.provider_job_id) return 'Đã gửi, chờ theo dõi tiếp'
  if (media && s === 'queued') return 'Đang chờ (chưa gửi)'
  if (media && s === 'succeeded') return 'Đã tải xong'
  return (
    {
      queued: 'Đang chờ',
      submitting: 'Đang gửi',
      submitted: 'Dịch vụ đã nhận',
      running: 'Đang chạy',
      downloading: 'Đang tải về',
      succeeded: 'Xong',
      failed: 'Lỗi',
      cancelled: 'Đã hủy',
      unknown: 'Chờ đối soát',
    } as Record<string, string>
  )[s] ?? s
}

export const kindText = (k: string) =>
  ((
    {
      image: 'Tạo ảnh',
      video: 'Tạo chuyển động',
      export: 'Xuất',
      script_story: 'Gợi ý cách kể',
      script_bible: 'Hồ sơ hình ảnh',
      script_scenes: 'Gợi ý cảnh',
      script_image_prompt: 'Viết prompt ảnh',
      lyrics_align: 'Căn lời từng chữ',
      qa: 'Kiểm tra chất lượng',
      youtube: 'Đăng YouTube',
    } as Record<string, string>
  )[k] ?? k)

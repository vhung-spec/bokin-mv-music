/** Tiện ích dùng chung (chép từ BOKIN MV Studio, chỉ giữ phần app Ảnh bìa dùng). */
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'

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
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`} onClick={() => setItems((x) => x.filter((y) => y.id !== t.id))}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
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
  const pending = useCallback(() => t.current !== null, [])
  useEffect(() => () => flush(), [flush])
  return { call, flush, pending }
}

/** dirty: đang có thay đổi chưa lưu -> Esc / bấm ra ngoài hỏi lại trước khi đóng */
export function Modal({ title, onClose, children, wide, dirty }: { title: string; onClose: () => void; children: React.ReactNode; wide?: boolean; dirty?: boolean }) {
  const ask = useCallback(() => {
    if (!dirty || window.confirm('Đóng mà không lưu thay đổi?')) onClose()
  }, [dirty, onClose])
  useEffect(() => {
    // Esc khi đang gõ dấu (bộ gõ tiếng Việt) chỉ hủy chữ đang gõ, không đóng hộp
    const k = (e: KeyboardEvent) => e.key === 'Escape' && !e.isComposing && ask()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [ask])
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && ask()}>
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

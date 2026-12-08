/** Ô chọn font có xem trước: mỗi font hiện mẫu chữ bằng chính font đó (trình duyệt chỉ tải font khi mở danh sách).
 *
 *  Danh sách nổi đặt theo cửa sổ (position: fixed), mở lên trên khi gần mép dưới, cao vừa chỗ trống -> không bị cột
 *  công cụ (có thanh cuộn riêng) cắt mất. Bàn phím: ↓ / Enter / Space mở; ↑ ↓ Home End chọn; Enter dùng; Esc / Tab đóng. */
import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import type { FontDef } from './engine/brand'
import { fontById } from './engine/brand'

interface Props {
  label: string
  list: FontDef[]
  value: string
  sample: string
  /** chữ in hoa (dòng tên bài in hoa, dòng nhỏ) */
  upper?: boolean
  onChange: (id: string) => void
}

const GAP = 4
const MIN_H = 160

export default function FontPicker({ label, list, value, sample, upper, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [pos, setPos] = useState<{ left: number; width: number; top?: number; bottom?: number; maxHeight: number } | null>(null)
  const root = useRef<HTMLDivElement>(null)
  const btn = useRef<HTMLButtonElement>(null)
  const pop = useRef<HTMLDivElement>(null)
  const uid = useId()
  const cur = fontById(list, value)
  const text = upper ? sample.toLocaleUpperCase('vi') : sample
  const groups = [...new Set(list.map((f) => f.group ?? ''))]
  const ordered = groups.flatMap((g) => list.filter((f) => (f.group ?? '') === g))

  const place = () => {
    const r = btn.current?.getBoundingClientRect()
    if (!r) return
    const below = window.innerHeight - r.bottom - GAP - 8, above = r.top - GAP - 8
    const want = 380
    // mở xuống nếu đủ chỗ (hoặc dưới rộng hơn trên); không thì mở lên
    if (below >= want || below >= above || above < MIN_H) setPos({ left: r.left, width: r.width, top: r.bottom + GAP, maxHeight: Math.min(want, below) })
    else setPos({ left: r.left, width: r.width, bottom: window.innerHeight - r.top + GAP, maxHeight: Math.min(want, above) })
  }
  const show = () => {
    setActive(Math.max(0, ordered.findIndex((f) => f.id === cur.id)))
    place()
    setOpen(true)
  }
  const close = (refocus = true) => {
    setOpen(false)
    if (refocus) btn.current?.focus()
  }
  const pick = (id: string) => {
    onChange(id)
    close()
  }

  useLayoutEffect(() => {
    if (!open) return
    pop.current?.focus({ preventScroll: true })
  }, [open])
  useEffect(() => {
    if (!open) return
    pop.current?.querySelector<HTMLElement>(`[data-i="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [open, active])
  useEffect(() => {
    if (!open) return
    const down = (e: MouseEvent) => !root.current?.contains(e.target as Node) && close(false)
    // cuộn cột công cụ: danh sách nổi đi theo nút; nút ra khỏi màn hình thì đóng
    const scroll = (e: Event) => {
      if (pop.current?.contains(e.target as Node)) return
      const r = btn.current?.getBoundingClientRect()
      if (!r || r.bottom < 0 || r.top > window.innerHeight) close(false)
      else place()
    }
    document.addEventListener('mousedown', down)
    window.addEventListener('scroll', scroll, true)
    window.addEventListener('resize', place)
    return () => {
      document.removeEventListener('mousedown', down)
      window.removeEventListener('scroll', scroll, true)
      window.removeEventListener('resize', place)
    }
  }, [open])

  const onBtnKey = (e: React.KeyboardEvent) => {
    if (['ArrowDown', 'ArrowUp'].includes(e.key) && !open) {
      e.preventDefault()
      show()
    }
  }
  const onListKey = (e: React.KeyboardEvent) => {
    if (e.nativeEvent.isComposing) return
    const n = ordered.length
    const go: Record<string, number> = { ArrowDown: active + 1, ArrowUp: active - 1, Home: 0, End: n - 1, PageDown: active + 6, PageUp: active - 6 }
    if (e.key in go) {
      e.preventDefault()
      setActive(Math.max(0, Math.min(n - 1, go[e.key])))
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      pick(ordered[active].id)
    } else if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      close()
    } else if (e.key === 'Tab') {
      close(false)
    }
  }
  const style = (f: FontDef) => ({ fontFamily: `"${f.family}", serif`, fontWeight: f.weight })
  return (
    <div className="font-pick" ref={root}>
      <span className="lbl" id={`${uid}-l`}>{label}</span>
      <button ref={btn} type="button" aria-haspopup="listbox" aria-expanded={open} aria-labelledby={`${uid}-l ${uid}-v`}
        onClick={() => (open ? close() : show())} onKeyDown={onBtnKey} title={cur.label}>
        <span className="sample" style={style(cur)}>{text}</span>
        <small className="muted" id={`${uid}-v`}>{cur.label.replace(/ \(.*\)$/, '')} ▾</small>
      </button>
      {open && pos && (
        <div ref={pop} className="font-pop" role="listbox" aria-label={label} tabIndex={-1} onKeyDown={onListKey}
          aria-activedescendant={`${uid}-o${active}`}
          style={{ position: 'fixed', left: pos.left, width: pos.width, top: pos.top, bottom: pos.bottom, maxHeight: pos.maxHeight }}>
          {groups.map((g) => (
            <div key={g} role="group" aria-label={g || undefined}>
              {g && <h5>{g}</h5>}
              {list.filter((f) => (f.group ?? '') === g).map((f) => {
                const i = ordered.indexOf(f)
                return (
                  <div key={f.id} id={`${uid}-o${i}`} data-i={i} role="option" aria-selected={f.id === cur.id}
                    className={`opt ${f.id === cur.id ? 'on' : ''} ${i === active ? 'active' : ''}`}
                    onMouseEnter={() => setActive(i)} onClick={() => pick(f.id)}>
                    <span className="sample" style={style(f)}>{text}</span>
                    <small>{f.label}</small>
                  </div>
                )
              })}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

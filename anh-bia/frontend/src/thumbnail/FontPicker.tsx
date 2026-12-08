/** Ô chọn font có xem trước: mỗi font hiện mẫu chữ bằng chính font đó (trình duyệt chỉ tải font khi mở danh sách). */
import { useEffect, useRef, useState } from 'react'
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

export default function FontPicker({ label, list, value, sample, upper, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const cur = fontById(list, value)
  const text = upper ? sample.toLocaleUpperCase('vi') : sample
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => !root.current?.contains(e.target as Node) && setOpen(false)
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('mousedown', close)
      document.removeEventListener('keydown', esc)
    }
  }, [open])
  const style = (f: FontDef) => ({ fontFamily: `"${f.family}", serif`, fontWeight: f.weight })
  const groups = [...new Set(list.map((f) => f.group ?? ''))]
  return (
    <div className="font-pick" ref={root}>
      <span className="lbl">{label}</span>
      <button type="button" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen(!open)} title={cur.label}>
        <span className="sample" style={style(cur)}>{text}</span>
        <small className="muted">{cur.label.replace(/ \(.*\)$/, '')} ▾</small>
      </button>
      {open && (
        <div className="font-pop" role="listbox" aria-label={label}>
          {groups.map((g) => (
            <div key={g}>
              {g && <h5>{g}</h5>}
              {list.filter((f) => (f.group ?? '') === g).map((f) => (
                <button key={f.id} type="button" role="option" aria-selected={f.id === cur.id} className={f.id === cur.id ? 'on' : ''}
                  onClick={() => {
                    onChange(f.id)
                    setOpen(false)
                  }}>
                  <span className="sample" style={style(f)}>{text}</span>
                  <small>{f.label}</small>
                </button>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

import { useEffect, useRef, useState } from 'react'
import { splitTitle, titleText } from './engine/design'
import type { TitleLines, TitleWord, WordStyle } from './engine/design'

/** Tiêu đề album mặc định một dòng, chữ cuối viết tay: "TÌNH CA Xưa"; dài hơn 3 từ thì 2 dòng. */
export function splitAlbum(raw: string): TitleLines {
  const cap = (w: string) => w.charAt(0).toLocaleUpperCase('vi') + w.slice(1)
  const words = raw.trim().split(/\s+/).filter(Boolean).map(cap)
  if (!words.length) return []
  const mk = (ws: string[], lastScript: boolean): TitleWord[] =>
    ws.map((t, i) => ({ text: t, style: (lastScript && i === ws.length - 1 && ws.length > 1 ? 'script' : 'serif') as WordStyle }))
  if (words.length <= 3) return [mk(words, true)]
  const half = Math.ceil(words.length / 2)
  return [mk(words.slice(0, half), false), mk(words.slice(half), true)]
}

interface Flat { w: TitleWord; br: boolean }
const flatten = (lines: TitleLines): Flat[] => lines.flatMap((l, li) => l.map((w, wi) => ({ w, br: wi === l.length - 1 && li < lines.length - 1 })))
function rebuild(flat: Flat[]): TitleLines {
  const out: TitleLines = [[]]
  flat.forEach((f, i) => {
    out[out.length - 1].push(f.w)
    if (f.br && i < flat.length - 1) out.push([])
  })
  return out.filter((l) => l.length)
}

/** Ô tên bài: gõ chữ → tự chia dòng xen kẽ; bấm từng từ để đổi viết tay ⇄ in hoa; bấm ⏎ giữa hai từ để xuống / nối dòng. */
export default function TitleEditor(props: {
  value: TitleLines
  onChange: (v: TitleLines) => void
  album?: boolean
  suggestions?: string[]
  placeholder?: string
  /** false: chỉ ô gõ (mục "Nội dung"); sửa từng từ nằm ở "Chữ & bố cục" */
  chips?: boolean
  /** chỉ hiện các từ (không có ô gõ) */
  chipsOnly?: boolean
  id?: string
}) {
  const { value, onChange, album, chips = true, chipsOnly = false } = props
  const [raw, setRaw] = useState(titleText(value))
  const focused = useRef(false)
  useEffect(() => {
    if (!focused.current) setRaw(titleText(value))
  }, [value])
  const flat = flatten(value)
  const set = (i: number, patch: Partial<Flat>) => onChange(rebuild(flat.map((f, j) => (j === i ? { ...f, ...patch } : f))))
  const listId = album ? 'thumb-album-titles' : 'thumb-song-titles'
  return (
    <div className="title-editor">
      {!chipsOnly && <input
        id={props.id}
        value={raw}
        placeholder={props.placeholder}
        list={props.suggestions?.length ? listId : undefined}
        onFocus={() => (focused.current = true)}
        onBlur={() => (focused.current = false)}
        onChange={(e) => {
          const v = e.target.value.normalize('NFC')
          setRaw(v)
          onChange(album ? splitAlbum(v) : splitTitle(v))
        }}
      />}
      {!chipsOnly && props.suggestions?.length ? (
        <datalist id={listId}>{props.suggestions.map((s) => <option key={s} value={s} />)}</datalist>
      ) : null}
      {chips && flat.length > 0 && (
        <div className="word-chips" aria-label="Kiểu chữ từng từ">
          {flat.map((f, i) => (
            <span key={i} className="chip-wrap">
              <button
                type="button"
                className={`word-chip ${f.w.style}`}
                title={f.w.style === 'script' ? 'Đang: chữ viết tay — bấm để đổi sang IN HOA' : 'Đang: IN HOA — bấm để đổi sang chữ viết tay'}
                onClick={() => set(i, { w: { ...f.w, style: f.w.style === 'script' ? 'serif' : 'script' } })}
              >
                {f.w.style === 'serif' ? f.w.text.toLocaleUpperCase('vi') : f.w.text}
              </button>
              {i < flat.length - 1 && (
                <button type="button" className={`br-toggle ${f.br ? 'on' : ''}`} title={f.br ? 'Đang xuống dòng — bấm để nối' : 'Bấm để xuống dòng ở đây'}
                  onClick={() => set(i, { br: !f.br })}>⏎</button>
              )}
            </span>
          ))}
        </div>
      )}
      {chips && flat.length > 1 && (
        <div className="title-lines" role="group" aria-label="Xếp dòng tên bài">
          <span className="muted small">Xếp dòng:</span>
          <button type="button" className={`small ${value.length === 1 ? 'on' : ''}`} aria-pressed={value.length === 1}
            title="Tất cả các từ trên cùng một hàng (chữ tự thu nhỏ cho vừa)"
            onClick={() => onChange([flat.map((f) => f.w)])}>1 hàng</button>
          {flat.length > 2 && (
            <button type="button" className={`small ${value.length === 2 ? 'on' : ''}`} aria-pressed={value.length === 2}
              title="Chia đều thành 2 hàng" onClick={() => {
                const h = Math.ceil(flat.length / 2)
                onChange([flat.slice(0, h).map((f) => f.w), flat.slice(h).map((f) => f.w)])
              }}>2 hàng</button>
          )}
          <button type="button" className="small ghost" title="Chia dòng và kiểu chữ như lúc mới gõ"
            onClick={() => onChange(album ? splitAlbum(titleText(value)) : splitTitle(titleText(value)))}>Tự động</button>
        </div>
      )}
      {chips && flat.length > 0 && <div className="muted small">Bấm vào từ để đổi <i>viết tay</i> ⇄ <b>IN HOA</b>; bấm ⏎ giữa hai từ để xuống dòng / nối dòng.</div>}
    </div>
  )
}

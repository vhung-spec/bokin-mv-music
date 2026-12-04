import { useState } from 'react'

export type View = 'bang' | 'timeline'

/** Chế độ màn dựng: "Bảng cảnh" (duyệt ảnh, thẻ lớn) hoặc "Timeline" (sóng nhạc + điểm cắt).
 *  Cảnh đang chọn và đầu phát nằm trong ngữ cảnh dự án nên giữ nguyên khi chuyển chế độ. */
export function useView(pid: string, area: string, fallback: View): [View, (v: View) => void] {
  const k = `view:${pid}:${area}`
  const [v, setV] = useState<View>(() => {
    try {
      return (sessionStorage.getItem(k) as View) || fallback
    } catch {
      return fallback
    }
  })
  return [v, (x: View) => {
    setV(x)
    try {
      sessionStorage.setItem(k, x)
    } catch {
      /* bỏ qua */
    }
  }]
}

export default function ViewToggle({ view, setView }: { view: View; setView: (v: View) => void }) {
  return (
    <div className="seg view-toggle" role="tablist" aria-label="Chế độ màn dựng">
      <button className={view === 'bang' ? 'on' : ''} onClick={() => setView('bang')} title="Thẻ ảnh lớn — để duyệt ảnh">▦ Bảng cảnh</button>
      <button className={view === 'timeline' ? 'on' : ''} onClick={() => setView('timeline')} title="Sóng nhạc và điểm cắt — để chỉnh nhạc">〰 Timeline</button>
    </div>
  )
}

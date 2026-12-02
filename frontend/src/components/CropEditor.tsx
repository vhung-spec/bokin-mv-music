import { useRef, useState } from 'react'
import { api } from '../api'
import { useProject } from '../project'
import type { Crop, ImageVersion, Scene } from '../types'
import { Modal } from '../util'

/** Chọn vùng cắt 16:9 trên ảnh/clip nguồn khác tỷ lệ. Vùng lưu theo tọa độ chuẩn hóa (0..1). */
export default function CropEditor({ scene, image, onClose }: { scene: Scene; image: ImageVersion; onClose: () => void }) {
  const ctx = useProject()
  const aspect = 16 / 9
  const srcA = image.width / image.height
  const maxW = srcA > aspect ? (image.height * aspect) / image.width : 1
  const init: Crop = scene.data.crop ?? { w: maxW, x: (1 - maxW) / 2, y: (1 - (maxW * image.width) / aspect / image.height) / 2 }
  const [c, setC] = useState<Crop>(init)
  const boxRef = useRef<HTMLDivElement>(null)
  const hN = (w: number) => (w * image.width) / aspect / image.height
  const clamp = (x: Crop): Crop => {
    const w = Math.min(maxW, Math.max(0.2, x.w))
    const h = hN(w)
    return { w, x: Math.min(Math.max(0, x.x), 1 - w), y: Math.min(Math.max(0, x.y), 1 - h) }
  }
  const drag = (e: React.MouseEvent) => {
    const rect = boxRef.current!.getBoundingClientRect()
    const x0 = e.clientX
    const y0 = e.clientY
    const s = c
    const mv = (ev: MouseEvent) => setC(clamp({ ...s, x: s.x + (ev.clientX - x0) / rect.width, y: s.y + (ev.clientY - y0) / rect.height }))
    const up = () => {
      window.removeEventListener('mousemove', mv)
      window.removeEventListener('mouseup', up)
    }
    window.addEventListener('mousemove', mv)
    window.addEventListener('mouseup', up)
  }
  return (
    <Modal title={`Vùng cắt 16:9 — Cảnh ${scene.number}`} onClose={onClose} wide>
      <p className="muted small">Kéo khung để chọn phần hình giữ lại khi xuất 1920×1080. Ảnh gốc {image.width}×{image.height}. Vùng cắt áp dụng cho cả ảnh và clip của cảnh.</p>
      <div className="crop-box" ref={boxRef}>
        <img src={image.url} alt="" draggable={false} />
        <div className="crop-rect" onMouseDown={drag} style={{ left: `${c.x * 100}%`, top: `${c.y * 100}%`, width: `${c.w * 100}%`, height: `${hN(c.w) * 100}%` }} />
      </div>
      <label className="inline">Thu phóng <input type="range" min={0.2} max={maxW} step={0.01} value={c.w} onChange={(e) => setC(clamp({ ...c, w: +e.target.value, x: c.x + (c.w - +e.target.value) / 2, y: c.y + (hN(c.w) - hN(+e.target.value)) / 2 }))} /></label>
      <div className="row-end">
        <button className="ghost" onClick={() => { ctx.run(api.patchScene(ctx.pid, scene.id, { data: { crop: null } })); onClose() }}>Mặc định (giữa ảnh)</button>
        <button className="primary" onClick={() => { ctx.run(api.patchScene(ctx.pid, scene.id, { data: { crop: c } }), 'Đã lưu vùng cắt'); onClose() }}>Lưu vùng cắt</button>
      </div>
    </Modal>
  )
}

import { useRef, useState } from 'react'
import { api } from '../api'
import { useProject } from '../project'
import type { Crop, ImageVersion, Scene } from '../types'
import { Modal } from '../util'
import { ASPECTS, cropFor } from './Player'

const RATIO: Record<string, number> = { '16:9': 16 / 9, '9:16': 9 / 16, '1:1': 1 }

/** Chọn vùng cắt theo từng tỷ lệ khung xuất (16:9, 9:16 dọc, 1:1). Tọa độ chuẩn hóa 0..1 theo ảnh gốc. */
export default function CropEditor({ scene, image, onClose }: { scene: Scene; image: ImageVersion; onClose: () => void }) {
  const ctx = useProject()
  const [aspect, setAspect] = useState(() => sessionStorage.getItem('aspect') || '16:9')
  const ratio = RATIO[aspect]
  const srcA = image.width / image.height
  const maxW = srcA > ratio ? (image.height * ratio) / image.width : 1
  const hN = (w: number) => (w * image.width) / ratio / image.height
  const center = (): Crop => ({ w: maxW, x: (1 - maxW) / 2, y: (1 - hN(maxW)) / 2 })
  const [c, setC] = useState<Crop>(() => cropFor(scene.data, aspect) ?? center())
  const boxRef = useRef<HTMLDivElement>(null)
  const clamp = (x: Crop): Crop => {
    const w = Math.min(maxW, Math.max(0.15, x.w))
    return { w, x: Math.min(Math.max(0, x.x), 1 - w), y: Math.min(Math.max(0, x.y), 1 - hN(w)) }
  }
  const switchAspect = (a: string) => {
    setAspect(a)
    const r = RATIO[a]
    const mw = srcA > r ? (image.height * r) / image.width : 1
    const h = (w: number) => (w * image.width) / r / image.height
    setC(cropFor(scene.data, a) ?? { w: mw, x: (1 - mw) / 2, y: (1 - h(mw)) / 2 })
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
  const save = (crop: Crop | null) => {
    const data = aspect === '16:9' ? { crop } : { crops: { [aspect]: crop } }
    ctx.run(api.patchScene(ctx.pid, scene.id, { data }), crop ? 'Đã lưu vùng cắt' : 'Đã đặt lại vùng cắt mặc định')
    onClose()
  }
  return (
    <Modal title={`Vùng cắt — Cảnh ${scene.number}`} onClose={onClose} wide>
      <div className="gen-row">
        <span className="small">Tỷ lệ khung xuất:</span>
        <div className="seg">
          {ASPECTS.map((a) => <button key={a.key} className={aspect === a.key ? 'on' : ''} onClick={() => switchAspect(a.key)}>{a.label}</button>)}
        </div>
        <span className="muted small">Ảnh gốc {image.width}×{image.height}. Vùng cắt áp dụng cho cả ảnh và clip của cảnh, riêng cho từng tỷ lệ.</span>
      </div>
      <div className="crop-box" ref={boxRef}>
        <img src={image.url} alt="" draggable={false} />
        <div className="crop-rect" onMouseDown={drag} style={{ left: `${c.x * 100}%`, top: `${c.y * 100}%`, width: `${c.w * 100}%`, height: `${hN(c.w) * 100}%` }} />
      </div>
      <label className="inline">Thu phóng <input type="range" min={0.15} max={maxW} step={0.01} value={c.w}
        onChange={(e) => setC(clamp({ ...c, w: +e.target.value, x: c.x + (c.w - +e.target.value) / 2, y: c.y + (hN(c.w) - hN(+e.target.value)) / 2 }))} /></label>
      <div className="row-end">
        <button className="ghost" onClick={() => save(null)}>Mặc định (giữa ảnh)</button>
        <button className="primary" onClick={() => save(c)}>Lưu vùng cắt {aspect}</button>
      </div>
    </Modal>
  )
}

export const pct = (v: number) => `${Math.round(v * 100)}%`

export default function Slider(p: { label: string; min: number; max: number; value: number; onChange: (v: number) => void; title?: string }) {
  return (
    <label className="slider" title={p.title}>
      <span>{p.label}</span>
      <input type="range" min={p.min} max={p.max} step={0.01} value={p.value} onChange={(e) => p.onChange(Number(e.target.value))} />
      <span className="val">{pct(p.value)}</span>
    </label>
  )
}

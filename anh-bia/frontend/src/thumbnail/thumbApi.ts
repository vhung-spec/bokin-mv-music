/** API ảnh bìa (/api/thumbnails …) — danh sách ở anh-bia/backend/anhbia/routes.py. */
import { req } from '../api'
import type { ThemeId } from './engine/brand'
import type { Design, Side, TemplateId, TitleLines } from './engine/design'
import type { Face } from './engine/render'
import type { Catalog } from './engine/checks'

export interface ThumbVersion {
  n: number
  url: string
  download_url: string
  filename: string
  width: number
  height: number
  bytes: number
  created_at: string
  created_by?: string | null
}
export interface ThumbRecord {
  id: string
  name: string
  background: { url: string; width: number; height: number }
  faces: (Face & { score?: number })[]
  design: Design | null
  hints: { title?: string; singer?: string; composer?: string }
  rev: number
  versions: ThumbVersion[]
  youtube?: { video_id: string; version: number; at: string; by?: string | null }[]
  /** "Claude đề xuất": lần gần nhất + số lần / tổng chi phí */
  ai?: { last?: AiRun; calls?: number; cost_usd?: number }
  /** tách nền ca sĩ (máy chủ chạy nền); {} = chưa tách */
  cutout?: Cutout
  /** "nền mới" để ghép ca sĩ lên */
  backdrop?: { url: string; width: number; height: number } | null
  created_at: string
  updated_at: string
  created_by?: string | null
}
export interface Cutout {
  status?: 'pending' | 'running' | 'done' | 'error'
  /** mask.png: PNG alpha = độ che của người */
  url?: string
  width?: number
  height?: number
  bbox?: { x: number; y: number; w: number; h: number } | null
  area?: number
  model?: string
  seconds?: number
  error?: string
  at?: string
}
export interface SegStatus {
  enabled: boolean
  auto: boolean
  model: string
  label?: string
  downloaded?: boolean
  ready: boolean
  status: string
}
export interface AiStatus {
  configured: boolean
  status: string
  model: string
  /** khóa lấy từ đâu: env (biến môi trường máy chủ) | file (nhập trong app) */
  key_source?: string
}
export interface AiProposal {
  label: string
  why: string
  template: TemplateId
  side: Side
  theme: ThemeId
  title_lines: TitleLines
  kicker: string
  singer: string
  credit_label: string
  composer: string
  album_label: string
  subtitle: string
  serif_font: string
  script_font: string
  text_scale: number
  glow: number
  shade: number
  sparkle: boolean
  swash: boolean
  /** chỉ khi ảnh bìa đã tách nền ca sĩ (bản ghi cũ có thể không có) */
  person_behind?: boolean
  rim_light?: number
  background_dim?: number
}
export interface AiRun {
  at: string
  by?: string | null
  model: string
  note?: string | null
  input_tokens: number
  output_tokens: number
  cost_usd: number
  seconds: number
  result: { image_notes: string; proposals: AiProposal[]; background_advice: string; background_prompt: string }
}
export interface ThumbSummary {
  id: string
  name: string
  background_url: string
  latest_url: string | null
  versions: number
  updated_at: string
  created_by?: string | null
}

const B = '/api/thumbnails'
const file = (f: Blob, name: string, extra: Record<string, string> = {}) => {
  const fd = new FormData()
  fd.append('file', f, name)
  for (const [k, v] of Object.entries(extra)) fd.append(k, v)
  return fd
}

export interface TrashItem {
  id: string
  name: string
  background_url: string
  latest_url: string | null
  versions: number
  deleted_at: string
  deleted_by?: string | null
  purge_at: string
}

export const thumbApi = {
  list: () => req<{ items: ThumbSummary[]; trash: number; trash_days: number }>('GET', B),
  trash: () => req<{ items: TrashItem[]; days: number }>('GET', `${B}/trash`),
  restore: (id: string) => req<ThumbRecord>('POST', `${B}/${id}/restore`),
  purge: (id: string) => req<{ ok: boolean }>('DELETE', `${B}/${id}/purge`),
  emptyTrash: () => req<{ purged: number }>('DELETE', `${B}/trash`),
  create: (f: File, info: { name?: string; singer?: string; composer?: string } = {}) =>
    req<ThumbRecord>('POST', B, undefined, file(f, f.name || 'anh-nen.png',
      Object.fromEntries(Object.entries(info).filter(([, v]) => v)) as Record<string, string>)),
  get: (id: string) => req<ThumbRecord>('GET', `${B}/${id}`),
  save: (id: string, patch: { name?: string; design?: Design | null; base_rev?: number; hints?: ThumbRecord['hints'] }) => req<ThumbRecord>('PUT', `${B}/${id}`, patch),
  background: (id: string, f: File, baseRev: number) =>
    req<ThumbRecord>('POST', `${B}/${id}/background`, undefined, file(f, f.name || 'anh-nen.png', { base_rev: String(baseRev) })),
  /** baseRev: máy chủ từ chối (409) nếu ảnh bìa vừa bị người khác sửa. keepDesign: chỉ lưu design kèm phiên bản. */
  export: (id: string, jpeg: Blob, design: Design, baseRev: number, keepDesign = false) =>
    req<{ version: ThumbVersion; thumbnail: ThumbRecord }>('POST', `${B}/${id}/export`, undefined,
      file(jpeg, 'bia.jpg', { design: JSON.stringify(design), base_rev: String(baseRev), ...(keepDesign ? { keep_design: '1' } : {}) })),
  duplicate: (id: string, name?: string) => req<ThumbRecord>('POST', `${B}/${id}/duplicate`, name ? { name } : {}),
  remove: (id: string) => req<{ ok: boolean }>('DELETE', `${B}/${id}`),
  catalog: () => req<Catalog>('GET', `${B}/catalog`),
  saveCatalog: (c: Catalog) => req<Catalog>('PUT', `${B}/catalog`, c),
  brand: () => req<{ logo_url: string | null }>('GET', `${B}/brand`),
  uploadLogo: (f: File) => req<{ logo_url: string | null }>('POST', `${B}/brand/logo`, undefined, file(f, f.name || 'logo.png')),
  resetLogo: () => req<{ logo_url: string | null }>('DELETE', `${B}/brand/logo`),
  youtubeStatus: () => req<{ configured: boolean; status: string }>('GET', `${B}/youtube-status`),
  segStatus: () => req<SegStatus>('GET', `${B}/segment-status`),
  cutout: (id: string) => req<ThumbRecord>('POST', `${B}/${id}/cutout`),
  backdrop: (id: string, f: File, baseRev: number) =>
    req<ThumbRecord>('POST', `${B}/${id}/backdrop`, undefined, file(f, f.name || 'nen-moi.png', { base_rev: String(baseRev) })),
  removeBackdrop: (id: string, baseRev: number) => req<ThumbRecord>('DELETE', `${B}/${id}/backdrop?base_rev=${baseRev}`),
  aiStatus: () => req<AiStatus>('GET', `${B}/ai-status`),
  saveAiKey: (key: string) => req<AiStatus>('PUT', `${B}/ai-key`, { key }),
  suggest: (id: string, note?: string) =>
    req<AiRun & { calls: number; total_cost_usd: number }>('POST', `${B}/${id}/suggest`, note ? { note } : {}),
  setYoutube: (id: string, video: string, version?: number) =>
    req<{ ok: boolean; video_id: string; message: string }>('POST', `${B}/${id}/youtube`, { video, ...(version ? { version } : {}) }),
}

const imgCache = new Map<string, Promise<HTMLImageElement>>()
/** Tải ảnh (cùng nguồn) cho canvas — có bộ nhớ đệm theo URL. */
export function loadImage(url: string): Promise<HTMLImageElement> {
  let p = imgCache.get(url)
  if (!p) {
    p = new Promise((res, rej) => {
      const im = new Image()
      im.onload = () => res(im)
      im.onerror = () => {
        imgCache.delete(url)
        rej(new Error('Không tải được ảnh: ' + url))
      }
      im.src = url
    })
    imgCache.set(url, p)
  }
  return p
}

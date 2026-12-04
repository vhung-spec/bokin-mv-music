/**
 * API + kiểu dữ liệu cho Bảng Google Flow thủ công: mã take (MV023_C14_imgV03_take02), nhận diện tệp nhập về,
 * so khung hình để gợi ý cảnh, nhập tệp kèm mã take. (Backend: backend/bokin/flow_routes.py + flow_pack.py)
 */
import { ApiError } from './api'
import type { FlowRef, FlowRow, ProjectState } from './types'

const P = (pid: string) => `/api/projects/${pid}`

async function call<T>(method: string, url: string, body?: unknown, form?: FormData): Promise<T> {
  const res = await fetch(url, {
    method,
    headers: form ? undefined : body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
  })
  if (!res.ok) {
    let msg = `Lỗi ${res.status}`
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
      if (res.status === 401 && j.code === 'auth_required') window.dispatchEvent(new Event('bokin-auth'))
    } catch {
      /* ignore */
    }
    throw new ApiError(msg)
  }
  return (await res.json()) as T
}

export type FlowMode = 'image' | 'video'

/** Một take đã nhập (ghi ở params.flow_take của clip/ảnh). */
export interface FlowTakeRec {
  code: string
  take: number
  image_version: number
  record_id: string
  file_name?: string
}

export interface FlowTakeRow extends FlowRow {
  project_code: string
  /** mã take tiếp theo, null khi cảnh chưa có ảnh duyệt (chế độ video) */
  take_code: string | null
  take: number | null
  take_image_version: number | null
  /** tên tệp đề nghị: <mã take>.mp4 / .png */
  suggested_filename: string | null
  flow_takes: FlowTakeRec[]
  needs_update?: boolean
}

export interface FlowBoardT {
  mode: FlowMode
  rows: FlowTakeRow[]
  flow_url: string
  refs: FlowRef[]
  project_code: string
}

export type MatchStatus = 'ok' | 'anh_cu' | 'sai_du_an' | 'khong_ro' | 'nhieu_kha_nang' | 'khong_khop'

export interface FlowSceneBrief {
  scene_id: string
  code: string
  number: number
  label: string
  image_id: string | null
  image_version: number | null
  image_url: string | null
  thumb_url: string | null
}

export interface MatchFile {
  name: string
  parts: { project_code: string; scene_number: number; image_version: number | null; take: number | null; text: string } | null
  status: MatchStatus
  status_text: string
  message: string
  scene_id: string | null
  image_id: string | null
  image_version: number | null
  approved_image_version: number | null
  take: number | null
  take_code: string | null
  duplicate: boolean
  other_project: { code: string; id?: string; name?: string } | null
  candidates: FlowSceneBrief[]
}

export interface MatchResult {
  mode: FlowMode
  project_code: string
  files: MatchFile[]
  scenes: FlowSceneBrief[]
}

export interface RankRow extends FlowSceneBrief {
  score: number
  approved_score: number | null
  match_image_id: string
  match_image_version: number
  match_image_url: string
  match_thumb_url: string
  match_is_approved: boolean
}

export interface FlowImportInfo {
  kind: 'clip' | 'image'
  record_id: string
  version: number
  scene_id: string
  image_id: string | null
  image_version: number
  take: number
  take_code: string
  file_name: string
  needs_update: boolean
  warnings: string[]
}

export type FlowImportResult = ProjectState & { flow_import: FlowImportInfo }

export const flowApi = {
  board: (pid: string, mode: FlowMode) => call<FlowBoardT>('GET', `${P(pid)}/flow-board?mode=${mode}`),
  match: (pid: string, mode: FlowMode, names: string[]) =>
    call<MatchResult>('POST', `${P(pid)}/flow/match`, { mode, files: names.map((name) => ({ name })) }),
  rank: (pid: string, frame: Blob, sceneIds: string[] = []) => {
    const f = new FormData()
    f.append('file', frame, frame instanceof File ? frame.name : 'khung.jpg')
    if (sceneIds.length) f.append('scene_ids', sceneIds.join(','))
    return call<{ frame: { width: number; height: number }; ranking: RankRow[] }>('POST', `${P(pid)}/flow/rank`, undefined, f)
  },
  importFile: (pid: string, file: File, sceneId: string, mode: FlowMode, imageId: string | null = null, takeCode: string | null = null,
    tool: MotionTool | null = null, lipsync: boolean | null = null) => {
    const f = new FormData()
    f.append('file', file)
    f.append('scene_id', sceneId)
    f.append('mode', mode)
    if (imageId) f.append('image_id', imageId)
    if (takeCode) f.append('take_code', takeCode)
    if (tool) f.append('tool', tool)
    if (lipsync !== null) f.append('lipsync', lipsync ? 'true' : 'false')
    return call<FlowImportResult>('POST', `${P(pid)}/flow/import`, undefined, f)
  },
  /** đoạn nhạc (mix) / giọng tách (vocal) đúng mốc của cảnh, WAV 48 kHz */
  audioSliceUrl: (pid: string, sceneId: string, source: 'mix' | 'vocal') => `${P(pid)}/scenes/${sceneId}/audio-slice?source=${source}`,
}

/** Công cụ nhân viên dùng để làm chuyển động (khớp flow_pack.TOOLS ở backend). */
export type MotionTool = 'flow' | 'kling' | 'runway' | 'hailuo' | 'hedra' | 'khac_ai' | 'dung_tay'
export const MOTION_TOOLS: { key: MotionTool; label: string }[] = [
  { key: 'flow', label: 'Google Flow (credit gói)' },
  { key: 'kling', label: 'Kling' },
  { key: 'runway', label: 'Runway' },
  { key: 'hailuo', label: 'Hailuo / MiniMax' },
  { key: 'hedra', label: 'Hedra (hát nhép)' },
  { key: 'khac_ai', label: 'Công cụ AI khác' },
  { key: 'dung_tay', label: 'Dựng tay (After Effects / Premiere…)' },
]
const TOOL_KEY = 'bokin.motionTool'
export function savedTool(): MotionTool {
  try {
    const v = localStorage.getItem(TOOL_KEY) as MotionTool | null
    if (v && MOTION_TOOLS.some((t) => t.key === v)) return v
  } catch {
    /* ignore */
  }
  return 'flow'
}
export function saveTool(t: MotionTool) {
  try {
    localStorage.setItem(TOOL_KEY, t)
  } catch {
    /* ignore */
  }
}

export const STATUS_LABEL: Record<MatchStatus, { text: string; color: string; bg: string }> = {
  ok: { text: 'Khớp mã', color: 'var(--green)', bg: 'rgba(63, 191, 127, 0.16)' },
  anh_cu: { text: 'Ảnh cũ', color: 'var(--amber)', bg: 'rgba(231, 179, 65, 0.18)' },
  sai_du_an: { text: 'Mã dự án khác', color: 'var(--red)', bg: 'rgba(239, 91, 91, 0.16)' },
  khong_ro: { text: 'Không có mã', color: 'var(--amber)', bg: 'rgba(231, 179, 65, 0.18)' },
  nhieu_kha_nang: { text: 'Nhiều khả năng', color: 'var(--amber)', bg: 'rgba(231, 179, 65, 0.18)' },
  khong_khop: { text: 'Không khớp', color: 'var(--red)', bg: 'rgba(239, 91, 91, 0.16)' },
}

/** Trạng thái cần người dựng so khung hình và xác nhận cảnh trước khi nhập. */
export const NEEDS_PICK: MatchStatus[] = ['khong_ro', 'nhieu_kha_nang', 'sai_du_an', 'khong_khop']

export async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    const t = document.createElement('textarea')
    t.value = text
    document.body.appendChild(t)
    t.select()
    document.execCommand('copy')
    t.remove()
  }
}

/** Khung hình đầu của video (tua tới 0,05 giây -> canvas -> JPEG), hoặc chính ảnh nếu là ảnh. */
export async function firstFrame(file: File, maxW = 640): Promise<Blob> {
  if (file.type.startsWith('image/')) return file
  const url = URL.createObjectURL(file)
  const v = document.createElement('video')
  try {
    v.muted = true
    v.playsInline = true
    v.preload = 'auto'
    const wait = (ev: 'loadeddata' | 'seeked') =>
      new Promise<void>((resolve, reject) => {
        const t = window.setTimeout(() => reject(new Error('Hết thời gian đọc video')), 20000)
        v.addEventListener(ev, () => { window.clearTimeout(t); resolve() }, { once: true })
        v.addEventListener('error', () => { window.clearTimeout(t); reject(new Error('Trình duyệt không đọc được video này')) }, { once: true })
      })
    const loaded = wait('loadeddata')
    v.src = url
    await loaded
    const seeked = wait('seeked')
    v.currentTime = Math.min(0.05, (v.duration || 1) / 2)
    await seeked
    const w = v.videoWidth || 640
    const h = v.videoHeight || 360
    const k = Math.min(1, maxW / w)
    const c = document.createElement('canvas')
    c.width = Math.round(w * k)
    c.height = Math.round(h * k)
    const g = c.getContext('2d')
    if (!g) throw new Error('Không tạo được canvas')
    g.drawImage(v, 0, 0, c.width, c.height)
    return await new Promise<Blob>((resolve, reject) =>
      c.toBlob((b) => (b ? resolve(b) : reject(new Error('Không trích được khung hình'))), 'image/jpeg', 0.85))
  } finally {
    v.removeAttribute('src')
    v.load()
    URL.revokeObjectURL(url)
  }
}

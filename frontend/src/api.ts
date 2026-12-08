import type { ProjectState, ProjectSummary, Settings, MotionPlan, Job, User, AuditRow, CostReport, FlowBoardData, ExportCheck, InboxItem,
  AssignBoard, SceneTicket, ToolPreset, Person, Round, OpsReport, CostEntry } from './types'

export class ApiError extends Error {
  status = 0
}

let pending = 0
let lastSaved: Date | null = null
const listeners = new Set<() => void>()
export function saveStatus() {
  return { pending, lastSaved }
}
export function onSaveStatus(fn: () => void) {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}
function emit() {
  listeners.forEach((f) => f())
}

export async function req<T>(method: string, url: string, body?: unknown, form?: FormData): Promise<T> {
  const mutating = method !== 'GET'
  if (mutating) {
    pending++
    emit()
  }
  try {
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
      const err = new ApiError(msg)
      err.status = res.status
      throw err
    }
    const data = (await res.json()) as T
    if (mutating) lastSaved = new Date()
    return data
  } finally {
    if (mutating) {
      pending--
      emit()
    }
  }
}

export const newKey = () =>
  (crypto as any).randomUUID ? (crypto as any).randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`

const P = (pid: string) => `/api/projects/${pid}`

export const api = {
  settings: () => req<Settings>('GET', '/api/settings'),
  projects: () => req<ProjectSummary[]>('GET', '/api/projects'),
  createProject: (name: string, brief: object) => req<ProjectState>('POST', '/api/projects', { name, brief }),
  project: (pid: string) => req<ProjectState>('GET', P(pid)),
  patchProject: (pid: string, patch: object) => req<ProjectState>('PATCH', P(pid), patch),
  deleteProject: (pid: string) => req<{ ok: boolean }>('DELETE', P(pid)),
  importProject: (file: File) => {
    const f = new FormData()
    f.append('file', file)
    return req<ProjectState>('POST', '/api/projects/import', undefined, f)
  },
  uploadAudio: (pid: string, file: File) => {
    const f = new FormData()
    f.append('file', file)
    return req<ProjectState>('POST', `${P(pid)}/audio`, undefined, f)
  },
  peaks: (pid: string) => req<{ per_sec: number; data: number[] }>('GET', `${P(pid)}/audio/peaks`),
  analysis: (pid: string) => req<{ tempo: number; beats: number[]; downbeats: number[]; novelty: { t: number }[] }>('GET', `${P(pid)}/audio/analysis`),
  setLyrics: (pid: string, raw: string) => req<ProjectState>('PUT', `${P(pid)}/lyrics`, { raw }),
  lyricsFile: (pid: string, file: File) => {
    const f = new FormData()
    f.append('file', file)
    return req<ProjectState>('POST', `${P(pid)}/lyrics/file`, undefined, f)
  },
  setLines: (pid: string, lines: object[]) => req<ProjectState>('PUT', `${P(pid)}/lyrics/lines`, { lines }),
  redraft: (pid: string, vocal_start: number | null, vocal_end: number | null = null) =>
    req<ProjectState>('POST', `${P(pid)}/lyrics/redraft`, { vocal_start, vocal_end }),
  script: (pid: string, kind: string, body: object) => req<Job>('POST', `${P(pid)}/script/${kind}`, body),
  chooseStory: (pid: string, option_id: string | null, custom?: object) =>
    req<ProjectState>('POST', `${P(pid)}/story/choose`, { option_id, custom }),
  addRef: (pid: string, file: File, entity_type: string, entity_key: string, label = '') => {
    const f = new FormData()
    f.append('file', file)
    f.append('entity_type', entity_type)
    f.append('entity_key', entity_key)
    f.append('label', label)
    return req<ProjectState>('POST', `${P(pid)}/refs`, undefined, f)
  },
  delRef: (pid: string, rid: string) => req<ProjectState>('DELETE', `${P(pid)}/refs/${rid}`),
  segment: (pid: string, count: number | null) => req<ProjectState>('POST', `${P(pid)}/scenes/segment`, { count, replace: true }),
  draftScenes: (pid: string, count: number, planned: number) => req<ProjectState>('POST', `${P(pid)}/scenes/draft`, { count, planned }),
  fitAudio: (pid: string) => req<ProjectState>('POST', `${P(pid)}/scenes/fit-audio`),
  addScene: (pid: string, after_id: string | null) => req<ProjectState>('POST', `${P(pid)}/scenes`, { after_id }),
  patchScene: (pid: string, sid: string, patch: object) => req<ProjectState>('PATCH', `${P(pid)}/scenes/${sid}`, patch),
  chooseOption: (pid: string, sid: string, option_id: string | null, custom?: object) =>
    req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/choose`, { option_id, custom }),
  composePrompt: (pid: string, sid: string) => req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/compose-prompt`),
  cut: (pid: string, sid: string, end: number) => req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/cut`, { end }),
  split: (pid: string, sid: string, t: number | null) => req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/split`, { t }),
  mergeNext: (pid: string, sid: string) => req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/merge-next`),
  deleteScene: (pid: string, sid: string) => req<ProjectState>('DELETE', `${P(pid)}/scenes/${sid}`),
  reorder: (pid: string, order: string[]) => req<ProjectState>('POST', `${P(pid)}/scenes/reorder`, { order }),
  genImages: (pid: string, sid: string, body: object) => req<{ jobs: Job[] }>('POST', `${P(pid)}/scenes/${sid}/images/generate`, body),
  uploadImage: (pid: string, sid: string, file: File, origin: string | null = null) => {
    const f = new FormData()
    f.append('file', file)
    if (origin) f.append('origin', origin)
    return req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/images/upload`, undefined, f)
  },
  approveImage: (pid: string, sid: string, iid: string, expected?: string | null) =>
    req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/images/${iid}/approve${expected !== undefined ? `?expected=${encodeURIComponent(expected ?? '')}` : ''}`),
  unlock: (pid: string, sid: string) => req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/unlock`),
  motionEstimate: (pid: string, scene_ids: string[], provider: string, variants: number) =>
    req<MotionPlan>('POST', `${P(pid)}/motion/estimate`, { scene_ids, provider, variants }),
  motionGenerate: (pid: string, scene_ids: string[], provider: string, variants: number, idempotency_key: string) =>
    req<{ jobs: Job[] }>('POST', `${P(pid)}/motion/generate`, { scene_ids, provider, variants, idempotency_key }),
  uploadClip: (pid: string, sid: string, file: File, image_id: string | null, origin: string | null = null) => {
    const f = new FormData()
    f.append('file', file)
    if (image_id) f.append('image_id', image_id)
    if (origin) f.append('origin', origin)
    return req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/clips/upload`, undefined, f)
  },
  approveClip: (pid: string, sid: string, clip_id: string | null, expected?: string | null) =>
    req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/clips/approve`, { clip_id, ...(expected !== undefined ? { expected: expected ?? '' } : {}) }),
  trimToClip: (pid: string, sid: string) => req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/trim-to-clip`),
  exportJob: (pid: string, kind: string, idempotency_key: string, aspect = '16:9', karaoke: boolean | null = null, temp_ack?: string[]) =>
    req<Job>('POST', `${P(pid)}/export`, { kind, idempotency_key, aspect, karaoke, ...(temp_ack ? { temp_ack } : {}) }),
  exportPlan: (pid: string, kind: string, aspect = '16:9') =>
    req<{ snapshot: any[]; warnings: string[]; duration: number; size: number[] }>('GET', `${P(pid)}/export/plan?kind=${kind}&aspect=${encodeURIComponent(aspect)}`),
  extendClip: (pid: string, sid: string, cid: string, provider: string, idempotency_key: string) =>
    req<Job>('POST', `${P(pid)}/scenes/${sid}/clips/${cid}/extend`, { provider, idempotency_key }),
  uploadVocal: (pid: string, file: File) => {
    const f = new FormData()
    f.append('file', file)
    return req<ProjectState>('POST', `${P(pid)}/audio/vocal`, undefined, f)
  },
  alignLyrics: (pid: string, idempotency_key: string) => req<Job>('POST', `${P(pid)}/lyrics/align`, { idempotency_key }),
  runQa: (pid: string, idempotency_key: string) => req<Job>('POST', `${P(pid)}/qa`, { idempotency_key }),
  library: () => req<{ items: any[]; styles: any[] }>('GET', '/api/library'),
  librarySave: (pid: string, kind: string, key: string) => req<any>('POST', `${P(pid)}/library/save`, { kind, key }),
  libraryUse: (pid: string, item_id: string) => req<ProjectState>('POST', `${P(pid)}/library/use`, { item_id }),
  libraryDelete: (item_id: string) => req<{ ok: boolean }>('DELETE', `/api/library/${item_id}`),
  applyStyle: (pid: string, preset_id: string) => req<ProjectState>('POST', `${P(pid)}/style`, { preset_id }),
  authMe: () => req<{ auth: boolean; user: User | null; needs_setup: boolean }>('GET', '/api/auth/me'),
  login: (username: string, password: string) => req<{ user: User }>('POST', '/api/auth/login', { username, password }),
  setupAdmin: (username: string, password: string, display_name: string) =>
    req<{ user: User }>('POST', '/api/auth/setup', { username, password, display_name }),
  logout: () => req<{ ok: boolean }>('POST', '/api/auth/logout'),
  users: () => req<User[]>('GET', '/api/users'),
  createUser: (body: object) => req<User>('POST', '/api/users', body),
  patchUser: (uid: string, body: object) => req<User>('PATCH', `/api/users/${uid}`, body),
  audit: (pid: string) => req<AuditRow[]>('GET', `${P(pid)}/audit`),
  addComment: (pid: string, text: string, scene_id: string | null, t: number | null, extra: { kind?: 'note' | 'fix'; tag?: string | null; area?: string } = {}) =>
    req<ProjectState>('POST', `${P(pid)}/comments`, { text, scene_id, t, ...extra }),
  setComment: (cid: string, status: 'open' | 'resolved', resolved_note?: string) =>
    req<ProjectState>('PATCH', `/api/comments/${cid}`, { status, ...(resolved_note !== undefined ? { resolved_note } : {}) }),
  saveReview: (pid: string, decision: 'approved' | 'needs_fix', note: string, watched: object | null) =>
    req<ProjectState>('POST', `${P(pid)}/review`, { decision, note, watched }),
  exportCheck: (pid: string) => req<ExportCheck>('GET', `${P(pid)}/export/check`),
  inbox: () => req<{ role: string | null; items: InboxItem[] }>('GET', '/api/inbox'),
  costReport: (month: string | null) => req<CostReport>('GET', `/api/reports/costs${month ? `?month=${month}` : ''}`),
  ytDefaults: (pid: string) =>
    req<{ configured: boolean; status: string; meta: { title: string; description: string; tags: string[]; privacy: string } }>('GET', `${P(pid)}/youtube/defaults`),
  ytThumbnail: (pid: string, scene_id: string | null, title: string) =>
    req<{ path: string; url: string }>('POST', `${P(pid)}/youtube/thumbnail`, { scene_id, title }),
  ytUpload: (pid: string, body: object) => req<Job>('POST', `${P(pid)}/youtube`, body),
  flowScene: (pid: string, sid: string) =>
    req<{ code: string; prompt: string; seconds: number; flow_seconds: number; image_url: string | null; image_id: string | null; flow_url: string }>('GET', `${P(pid)}/scenes/${sid}/flow`),
  flowPackUrl: (pid: string, sceneIds: string[] = [], mode: 'image' | 'video' = 'video') =>
    `${P(pid)}/flow-pack?mode=${mode}${sceneIds.length ? `&scenes=${sceneIds.join(',')}` : ''}`,
  flowBoard: (pid: string, mode: 'image' | 'video') => req<FlowBoardData>('GET', `${P(pid)}/flow-board?mode=${mode}`),
  providerModels: (service: string, provider: string) =>
    req<{ models: string[]; selected: string | null; configured?: string; error?: string }>('GET', `/api/settings/models?service=${service}&provider=${provider}`),
  setSinger: (pid: string, body: object) => req<ProjectState>('POST', `${P(pid)}/singer`, body),
  vocalCheck: (pid: string) => req<ProjectState>('POST', `${P(pid)}/audio/vocal/check`),
  vocalFix: (pid: string) => req<ProjectState>('POST', `${P(pid)}/audio/vocal/fix`),
  analyzeVoice: (pid: string) => req<ProjectState>('POST', `${P(pid)}/audio/voice`),
  snapVoice: (pid: string) => req<ProjectState>('POST', `${P(pid)}/lyrics/snap-voice`),
  applySections: (pid: string) => req<ProjectState>('POST', `${P(pid)}/sections`),
  splitPause: (pid: string, sid: string, max_len: number | null = null) => req<ProjectState>('POST', `${P(pid)}/scenes/${sid}/split-pause`, { max_len }),
  clipLipsync: (pid: string, sid: string, cid: string, provider: string, idempotency_key: string) =>
    req<Job>('POST', `${P(pid)}/scenes/${sid}/clips/${cid}/lipsync`, { provider, idempotency_key }),
  lipsyncCheck: (pid: string, sid: string, idempotency_key: string) => req<Job>('POST', `${P(pid)}/scenes/${sid}/lipsync/check`, { idempotency_key }),
  lipsyncDrift: (pid: string, idempotency_key: string) => req<Job>('POST', `${P(pid)}/lipsync/drift`, { idempotency_key }),
  jobs: (pid: string, active = false) => req<Job[]>('GET', `${P(pid)}/jobs${active ? '?active=true' : ''}`),
  cancelJob: (jid: string) => req<Job>('POST', `/api/jobs/${jid}/cancel`),
  checkJob: (jid: string) => req<{ job: Job; found: boolean | null; message: string }>('POST', `/api/jobs/${jid}/check`),
  attachJob: (jid: string, provider_job_id: string) => req<Job>('POST', `/api/jobs/${jid}/attach`, { provider_job_id }),
  // 1.4 — bộ ảnh chuẩn ca sĩ, thử 3 cảnh, diễn biến cảm xúc
  setLook: (pid: string, body: object) => req<ProjectState>('POST', `${P(pid)}/singer/look`, body),
  imageTrial: (pid: string, action: string, extra: { scene_ids?: string[]; note?: string } = {}) =>
    req<ProjectState>('POST', `${P(pid)}/image-trial`, { action, ...extra }),
  saveArc: (pid: string, items: object[]) => req<ProjectState>('PUT', `${P(pid)}/arc`, { items }),
  arcTemplate: (pid: string) => req<ProjectState>('POST', `${P(pid)}/arc/template`),
  // 1.4 Đợt 2 — giao cảnh, nhận clip, trả sửa
  people: () => req<Person[]>('GET', '/api/people'),
  assignBoard: (pid: string) => req<AssignBoard>('GET', `${P(pid)}/assignments`),
  assign: (pid: string, body: { scene_ids: string[]; assignee_id?: string | null; assignee?: string | null; due?: string | null; tool?: string | null; end_frame?: boolean; ref_clip?: boolean }) =>
    req<{ batch_id: string; created: string[]; updated: string[]; skipped: { scene_id: string; reason: string }[]; board: AssignBoard }>('POST', `${P(pid)}/assignments`, body),
  patchAssignment: (aid: string, body: object) => req<AssignBoard>('PATCH', `/api/assignments/${aid}`, body),
  approveRound: (aid: string, expected_rev: number, accept_source_change = false) =>
    req<AssignBoard>('POST', `/api/assignments/${aid}/approve`, { expected_rev, accept_source_change }),
  returnRound: (aid: string, body: { expected_rev: number; reason: string; note: string; t: number | null; due?: string | null }) =>
    req<{ next: Round | null; board: AssignBoard }>('POST', `/api/assignments/${aid}/return`, body),
  cancelRound: (aid: string, expected_rev: number) => req<AssignBoard>('POST', `/api/assignments/${aid}/cancel`, { expected_rev }),
  assignPackUrl: (pid: string, ids: string[]) => `${P(pid)}/assignments/pack?ids=${ids.join(',')}`,
  sceneTicket: (pid: string, sid: string, tool?: string | null) => req<SceneTicket>('GET', `${P(pid)}/scenes/${sid}/ticket${tool ? `?tool=${tool}` : ''}`),
  translate: (pid: string, scene_ids: string[], provider: string | null) =>
    req<Job>('POST', `${P(pid)}/translate`, { scene_ids, provider, idempotency_key: newKey() }),
  setMotionEn: (pid: string, sid: string, body: object) => req<SceneTicket>('PUT', `${P(pid)}/scenes/${sid}/motion-en`, body),
  toolPresets: () => req<ToolPreset[]>('GET', '/api/tool-presets'),
  saveToolPreset: (body: object) => req<ToolPreset[]>('PUT', '/api/tool-presets', body),
  // 1.4 Đợt 3 — đo lường sản xuất, chi phí theo lô
  ops: (pid: string) => req<OpsReport>('GET', `${P(pid)}/ops`),
  addCost: (pid: string, body: object) => req<CostEntry & { duplicate: boolean }>('POST', `${P(pid)}/cost-entries`, body),
  deleteCost: (eid: string) => req<OpsReport>('DELETE', `/api/cost-entries/${eid}`),
  retryJob: (jid: string, idempotency_key: string, confirm = false) => req<Job>('POST', `/api/jobs/${jid}/retry`, { idempotency_key, confirm }),
}

export interface LyricWord { w: string; t: number }
export interface LyricLine {
  id: string
  text: string
  start: number | null
  end: number | null
  draft: boolean
  section: string | null
  words?: LyricWord[]
  words_manual?: boolean
}

export interface Brief {
  title?: string
  idea?: string
  genre?: string
  mv_type?: string
  setting?: string
  region?: string
  era?: string
  visual_style?: string
  notes?: string
}

export interface StoryOption {
  id: string
  title: string
  angle: string
  protagonist: string
  point_of_view: string
  opening: string
  development: string
  ending: string
  key_images: string[]
  motif: string
  source?: string
}

export interface Character {
  key: string; name: string; role: string; age: string; face: string; hair: string; costume: string; notes: string
}
export interface Location { key: string; name: string; description: string; details: string }
export interface Prop { key: string; name: string; description: string }
export interface Bible {
  characters?: Character[]
  locations?: Location[]
  props?: Prop[]
  era?: string
  region?: string
  palette?: string
  lighting?: string
  camera_style?: string
  consistency_rules?: string[]
}

export interface AudioInfo {
  path: string
  url: string
  filename: string
  duration: number
  codec: string
  sample_rate: number
  channels: number
  tempo: number | null
  vocal_path?: string
  vocal_filename?: string
  vocal_check?: VocalCheck | null
  voice?: VoiceAnalysis | null
}

export interface VocalCheck {
  mix_duration: number
  stem_duration: number
  duration_diff: number
  offset_ms: number
  correlation: number
  ok: boolean
  message: string
  checked_at?: string
}

export interface Span { start: number; end: number }

export interface VoiceAnalysis {
  source: 'stem' | 'mix'
  confidence: string
  regions: Span[]
  pauses: Span[]
  sustains: Span[]
  fast: (Span & { rate: number })[]
  intro_end?: number | null
  outro_start?: number | null
  analyzed_at?: string
}

export interface SingerInfo { name: string; locked: boolean; master_ref_id: string | null }

export interface LipsyncTake {
  take: number
  tool: string
  tool_label?: string
  model?: string
  base: { kind: 'image' | 'clip'; id: string | null; image_version?: number | null }
  audio: { source: 'vocal' | 'mix'; start: number; end: number; file?: string }
  frames: { start: number; end: number; fps: number }
  /** clip nhân viên tự làm rồi nhập về */
  manual?: boolean
}

export interface LipsyncAuto {
  checked_at?: string
  clip_id?: string
  lag_frames?: number
  corr?: number
  verdict?: string
  message?: string
}

export interface Project {
  id: string
  name: string
  brief: Brief
  audio: AudioInfo | null
  lyrics: { lines: LyricLine[]; format: string | null; raw: string }
  story: { options: StoryOption[]; chosen: StoryOption | null; chosen_id?: string }
  bible: Bible
  settings: Record<string, unknown>
  created_at: string
  updated_at: string
  rev: number
}

export interface SceneOption {
  id: string
  title: string
  characters: string
  location: string
  action: string
  shot_size: string
  link_prev: string
  link_next: string
  mood: string
  image_prompt?: string
  motion_subject?: string
  motion_environment?: string
  motion_camera?: string
  source?: string
}

export interface SceneDesc {
  title?: string; characters?: string; location?: string; action?: string; shot_size?: string
  link_prev?: string; link_next?: string; mood?: string
}

export interface Crop { x: number; y: number; w: number }

export interface SceneData {
  options: SceneOption[]
  chosen_option_id: string | null
  desc: SceneDesc
  desc_source?: string
  image_prompt: string
  image_prompt_auto: boolean
  prompt_stale?: boolean
  negative_prompt: string
  ref_ids: string[] | null
  motion: { subject: string; environment: string; camera: string }
  motion_auto?: boolean
  hold_still: boolean
  still_motion: 'none' | 'zoom_in' | 'zoom_out'
  fit: { mode: 'freeze' | 'slow'; source_in: number }
  crop: Crop | null
  crops?: Record<string, Crop>
  notes: string
  planned_duration?: number
  transition_in?: 'cut' | 'fade'
  transition_out?: 'cut' | 'fade'
  lipsync?: boolean
  lipsync_manual?: boolean
  lipsync_offset_frames?: number
  lipsync_review?: Record<string, boolean | string>
  lipsync_auto?: LipsyncAuto
  section?: 'hat' | 'dao'
  section_manual?: boolean
  cut_locked?: boolean
  needs_update?: boolean
  no_singer?: boolean
  cast?: { characters?: string[]; costume_ref_id?: string | null; location_ref_id?: string | null }
  clip_chain?: string[]
  qa?: { checked_at: string; warnings: string[]; faces?: number; similarity?: (number | null)[]; image_id?: string; clip_id?: string }
}

export interface ImageVersion {
  id: string
  version: number
  url: string
  thumb: string
  source: string
  provider: string | null
  model: string | null
  prompt: string | null
  seed: number | null
  refs: string[]
  cost: number | null
  created_at: string
  note: string | null
  width: number
  height: number
  approved: boolean
  job_id: string | null
  params: Record<string, unknown>
}

export interface ClipVersion {
  id: string
  version: number
  url: string
  poster: string
  image_id: string | null
  image_version: number | null
  from_current_image: boolean
  duration: number
  width: number
  height: number
  fps: number
  has_audio: boolean
  source: string
  provider: string | null
  model: string | null
  motion_prompt: string | null
  motion: Record<string, string>
  seed: number | null
  cost: number | null
  created_at: string
  approved: boolean
  job_id: string | null
  params?: Record<string, any>
}

export interface Scene {
  id: string
  index: number
  number: string
  start: number
  end: number
  duration: number
  label: string
  data: SceneData
  approved_image_id: string | null
  approved_clip_id: string | null
  image_locked: boolean
  lyrics: LyricLine[]
  images: ImageVersion[]
  clips: ClipVersion[]
  current_image: ImageVersion | null
  approved_clip: ClipVersion | null
}

export interface Ref {
  id: string
  entity_type: string
  entity_key: string
  label: string
  path: string
  url: string
}

export interface Job {
  id: string
  project_id: string
  scene_id: string | null
  kind: string
  status: string
  provider: string | null
  provider_job_id: string | null
  paid: number
  request: Record<string, any>
  result: Record<string, any> | null
  error: string | null
  message: string | null
  progress: number
  cost_estimate: number | null
  attempts: number
  created_at: string
  updated_at: string
  finished_at: string | null
}

export interface ExportItem {
  id: string
  kind: 'draft' | 'final' | 'premiere'
  path: string
  url: string
  status: string
  report: any
  snapshot: any[]
  created_at: string
}

export interface ProjectState {
  project: Project
  scenes: Scene[]
  refs: Ref[]
  exports: ExportItem[]
  jobs: Job[]
  comments: Comment[]
  budget: Budget
}

export interface Budget {
  budget: number | null
  spent: number
  spent_basis?: string
  spent_verified?: number
  remaining: number | null
  currency: string
  flow?: { takes_image: number; takes_video: number; credits_used: number; credits_budget: number | null; credits_remaining: number | null; basis: string }
}

export interface Comment {
  id: string
  project_id: string
  scene_id: string | null
  t: number | null
  text: string
  user_id: string | null
  username: string
  status: 'open' | 'resolved'
  created_at: string
  resolved_by: string | null
  resolved_at: string | null
}

export interface User {
  id: string
  username: string
  display_name: string
  role: 'admin' | 'editor' | 'reviewer'
  role_name: string
  active: boolean
  last_login: string | null
}

export interface AuditRow {
  id: string
  at: string
  username: string | null
  action: string
  method: string
  path: string
  scene_id: string | null
  status: number
}

export interface CostReport {
  thang: string | null
  cac_thang: string[]
  tong: number
  dong: { project_id: string; ten: string; kind: string; provider: string; so_lan: number; loi: number; chi_phi: number }[]
}

export interface ProviderInfo {
  name: string
  label: string
  service: string
  is_ai: boolean
  paid: boolean
  is_async: boolean
  supports_refs: boolean
  max_refs: number
  supports_lipsync?: boolean
  manual?: boolean
  supports_video_lipsync?: boolean
  lipsync_max_seconds?: number
  available: boolean
  status: string
  description: string
  model: string
  default: boolean
  price: number
  max_seconds?: number
  fixed_durations?: number[] | null
}

export interface Settings {
  providers: { script: ProviderInfo[]; image: ProviderInfo[]; video: ProviderInfo[] }
  pricing: { currency: string }
  export: Record<string, number | string>
  config_file: string
  config_exists: boolean
  data_dir: string
  /** false (mặc định): app không tự tạo video — nhân viên tự làm chuyển động theo gói rồi nhập clip / dựng Premiere */
  video_generation?: boolean
}

export interface ProjectSummary {
  id: string
  name: string
  brief: Brief
  updated_at: string
  duration: number | null
  scene_count: number
  approved_images: number
  approved_clips: number
  thumb: string | null
}

export interface MotionPlan {
  provider: string
  provider_label: string
  paid: boolean
  is_ai: boolean
  available: boolean
  status: string
  scenes: number
  clips: number
  seconds_total: number
  unit_price: number
  currency: string
  cost_total: number
  rows: { scene_id: string; scene_seconds: number; generate_seconds: number; variants: number; note: string }[]
  missing_image: string[]
  budget?: Budget
}

export interface FlowRef { id: string; label: string; entity_type: string; entity_key: string; url: string; filename: string }

export interface FlowRow {
  scene_id: string
  code: string
  number: number
  label: string
  start: number
  end: number
  seconds: number
  prompt: string
  lyrics: string
  // ảnh
  action_vi?: string
  refs?: FlowRef[]
  images?: number
  flow_images?: number
  approved_image_id?: string | null
  // video
  flow_seconds?: number
  needs_extend?: boolean
  image_id?: string | null
  image_version?: number | null
  image_url?: string | null
  frame_filename?: string
  clips?: number
  flow_clips?: number
  approved_clip_id?: string | null
  /** chỉ dẫn chuyển động tiếng Việt cho người tự làm */
  motion_vi?: { subject: string; environment: string; camera: string; action: string }
  /** cảnh hát nhép (môi khớp đoạn audio của cảnh) */
  lipsync?: boolean
  /** số khung cần ở fps xuất, khung bắt đầu trên timeline */
  frames?: number
  frame_start?: number
  /** có đoạn giọng tách (stem đã khớp) cho cảnh hát nhép */
  audio_vocal?: boolean
  hold_still?: boolean
}

export interface FlowBoardData { mode: 'image' | 'video'; rows: FlowRow[]; flow_url: string; refs: FlowRef[] }

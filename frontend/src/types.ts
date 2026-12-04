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

export interface LookPart { text: string; en?: string; ref_id?: string | null }
export interface SingerInfo {
  name: string; locked: boolean; master_ref_id: string | null
  /** 1.4: bộ ảnh chuẩn + trang phục theo đoạn + bối cảnh nền */
  front_ref_id?: string | null; side_ref_id?: string | null
  costumes?: Record<string, LookPart>; base_location?: LookPart
}
export interface ArcItem { section: string; start: number; end: number; cam_xuc: string; cuong_do: number; hinh_anh: string }
export interface ImageTrial { status: 'chua_thu' | 'dang_thu' | 'dat' | 'chua_dat' | 'bo_qua'; scene_ids: string[]; by?: string; at?: string; note?: string }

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
  /** 1.4: mục đích trong mạch cảm xúc, quan hệ với lời, cảnh báo trùng */
  purpose?: string
  lyric_link?: string
  warnings?: string[]
}

export interface SceneDesc {
  title?: string; characters?: string; location?: string; action?: string; shot_size?: string
  link_prev?: string; link_next?: string; mood?: string; purpose?: string; lyric_link?: string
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
  has_singer?: boolean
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
  review?: ReviewStatus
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
  /** 'fix' = "Cần sửa" bấm lúc nghe cả bài; 'note' = góp ý thường (dữ liệu cũ) */
  kind?: 'note' | 'fix'
  tag?: string | null
  /** ảnh / clip / điểm cắt của cảnh lúc ghi chú */
  context?: { image_id?: string | null; image_version?: number | null; clip_id?: string | null; clip_version?: number | null; start?: number; end?: number; area?: string } | null
  resolved_note?: string | null
}

export interface ReviewReason { code: string; text: string }
export interface ReviewPub { id: string; decision: 'approved' | 'needs_fix'; at: string; by: string | null; note: string; scenes: number; open_fixes: number }
export interface ReviewStatus {
  state: 'chua_duyet' | 'da_duyet' | 'da_duyet_co_thay_doi' | 'can_sua'
  last: ReviewPub | null
  approved: ReviewPub | null
  scenes: Record<string, ReviewReason[]>
  removed: { scene_id: string; number: string; label: string }[]
  audio_changed: boolean
  history: ReviewPub[]
}

export interface CheckItem { scene_id: string; number: string; label: string; start: number; end: number; image_version: number | null; clip_version: number | null; reasons: ReviewReason[] }
export interface ExportCheck {
  groups: Record<'clip' | 'still_intent' | 'still_temp' | 'black' | 'recheck', CheckItem[]>
  counts: Record<'clip' | 'still_intent' | 'still_temp' | 'black' | 'recheck', number>
  review: ReviewStatus
}

export interface InboxItem { project_id: string; project_name: string; kind: string; title: string; detail: string; count: number; href: string; priority: number; for: string; updated_at: string }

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
  /** 1.5: false (mặc định) = app chỉ lên ý tưởng + tạo ảnh; không hát nhép, không giao / nhận / duyệt clip, không xuất MV hoàn chỉnh */
  clip_workflow?: boolean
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

// ------------------------------------------------------------------ 1.4 Đợt 2: giao cảnh – nhận clip – trả sửa

export interface RoundSource {
  number: number
  image_id: string
  image_version: number
  start: number
  end: number
  seconds: number
  fps: number
  frame_start: number
  frame_end: number
  frames: number
  audio: { path: string | null; file: string | null; duration: number | null; lipsync_source: string | null; vocal_path: string | null }
  lipsync: boolean
  motion_vi: MotionVi
  end_frame: string | null
  ref_clip: string | null
  tool: string | null
  preset: string | null
}

export interface MotionVi { subject: string; environment: string; camera: string; action: string; keep: string }

export interface Ticket {
  can_tao: string
  do_dai: string
  giu: string[]
  prompt_en: string | null
  translation: { status: string; text: string; error: string | null }
  lyrics_vi: string
  motion_vi: MotionVi
  preset: ToolPreset | null
  optional: { end_frame: boolean; ref_clip: boolean }
  tra_sua?: { round: number; code: string; reason: string; note: string; t: number | null }
}

export interface RoundEvent { at: string; action: string; by: string; [k: string]: unknown }

export interface Round {
  id: string
  scene_id: string
  round: number
  code: string
  take: number
  status: 'giao' | 'nop' | 'duyet' | 'tra' | 'huy'
  status_text: string
  kind: string
  assignee_id: string | null
  assignee: string | null
  due: string | null
  tool: string | null
  clip_id: string | null
  parent_id: string | null
  batch_id: string | null
  return_reason: string | null
  return_reason_text: string
  return_note: string | null
  return_t: number | null
  rev: number
  created_by: string
  created_at: string
  submitted_at: string | null
  submitted_by: string | null
  reviewed_at: string | null
  reviewed_by: string | null
  source: RoundSource
  ticket: Ticket
  history: RoundEvent[]
}

export interface SourceChange { code: string; text: string }

export interface AssignRow {
  scene_id: string
  number: number
  code: string
  label: string
  start: number
  end: number
  seconds: number
  kind: 'hat_nhep' | 'chuyen_dong'
  kind_text: string
  thumb: string | null
  image_version: number | null
  work: string
  work_text: string
  assignee: string | null
  assignee_id: string | null
  due: string | null
  overdue: boolean
  round: number | null
  returns: number
  source_changes: SourceChange[]
  source_state: 'doi' | 'ok' | null
  current: Round | null
  rounds: Round[]
  clip: { id: string; version: number; duration: number | null; url: string; image_id: string | null; image_version: number | null } | null
  missing: { from: number; to: number; seconds: number; sung_seconds: number; while_singing: boolean } | null
  approved_clip_id: string | null
  legacy: boolean
  translation: string
  translation_status: string
}

export interface ToolPreset {
  id: string
  tool: string
  name: string
  max_seconds?: number
  resolution?: string
  fps?: number
  prompt_prefix?: string
  prompt_suffix?: string
  end_frame?: boolean
  ref_clip?: boolean
  lipsync?: boolean
  note?: string
  updated_at?: string
  updated_by?: string
}

export interface AssignBoard {
  project_code: string
  rows: AssignRow[]
  me: string | null
  statuses: Record<string, string>
  reasons: Record<string, string>
  presets: ToolPreset[]
  tools: Record<string, string>
}

export interface SceneTicket {
  ticket: Ticket
  source: RoundSource
  translation: { status: string; fields: Partial<MotionVi>; error: string | null; provider?: string; at?: string; by?: string }
  motion_vi: MotionVi
}

export interface Person { id: string; display_name: string; role: string }

// 1.4 Đợt 3 — đo lường sản xuất, chi phí theo lô
export interface Stat { so: number; tb: number | null; trung_vi: number | null; max: number | null; tong: number }

export interface CostEntry {
  id: string
  project_id: string
  tool: string
  takes: number
  credits: number | null
  amount: number | null
  currency: string | null
  unit_price: number | null
  invoice: string | null
  clip_ids: string[]
  note: string
  created_by: string
  created_at: string
}

export interface UnrecordedClip {
  clip_id: string
  scene_id: string
  scene_number: number | null
  code: string | null
  file_name: string | null
  tool: string | null
  created_at: string
}

export interface ToolCost { tool: string; lo: number; take: number; credit: number; tien: number; credit_chua_quy_doi: number; don_gia: number | null }

export interface OpsReport {
  project_id: string
  ten: string
  thoi_luong_giay: number
  so_canh: number
  thoi_gian: {
    gio_lam_that: number
    theo_nguoi_phut: Record<string, number>
    so_phien: number
    gio_may: number
    gio_may_theo_loai: Record<string, number>
    lam_clip_gio: Stat
    cho_duyet_gio: Stat
    dang_cho_duyet: { so: number; lau_nhat_gio: number }
    ghi_chu: string
  }
  luot: {
    anh_tao: number
    canh_da_duyet_anh: number
    anh_moi_canh_duyet: number | null
    canh_duyet_ngay_anh_dau: number
    luot_giao: number
    clip_nop: number
    clip_tra_sua: number
    ty_le_tra_sua: number | null
    ly_do_tra_sua: { ma: string; ly_do: string; so: number }[]
    canh_lam_lai_sau_giao: { scene_id: string; rounds: number; ly_do: string }[]
  }
  chi_phi: {
    tien_api: { so_tien: number; don_vi: string; da_xac_minh: number; co_so: string }
    cong_cu_ngoai: { theo_cong_cu: ToolCost[]; tien: number; quy_doi_tu_credit: number; credit_chua_quy_doi: Record<string, number> }
    credit_flow_uoc_tinh: number
    chua_ghi: { clip: number; clip_ids: string[]; items: UnrecordedClip[] }
    cong_cu: Record<string, string>
    moi_phut_mv: { so_tien: number | null; don_vi: string; bao_gom: string[]; khong_gom: string[] }
    lo: CostEntry[]
  }
}

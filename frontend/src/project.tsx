import { createContext, useContext } from 'react'
import type { ProjectState, Scene, Settings } from './types'

export interface ProjectCtx {
  pid: string
  state: ProjectState
  settings: Settings | null
  setState: (s: ProjectState) => void
  refresh: () => Promise<void>
  run: <T>(p: Promise<T>, okMsg?: string) => Promise<T | undefined>
  selected: string | null
  select: (sid: string | null, seek?: boolean) => void
  scene: Scene | null
  duration: number
  jobsFor: (sceneId: string | null, kinds?: string[]) => ProjectState['jobs']
  watchJobs: () => void
}

export const Ctx = createContext<ProjectCtx | null>(null)
export const useProject = () => useContext(Ctx)!

export function sceneAt(scenes: Scene[], t: number): Scene | null {
  for (const s of scenes) if (t >= s.start && t < s.end) return s
  return scenes.length ? scenes[scenes.length - 1] : null
}

/** clip = false (1.5, app chỉ ý tưởng + ảnh): clip cũ của dự án 1.4 không tính, cảnh hiện theo ảnh đã duyệt. */
export function sceneStatus(s: Scene, clip = true): { key: string; text: string } {
  if (clip && s.approved_clip_id && !s.data.hold_still) return { key: 'clip', text: 'Đã chọn clip' }
  if (s.approved_image_id) return { key: 'image', text: s.data.hold_still ? 'Ảnh tĩnh có chủ đích' : 'Đã duyệt ảnh' }
  if (s.images.length) return { key: 'draft', text: 'Ảnh chưa duyệt' }
  if (s.data.chosen_option_id || s.data.desc?.action) return { key: 'idea', text: 'Đã chọn ý tưởng' }
  return { key: 'empty', text: 'Chưa có ý tưởng' }
}

export const ACTIVE = ['queued', 'submitting', 'submitted', 'running', 'downloading']

/** 1.5: true = cách làm cũ (hát nhép, giao / nhận / duyệt clip, xuất MV có clip). Mặc định (và khi chưa tải cấu hình): chỉ ý tưởng + ảnh. */
export const clipOn = (settings: Settings | null | undefined) => settings?.clip_workflow === true

/** API ảnh bìa (/api/thumbnails …) — hợp đồng ở docs/KE_HOACH_ANH_BIA.md mục 6. */
import { req } from '../api'
import type { Design } from './engine/design'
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
  project_id: string | null
  scene_id: string | null
  background: { url: string; width: number; height: number }
  faces: (Face & { score?: number })[]
  design: Design | null
  hints: { title?: string; singer?: string; composer?: string }
  rev: number
  versions: ThumbVersion[]
  youtube?: { video_id: string; version: number; at: string; by?: string | null }[]
  created_at: string
  updated_at: string
  created_by?: string | null
}
export interface ThumbSummary {
  id: string
  name: string
  project_id: string | null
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

export const thumbApi = {
  list: (projectId?: string) => req<{ items: ThumbSummary[] }>('GET', projectId ? `${B}?project_id=${encodeURIComponent(projectId)}` : B),
  create: (f: File, name?: string, projectId?: string) =>
    req<ThumbRecord>('POST', B, undefined, file(f, f.name || 'anh-nen.png', { ...(name ? { name } : {}), ...(projectId ? { project_id: projectId } : {}) })),
  fromScene: (projectId: string, sceneId: string | null = null) => req<ThumbRecord>('POST', `${B}/from-scene`, { project_id: projectId, scene_id: sceneId }),
  get: (id: string) => req<ThumbRecord>('GET', `${B}/${id}`),
  save: (id: string, patch: { name?: string; design?: Design | null; base_rev?: number }) => req<ThumbRecord>('PUT', `${B}/${id}`, patch),
  background: (id: string, f: File) => req<ThumbRecord>('POST', `${B}/${id}/background`, undefined, file(f, f.name || 'anh-nen.png')),
  export: (id: string, jpeg: Blob, design: Design) =>
    req<{ version: ThumbVersion; thumbnail: ThumbRecord }>('POST', `${B}/${id}/export`, undefined, file(jpeg, 'bia.jpg', { design: JSON.stringify(design) })),
  duplicate: (id: string, name?: string) => req<ThumbRecord>('POST', `${B}/${id}/duplicate`, name ? { name } : {}),
  remove: (id: string) => req<{ ok: boolean }>('DELETE', `${B}/${id}`),
  catalog: () => req<Catalog>('GET', `${B}/catalog`),
  saveCatalog: (c: Catalog) => req<Catalog>('PUT', `${B}/catalog`, c),
  brand: () => req<{ logo_url: string | null }>('GET', `${B}/brand`),
  uploadLogo: (f: File) => req<{ logo_url: string | null }>('POST', `${B}/brand/logo`, undefined, file(f, f.name || 'logo.png')),
  resetLogo: () => req<{ logo_url: string | null }>('DELETE', `${B}/brand/logo`),
  youtubeStatus: () => req<{ configured: boolean; status: string }>('GET', `${B}/youtube-status`),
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

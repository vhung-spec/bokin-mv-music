/** Hoàn tác / làm lại cho trình sửa ảnh bìa — thuần TypeScript (không React), kiểm thử được bằng Node.
 *
 *  Mỗi ảnh bìa một lịch sử riêng (historyFor(id)), giữ trong bộ nhớ của tab: chuyển sang ảnh bìa khác rồi quay lại vẫn
 *  hoàn tác được; tải lại trang thì bắt đầu lại. Giới hạn: tối đa LIMIT bước mỗi ảnh bìa và MAX_THUMBS ảnh bìa gần nhất
 *  (thiết kế là JSON nhỏ, vài KB; các bước dùng chung phần không đổi nên tốn rất ít bộ nhớ).
 *
 *  Gộp bước: các thay đổi liên tiếp cùng "nhóm" thành MỘT bước hoàn tác:
 *  - "drag:<n>"  một lần kéo (mỗi lần nhấn chuột một mã mới) — gộp hết, dù kéo lâu;
 *  - mọi nhóm khác (gõ chữ "field:title", kéo thanh trượt "slider:glow", phím mũi tên "nudge") — gộp khi cách nhau
 *    không quá windowMs (mặc định 1,2 giây): gõ một mạch = một bước, ngừng gõ rồi gõ tiếp = bước mới.
 *  - không có nhóm (đổi bộ chữ, sửa theo cảnh báo, áp dụng gợi ý AI…) — luôn là một bước riêng. */

export class History<T> {
  private past: T[] = []
  private future: T[] = []
  private group: string | null = null
  private at = 0

  constructor(readonly limit = 100, readonly windowMs = 1200) {}

  /** Ghi lại trạng thái TRƯỚC khi đổi. Trả true nếu thành bước mới, false nếu gộp vào bước trước. Làm việc mới sau
   *  khi hoàn tác thì xóa nhánh "làm lại". */
  record(prev: T, group?: string, now = Date.now()): boolean {
    const merge = !!group && group === this.group && (group.startsWith('drag:') || now - this.at <= this.windowMs)
    this.group = group ?? null
    this.at = now
    this.future = []
    if (merge) return false
    this.past.push(prev)
    if (this.past.length > this.limit) this.past.splice(0, this.past.length - this.limit)
    return true
  }

  /** cur: trạng thái đang hiện. Trả trạng thái cần quay về, hoặc null nếu hết bước. */
  undo(cur: T): T | null {
    const p = this.past.pop()
    if (p === undefined) return null
    this.future.push(cur)
    this.group = null
    return p
  }

  redo(cur: T): T | null {
    const n = this.future.pop()
    if (n === undefined) return null
    this.past.push(cur)
    this.group = null
    return n
  }

  /** Kết thúc nhóm đang gộp (vd. nhả chuột, rời ô nhập): thay đổi sau đó là bước mới. */
  seal(): void {
    this.group = null
  }

  clear(): void {
    this.past = []
    this.future = []
    this.group = null
  }

  get canUndo(): boolean {
    return this.past.length > 0
  }

  get canRedo(): boolean {
    return this.future.length > 0
  }

  get size(): { undo: number; redo: number } {
    return { undo: this.past.length, redo: this.future.length }
  }
}

export const MAX_THUMBS = 20

interface Entry<T> {
  h: History<T>
  /** JSON trạng thái mới nhất của lịch sử này: mở lại ảnh bìa mà thiết kế trên máy chủ khác (người khác vừa sửa) thì
   *  lịch sử cũ không còn đúng -> bỏ */
  tip: string
}
const store = new Map<string, Entry<unknown>>()

/** Lịch sử của một ảnh bìa. current: thiết kế vừa mở; khác thiết kế cuối của lịch sử cũ thì bắt đầu lịch sử mới. */
export function historyFor<T>(id: string, current: T, limit = 100): History<T> {
  const tip = JSON.stringify(current)
  let e = store.get(id) as Entry<T> | undefined
  if (!e || e.tip !== tip) e = { h: new History<T>(limit), tip }
  store.delete(id)
  store.set(id, e as Entry<unknown>) // mới dùng -> cuối hàng
  while (store.size > MAX_THUMBS) store.delete(store.keys().next().value as string)
  return e.h
}

/** Ghi nhớ trạng thái mới nhất (sau mỗi thay đổi / hoàn tác) để lần mở sau nhận ra lịch sử còn đúng. */
export function noteTip(id: string, current: unknown): void {
  const e = store.get(id)
  if (e) e.tip = JSON.stringify(current)
}

export function dropHistory(id: string): void {
  store.delete(id)
}

/** Lưu thành bản riêng (xung đột): lịch sử đi theo ảnh bìa mới. */
export function moveHistory(from: string, to: string): void {
  const e = store.get(from)
  if (!e) return
  store.delete(from)
  store.set(to, e)
}

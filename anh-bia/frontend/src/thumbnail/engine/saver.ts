/** Tự lưu + xuất ảnh bìa — thuần TypeScript (không React), kiểm thử được bằng Node.
 *
 *  - Tự lưu: thiết kế đổi -> chờ `delay` ms (mặc định 800) không đổi nữa -> PUT kèm base_rev. Các việc ghi lên máy chủ
 *    (lưu, xuất, đổi ảnh nền…) chạy LẦN LƯỢT trên một hàng (chain): việc sau dùng rev mới của việc trước -> không báo
 *    xung đột giả, không ghi đè thiết kế mới hơn.
 *  - 409 (người khác vừa lưu): dừng tự lưu, giữ thiết kế đang sửa ở máy (onConflict) — chỉ bỏ khi người dùng chọn.
 *  - Lỗi khác (mất mạng, hết phiên): trạng thái "Chưa lưu được", giữ thiết kế để thử lại (retry hoặc lần sửa sau).
 *  - Trạng thái cho thanh trên cùng: saved | pending (chờ gửi) | saving (đang gửi) | error | conflict. */

export type SaveState = 'saved' | 'pending' | 'saving' | 'error' | 'conflict'

export interface HttpError extends Error {
  status?: number
}

export interface SaverOpts<D, R extends { rev: number }> {
  rev: number
  delay?: number
  save: (design: D, baseRev: number) => Promise<R>
  onSaved?: (r: R, design: D) => void
  onConflict?: (design: D | null, e: HttpError) => void
  onError?: (e: HttpError, design: D) => void
  onState?: (s: SaveState, error: string) => void
}

export class Saver<D, R extends { rev: number }> {
  rev: number
  conflict = false
  private chain: Promise<unknown> = Promise.resolve()
  private timer: ReturnType<typeof setTimeout> | null = null
  private queued: D | null = null
  private inflight = 0
  private failed: D | null = null
  private lastError = ''
  private state: SaveState = 'saved'

  constructor(private o: SaverOpts<D, R>) {
    this.rev = o.rev
  }

  /** Thiết kế vừa đổi: lưu sau `delay` ms nếu không đổi tiếp. */
  queue(d: D): void {
    if (this.conflict) return
    this.queued = d
    if (this.timer !== null) clearTimeout(this.timer)
    this.timer = setTimeout(() => {
      this.timer = null
      this.flush()
    }, this.o.delay ?? 800)
    this.emit()
  }

  /** Gửi ngay thiết kế đang chờ (nếu có) vào hàng. */
  flush(): void {
    if (this.timer !== null) {
      clearTimeout(this.timer)
      this.timer = null
    }
    const d = this.queued
    this.queued = null
    if (d !== null) this.enqueue(d)
    else this.emit()
  }

  /** Thử lưu lại thiết kế vừa lưu lỗi (nếu chưa có thiết kế mới hơn đang chờ). */
  retry(): void {
    if (this.conflict) return
    if (this.queued === null && this.failed !== null) this.enqueue(this.failed)
    else this.flush()
  }

  private enqueue(d: D): void {
    this.inflight++
    this.emit()
    this.chain = this.chain.then(async () => {
      if (this.conflict) return
      try {
        const r = await this.o.save(d, this.rev)
        this.rev = r.rev
        this.failed = null
        this.lastError = ''
        this.o.onSaved?.(r, d)
      } catch (e) {
        const err = e as HttpError
        if (err.status === 409) this.markConflict(d, err)
        else {
          this.failed = d
          this.lastError = err.message || 'Lỗi không rõ'
          this.o.onError?.(err, d)
        }
      }
    }).finally(() => {
      this.inflight--
      this.emit()
    })
  }

  markConflict(d: D | null, e: HttpError): void {
    if (this.conflict) return
    this.conflict = true
    if (this.timer !== null) clearTimeout(this.timer)
    this.timer = null
    this.o.onConflict?.(this.queued ?? d, e)
    this.queued = null
    this.emit()
  }

  /** Chạy fn sau mọi việc đang chờ trong hàng (lưu thiết kế đang chờ trước). Gọi NGAY lúc người dùng bấm để giữ chỗ:
   *  thay đổi sau lúc bấm sẽ được lưu SAU việc này. */
  serial<T>(fn: () => Promise<T>): Promise<T> {
    this.flush()
    this.inflight++
    this.emit()
    const p = this.chain.then(fn)
    this.chain = p.catch(() => {}).finally(() => {
      this.inflight--
      this.emit()
    })
    return p
  }

  /** như serial, cho thao tác trả bản ghi: nhận rev hiện tại, cập nhật rev ngay khi xong (trước lần lưu kế tiếp). */
  serialRec<X extends { rev: number }>(fn: (rev: number) => Promise<X>): Promise<X> {
    return this.serial(async () => {
      if (this.conflict) throw Object.assign(new Error('Ảnh bìa vừa được người khác sửa — chọn cách xử lý ở dải báo xung đột'), { status: 409 })
      try {
        const r = await fn(this.rev)
        this.rev = r.rev
        return r
      } catch (e) {
        if ((e as HttpError).status === 409) this.markConflict(null, e as HttpError)
        throw e
      }
    })
  }

  /** Còn thay đổi chưa gửi / đang gửi. */
  busy(): boolean {
    return this.timer !== null || this.queued !== null || this.inflight > 0
  }

  /** Chờ hàng chạy hết (sau khi flush). */
  async idle(): Promise<void> {
    this.flush()
    let c: Promise<unknown>
    do {
      c = this.chain
      await c
    } while (c !== this.chain)
  }

  /** Bỏ thiết kế đang chờ (dùng khi người dùng chọn "Mở bản mới nhất"). */
  discard(): void {
    if (this.timer !== null) clearTimeout(this.timer)
    this.timer = null
    this.queued = null
    this.failed = null
    this.emit()
  }

  get status(): SaveState {
    return this.state
  }

  get error(): string {
    return this.lastError
  }

  pendingDesign(): D | null {
    return this.queued ?? this.failed
  }

  private emit(): void {
    const s: SaveState = this.conflict ? 'conflict'
      : this.inflight > 0 ? 'saving'
        : this.timer !== null || this.queued !== null ? 'pending'
          : this.failed !== null ? 'error' : 'saved'
    if (s !== this.state || s === 'error') {
      this.state = s
      this.o.onState?.(s, this.lastError)
    }
  }
}

// ------------------------------------------------------------------ gửi bản xuất: thử lại khi mạng lỗi, không trùng

/** Mã riêng cho một lần bấm "Xuất" (máy chủ dùng để không tạo phiên bản trùng khi gửi lại). */
export function exportKey(): string {
  const c = (globalThis as { crypto?: Crypto }).crypto
  if (c?.randomUUID) return 'x' + c.randomUUID().replace(/-/g, '')
  return 'x' + Date.now().toString(36) + Math.random().toString(36).slice(2, 12)
}

/** Lỗi đáng thử lại: không tới được máy chủ (fetch ném TypeError, status 0) hoặc máy chủ / proxy tạm lỗi (502–504). */
export function retryable(e: unknown): boolean {
  const s = (e as HttpError)?.status
  return !s || s === 502 || s === 503 || s === 504 || s === 408
}

/** Gửi lại tối đa `tries` lần với cùng mã (máy chủ đã nhận lần trước thì trả đúng phiên bản đó). */
export async function withRetry<T>(send: () => Promise<T>, tries = 3, wait = (ms: number) => new Promise((r) => setTimeout(r, ms)),
  onRetry?: (n: number, e: unknown) => void): Promise<T> {
  let last: unknown
  for (let i = 0; i < tries; i++) {
    try {
      return await send()
    } catch (e) {
      last = e
      if (!retryable(e) || i === tries - 1) throw e
      onRetry?.(i + 1, e)
      await wait(800 * 2 ** i)
    }
  }
  throw last
}

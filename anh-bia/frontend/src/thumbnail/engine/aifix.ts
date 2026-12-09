/** Tự sửa phương án Claude đề xuất trước khi cho nhân viên xem: vẽ thử, chạy bộ kiểm tra (chồng dòng, đè mặt / người,
 *  chạm ô giờ video, sát mép, chữ khó đọc…), áp dụng cách sửa một chạm của cảnh báo rồi vẽ lại — tối đa vài lượt, chỉ giữ
 *  bước sửa không làm tăng số cảnh báo. Nhờ vậy 3 phương án hiện ra đã "sạch" như nhân viên tự bấm sửa. */
import type { Design } from './design'
import type { Issue } from './checks'

/** cách sửa KHÔNG tự áp dụng: đổi chữ nhân viên đã gõ, hoặc đổi vị trí ca sĩ nhân viên đã chỉnh */
const SKIP = new Set(['Giữ cách viết', 'Ca sĩ về chỗ cũ'])

const warns = (l: Issue[]) => l.filter((x) => x.level !== 'info').length

export interface Fixed {
  design: Design
  /** cảnh báo còn lại sau khi sửa */
  issues: Issue[]
  /** các bước đã tự sửa (nhãn nút sửa), theo thứ tự */
  fixed: string[]
}

export function autoFix(d0: Design, evaluate: (d: Design) => Issue[], maxSteps = 6): Fixed {
  let d = d0
  let issues = evaluate(d)
  const fixed: string[] = []
  const tried = new Map<string, number>()
  for (let step = 0; step < maxSteps; step++) {
    const it = issues.find((x) => x.level === 'warn' && x.fix && !SKIP.has(x.fix.label) && (tried.get(x.text + x.fix.label) ?? 0) < 2)
    if (!it || !it.fix) break
    const key = it.text + it.fix.label
    tried.set(key, (tried.get(key) ?? 0) + 1)
    const nd = it.fix.apply(d)
    const ni = evaluate(nd)
    if (warns(ni) > warns(issues)) continue // sửa mà sinh lỗi khác nhiều hơn: bỏ bước này
    d = nd
    issues = ni
    fixed.push(it.fix.label)
  }
  return { design: d, issues, fixed }
}

/** Bộ nhận diện kênh "Nhạc Trịnh Tân Thời": font đã duyệt, 3 tông màu ánh kim, logo mặc định.
 *  Font đều là SIL OFL 1.1 (Google Fonts, đóng gói bằng @fontsource), tự lưu cùng app — không tải từ mạng ngoài.
 *  Chỉ nạp 3 bộ ký tự cần cho tiếng Việt: latin, latin-ext (ă đ ĩ ũ ơ ư), vietnamese (ạ ả ấ … ỹ). */
import '@fontsource/playfair-display/latin-600.css'
import '@fontsource/playfair-display/latin-ext-600.css'
import '@fontsource/playfair-display/vietnamese-600.css'
import '@fontsource/playfair-display/latin-700.css'
import '@fontsource/playfair-display/latin-ext-700.css'
import '@fontsource/playfair-display/vietnamese-700.css'
import '@fontsource/prata/latin-400.css'
import '@fontsource/prata/vietnamese-400.css'
import '@fontsource/great-vibes/latin-400.css'
import '@fontsource/great-vibes/latin-ext-400.css'
import '@fontsource/great-vibes/vietnamese-400.css'
import '@fontsource/pinyon-script/latin-400.css'
import '@fontsource/pinyon-script/latin-ext-400.css'
import '@fontsource/pinyon-script/vietnamese-400.css'
import '@fontsource/alex-brush/latin-400.css'
import '@fontsource/alex-brush/latin-ext-400.css'
import '@fontsource/alex-brush/vietnamese-400.css'
import '@fontsource/imperial-script/latin-400.css'
import '@fontsource/imperial-script/latin-ext-400.css'
import '@fontsource/imperial-script/vietnamese-400.css'
import '@fontsource/cormorant-sc/latin-600.css'
import '@fontsource/cormorant-sc/latin-ext-600.css'
import '@fontsource/cormorant-sc/vietnamese-600.css'

export interface FontDef {
  id: string
  label: string
  family: string
  weight: number
  /** chiều cao nhìn thấy của một dòng / cỡ chữ (để xếp tầng sát nhau như kênh) */
  vis: number
}

export const SERIF_FONTS: FontDef[] = [
  { id: 'playfair', label: 'Playfair Display (mặc định)', family: 'Playfair Display', weight: 600, vis: 0.78 },
  { id: 'playfair-bold', label: 'Playfair Display đậm', family: 'Playfair Display', weight: 700, vis: 0.78 },
  { id: 'prata', label: 'Prata', family: 'Prata', weight: 400, vis: 0.8 },
]
export const SCRIPT_FONTS: FontDef[] = [
  { id: 'great-vibes', label: 'Great Vibes (mặc định)', family: 'Great Vibes', weight: 400, vis: 0.62 },
  { id: 'pinyon', label: 'Pinyon Script', family: 'Pinyon Script', weight: 400, vis: 0.6 },
  { id: 'alex-brush', label: 'Alex Brush', family: 'Alex Brush', weight: 400, vis: 0.62 },
  { id: 'imperial', label: 'Imperial Script', family: 'Imperial Script', weight: 400, vis: 0.6 },
]
export const CAPS_FONTS: FontDef[] = [
  { id: 'cormorant-sc', label: 'Cormorant SC (mặc định)', family: 'Cormorant SC', weight: 600, vis: 0.8 },
  { id: 'playfair', label: 'Playfair Display', family: 'Playfair Display', weight: 600, vis: 0.8 },
]

export const fontById = (list: FontDef[], id: string) => list.find((f) => f.id === id) ?? list[0]

export interface Theme {
  id: ThemeId
  label: string
  /** gradient dọc ánh kim (trên → dưới) */
  stops: string[]
  glow: string
  line: string
  listFill: string
  /** màu mẫu hiển thị trên nút */
  swatch: string
}
export type ThemeId = 'tim' | 'xanh' | 'vang'

export const THEMES: Record<ThemeId, Theme> = {
  tim: { id: 'tim', label: 'Tím', stops: ['#ffffff', '#f1e9ff', '#c7b3f5', '#ffffff', '#b9acd6'], glow: 'rgba(175,125,255,0.95)',
    line: '#d9ccff', listFill: '#f4efff', swatch: 'linear-gradient(135deg,#2a1450,#8a5cf0)' },
  xanh: { id: 'xanh', label: 'Xanh đêm', stops: ['#ffffff', '#e8f1ff', '#b4c8ee', '#ffffff', '#a9b6cc'], glow: 'rgba(110,165,255,0.95)',
    line: '#cfe0ff', listFill: '#eef4ff', swatch: 'linear-gradient(135deg,#0b1a40,#3f7be0)' },
  vang: { id: 'vang', label: 'Vàng phòng trà', stops: ['#fff8e8', '#f6dca6', '#c99d5f', '#fff2d2', '#b4874a'], glow: 'rgba(255,190,110,0.75)',
    line: '#ebd09c', listFill: '#fbefd6', swatch: 'linear-gradient(135deg,#2a1a0c,#c99d5f)' },
}

/** Logo mặc định (bản tách từ ảnh bìa kênh). Quản trị thay bằng logo gốc ở trang Ảnh bìa → Logo kênh. */
export const DEFAULT_LOGO = '/brand/logo-mac-dinh.png'

/** Đủ mọi chữ có dấu để trình duyệt tải trước cả 3 bộ ký tự của từng font. */
export const FONT_SAMPLE =
  'AÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬĐEÈÉẺẼẸÊỀẾỂỄỆIÌÍỈĨỊOÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢUÙÚỦŨỤƯỪỨỬỮỰYỲÝỶỸỴ' +
  'aàáảãạăằắẳẵặâầấẩẫậđeèéẻẽẹêềếểễệiìíỉĩịoòóỏõọôồốổỗộơờớởỡợuùúủũụưừứửữựyỳýỷỹỵ0123456789.:-'

let fontsReady: Promise<void> | null = null
/** Chờ tải xong mọi font (cả 3 bộ ký tự) trước khi vẽ: nếu không, Fabric đo chữ bằng font thay thế và lệch vị trí. */
export function ensureFonts(): Promise<void> {
  if (!fontsReady) {
    const all = [...SERIF_FONTS, ...SCRIPT_FONTS, ...CAPS_FONTS]
    fontsReady = Promise.all(all.map((f) => document.fonts.load(`${f.weight} 60px "${f.family}"`, FONT_SAMPLE)))
      .then(() => undefined)
      .catch(() => undefined) // font lỗi vẫn vẽ bằng font dự phòng, không treo trình sửa
  }
  return fontsReady
}

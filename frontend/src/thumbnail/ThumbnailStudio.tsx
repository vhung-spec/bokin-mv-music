/** Khu "Ảnh bìa YouTube" (#/anh-bia, #/anh-bia/<id>). Tách thành gói riêng (tải khi mở) vì kèm Fabric.js + font. */
import { useEffect } from 'react'
import './thumb.css'
import ThumbEditor from './ThumbEditor'
import ThumbList from './ThumbList'

export default function ThumbnailStudio({ id }: { id?: string }) {
  // đi từ trang khác (vd. cuối khu Bàn giao) sang: mở từ đầu trang, không giữ vị trí cuộn cũ
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [id])
  return id ? <ThumbEditor key={id} id={id} /> : <ThumbList />
}

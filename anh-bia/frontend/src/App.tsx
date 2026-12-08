/** App Ảnh bìa YouTube — app riêng, tách khỏi BOKIN MV Studio.
 *  #/            danh sách + tạo ảnh bìa mới
 *  #/sua/<id>    trình sửa (chữ, bố cục, ✨ Claude đề xuất, xuất JPG)
 *  #/tai-khoan   tài khoản + nhật ký (quản trị) */
import { useEffect, useState } from 'react'
import { AuthGate } from './auth'
import UsersPage from './pages/UsersPage'
import './thumbnail/thumb.css'
import ThumbEditor from './thumbnail/ThumbEditor'
import ThumbList from './thumbnail/ThumbList'
import { ToastProvider } from './util'

function useHash() {
  const [h, setH] = useState(window.location.hash)
  useEffect(() => {
    const f = () => setH(window.location.hash)
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [])
  return h
}

export default function App() {
  const hash = useHash()
  const parts = hash.replace(/^#\/?/, '').split('/')
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [hash])
  // báo máy chủ "cửa sổ app còn mở" (bản Windows tự tắt khi không còn cửa sổ nào ~15 phút)
  useEffect(() => {
    const ping = () => fetch('/api/ping', { cache: 'no-store' }).catch(() => {})
    ping()
    const iv = window.setInterval(ping, 60_000)
    return () => window.clearInterval(iv)
  }, [])
  let page: React.ReactNode
  if (parts[0] === 'sua' && parts[1]) page = <ThumbEditor key={parts[1]} id={parts[1]} />
  else if (parts[0] === 'tai-khoan') page = <UsersPage />
  else page = <ThumbList />
  return (
    <ToastProvider>
      <AuthGate>{page}</AuthGate>
    </ToastProvider>
  )
}

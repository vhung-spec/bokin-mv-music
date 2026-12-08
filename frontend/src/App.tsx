import { useEffect, useState } from 'react'
import { ToastProvider } from './util'
import Home from './pages/Home'
import ProjectPage from './pages/ProjectPage'
import SettingsPage from './pages/SettingsPage'
import MetricsPage from './pages/MetricsPage'
import UsersPage from './pages/UsersPage'
import { AuthGate } from './auth'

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
  let page: React.ReactNode
  if (parts[0] === 'p' && parts[1]) page = <ProjectPage key={parts[1]} pid={parts[1]} step={parts[2] || 'bai-hat'} sub={parts[3] || ''} />
  else if (parts[0] === 'cai-dat') page = <SettingsPage />
  else if (parts[0] === 'thong-ke') page = <MetricsPage />
  else if (parts[0] === 'tai-khoan') page = <UsersPage />
  else page = <Home />
  return (
    <ToastProvider>
      <AuthGate>{page}</AuthGate>
    </ToastProvider>
  )
}

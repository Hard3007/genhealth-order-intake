import { useEffect, useState } from 'react'
import { clearToken, getToken, me, setUnauthorizedHandler, type User } from './api'
import { LoginPage } from './components/LoginPage'
import { OrderDetailPage } from './components/OrderDetailPage'
import { OrdersPage } from './components/OrdersPage'
import { Button } from './components/ui'

// Hash routes: #/orders and #/orders/:id
type Route = { page: 'orders' } | { page: 'order'; id: number }

function parseHash(hash: string): Route {
  const m = hash.match(/^#\/orders\/(\d+)$/)
  return m ? { page: 'order', id: Number(m[1]) } : { page: 'orders' }
}

function useRoute(): [Route, (hash: string) => void] {
  const [route, setRoute] = useState(() => parseHash(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return [route, (hash) => (window.location.hash = hash)]
}

export default function App() {
  const [route, navigate] = useRoute()
  const [authed, setAuthed] = useState(() => getToken() !== null)
  const [user, setUser] = useState<User | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAuthed(false)
      setUser(null)
      setNotice('Your session has expired. Please sign in again.')
    })
  }, [])

  useEffect(() => {
    if (authed) me().then(setUser).catch(() => {})
  }, [authed])

  if (!authed) {
    return (
      <LoginPage
        notice={notice}
        onLoggedIn={() => {
          setNotice(null)
          setAuthed(true)
        }}
      />
    )
  }

  function logout() {
    clearToken()
    setAuthed(false)
    setUser(null)
    setNotice(null)
    navigate('#/orders')
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <a href="#/orders" className="text-sm font-semibold tracking-tight">
            Order Intake
          </a>
          <div className="flex items-center gap-3 text-sm">
            {user && <span className="text-slate-500">{user.email}</span>}
            <Button variant="secondary" onClick={logout}>
              Log out
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-6">
        {route.page === 'order' ? (
          <OrderDetailPage key={route.id} id={route.id} onBack={() => navigate('#/orders')} />
        ) : (
          <OrdersPage onOpen={(id) => navigate(`#/orders/${id}`)} />
        )}
      </main>
    </div>
  )
}

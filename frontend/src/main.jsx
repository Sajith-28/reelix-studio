import { lazy, StrictMode, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import ErrorBoundary from './components/ErrorBoundary.jsx'
import FrontDoor from './components/FrontDoor.jsx'
import { inStudio, STUDIO } from './lib/route'

const openStudio = () => import('./App.jsx')
const App = lazy(openStudio)
const Landing = lazy(() => import('./components/Landing.jsx'))

/** "/" is the landing page, "/studio" the app itself. */
function Site() {
  const [studio, setStudio] = useState(inStudio)
  useEffect(() => {
    const look = () => setStudio(inStudio())
    window.addEventListener('popstate', look)
    return () => window.removeEventListener('popstate', look)
  }, [])
  useEffect(() => { if (!studio) { const t = setTimeout(openStudio, 2500); return () => clearTimeout(t) } }, [studio]) // ready before the button is pressed
  const enter = () => { window.history.pushState(null, '', STUDIO); setStudio(true) }
  return (
    <Suspense fallback={<div className="h-dvh bg-slate-950" />}>
      {studio ? <FrontDoor><App /></FrontDoor> : <Landing onEnter={enter} />}
    </Suspense>
  )
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary>
      <Site />
    </ErrorBoundary>
  </StrictMode>,
)

// The opening picture leaves as soon as the app is on screen, but is never just a flicker.
const splash = document.getElementById('splash')
setTimeout(() => {
  splash?.classList.add('gone')
  setTimeout(() => splash?.remove(), 500)
}, Math.max(0, 900 - performance.now()))

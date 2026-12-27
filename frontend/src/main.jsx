import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import FrontDoor from './components/FrontDoor.jsx'
import ErrorBoundary from './components/ErrorBoundary.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary>
      <FrontDoor><App /></FrontDoor>
    </ErrorBoundary>
  </StrictMode>,
)

// The opening picture leaves as soon as the app is on screen, but is never just a flicker.
const splash = document.getElementById('splash')
setTimeout(() => {
  splash?.classList.add('gone')
  setTimeout(() => splash?.remove(), 500)
}, Math.max(0, 900 - performance.now()))

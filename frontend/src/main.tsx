import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// 폰트는 번들에 넣는다. 차량 PC 는 인터넷이 없을 수 있다.
import '@fontsource/ibm-plex-sans-kr/400.css'
import '@fontsource/ibm-plex-sans-kr/500.css'
import '@fontsource/ibm-plex-sans-kr/600.css'
import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/latin-500.css'
import '@fontsource/ibm-plex-mono/latin-600.css'
import { App } from './App'
import './styles.css'

const container = document.getElementById('root')
if (!container) throw new Error('#root 를 찾을 수 없다')

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

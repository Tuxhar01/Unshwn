import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { LandingPage } from './features/landing/LandingPage'
import { InvestigationWorkspace } from './features/investigation/InvestigationWorkspace'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/workspace" element={<InvestigationWorkspace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}

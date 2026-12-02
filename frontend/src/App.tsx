import { BrowserRouter, Route, Routes } from 'react-router-dom'

import { PitWall } from './pages/PitWall'
import { Setup } from './pages/Setup'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Setup />} />
        <Route path="/sessions/:id" element={<PitWall />} />
      </Routes>
    </BrowserRouter>
  )
}

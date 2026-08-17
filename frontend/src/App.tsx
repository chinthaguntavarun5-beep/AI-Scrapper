import { Route, Routes } from "react-router-dom"
import { AppShell } from "@/components/layout/AppShell"
import { DashboardPage } from "@/pages/DashboardPage"
import { RunsPage } from "@/pages/RunsPage"
import { RunDetailPage } from "@/pages/RunDetailPage"
import { ExplorePage } from "@/pages/ExplorePage"
import { EntitiesPage } from "@/pages/EntitiesPage"
import { SourcesPage } from "@/pages/SourcesPage"
import { QuarantinePage } from "@/pages/QuarantinePage"
import { ExportPage } from "@/pages/ExportPage"

function App() {
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/runs" element={<RunsPage />} />
        <Route path="/runs/:runId" element={<RunDetailPage />} />
        <Route path="/explore/:category" element={<ExplorePage />} />
        <Route path="/entities" element={<EntitiesPage />} />
        <Route path="/sources" element={<SourcesPage />} />
        <Route path="/quarantine" element={<QuarantinePage />} />
        <Route path="/export" element={<ExportPage />} />
      </Routes>
    </AppShell>
  )
}

export default App

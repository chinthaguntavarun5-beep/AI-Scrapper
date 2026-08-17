import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { PhaseCard } from "@/components/PhaseCard"
import { ProviderChainPanel } from "@/components/ProviderChainPanel"
import { QueueDepthChart } from "@/components/QueueDepthChart"
import { LiveLogConsole } from "@/components/LiveLogConsole"
import { VERTICALS } from "@/lib/verticals"

export function DashboardPage() {
  return (
    <div className="flex flex-col gap-6">
      <section>
        <h1 className="mb-3 text-lg font-semibold">Run control</h1>
        <div className="grid grid-cols-5 gap-3">
          {VERTICALS.map((def) => (
            <PhaseCard key={def.vertical} def={def} />
          ))}
        </div>
      </section>

      <div className="grid grid-cols-2 gap-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">LLM fallback chain</CardTitle>
          </CardHeader>
          <CardContent>
            <ProviderChainPanel />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Work-queue depth</CardTitle>
          </CardHeader>
          <CardContent>
            <QueueDepthChart />
          </CardContent>
        </Card>
      </div>

      <section>
        <h2 className="mb-3 text-lg font-semibold">Live pipeline log</h2>
        <LiveLogConsole streamUrl="/api/events" />
      </section>
    </div>
  )
}

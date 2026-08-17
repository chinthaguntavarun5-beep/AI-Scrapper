import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { useStartRun, useStopRun } from "@/lib/queries"
import type { RunObject } from "@/lib/types"
import type { VerticalDef } from "@/lib/verticals"
import { ApiError } from "@/lib/api"
import { Loader2 } from "lucide-react"

const ACTIVE_STATUSES: RunObject["status"][] = ["starting", "running", "stopping"]

export function RunControlButton({
  def,
  latestRun,
}: {
  def: VerticalDef
  latestRun: RunObject | undefined
}) {
  const startMutation = useStartRun()
  const stopMutation = useStopRun()

  const isActive = !!latestRun && ACTIVE_STATUSES.includes(latestRun.status)

  const handleStart = () => {
    startMutation.mutate(
      { phase: def.phase, vertical: def.vertical },
      {
        onSuccess: (run) => toast.success(`${def.label} run started`, { description: `run_id ${run.run_id}` }),
        onError: (err) => {
          const message = err instanceof ApiError ? err.message : "failed to start run"
          toast.error(`Could not start ${def.label}`, { description: message })
        },
      },
    )
  }

  const handleStop = () => {
    if (!latestRun) return
    stopMutation.mutate(latestRun.run_id, {
      onSuccess: () => toast.info(`Stop requested for ${def.label}`),
      onError: (err) => {
        const message = err instanceof ApiError ? err.message : "failed to stop run"
        toast.error(`Could not stop ${def.label}`, { description: message })
      },
    })
  }

  if (isActive) {
    const stopping = latestRun?.status === "stopping"
    return (
      <Button
        size="sm"
        variant="destructive"
        onClick={handleStop}
        disabled={stopMutation.isPending || stopping}
      >
        {stopMutation.isPending || stopping ? (
          <>
            <Loader2 className="size-3.5 animate-spin" /> Stopping…
          </>
        ) : (
          "Stop"
        )}
      </Button>
    )
  }

  return (
    <Button size="sm" onClick={handleStart} disabled={startMutation.isPending}>
      {startMutation.isPending ? (
        <>
          <Loader2 className="size-3.5 animate-spin" /> Starting…
        </>
      ) : (
        "Start"
      )}
    </Button>
  )
}

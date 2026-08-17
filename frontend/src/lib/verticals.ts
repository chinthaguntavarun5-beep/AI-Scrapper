import type { RunPhase, RunVertical } from "./types"

export interface VerticalDef {
  vertical: RunVertical
  phase: RunPhase
  label: string
}

// Runnable verticals and their phase, per docs/api-contract.md "Runs".
// entity_resolution and export are deliberately absent — they are not
// separately startable phases through POST /api/runs.
export const VERTICALS: VerticalDef[] = [
  { vertical: "startups", phase: "phase1", label: "Startups" },
  { vertical: "products", phase: "phase1", label: "Products" },
  { vertical: "papers", phase: "phase1", label: "Research Papers" },
  { vertical: "news", phase: "phase2", label: "News" },
  { vertical: "jobs", phase: "phase2", label: "Jobs" },
]

export const EXPLORE_TABS = [
  { slug: "startup", label: "Startups" },
  { slug: "product", label: "Products" },
  { slug: "research_paper", label: "Research Papers" },
  { slug: "job", label: "Jobs" },
  { slug: "news", label: "News" },
  { slug: "entity-mappings", label: "Entity Mapping Log" },
] as const

export type ExploreSlug = (typeof EXPLORE_TABS)[number]["slug"]

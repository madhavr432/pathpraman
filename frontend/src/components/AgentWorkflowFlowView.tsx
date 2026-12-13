import React from 'react';
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  Eye,
  FileCheck2,
  GitBranch,
  HardDriveUpload,
  Layers,
  Loader2,
  Scale,
  ScanText,
  ShieldCheck,
} from 'lucide-react';
import type { Row } from '../api';

export interface AgentWorkflowFlowViewProps {
  mode?: 'architecture' | 'live';
  pipelineStatus?: Row | null;
  filesCount?: number;
  findingsCount?: number;
  judgementCount?: number;
  reviewedCount?: number;
}

type StageState = 'done' | 'active' | 'warning' | 'pending';

const STAGE_ORDER = [
  'initializing',
  'hygiene',
  'extraction',
  'semantic_indexing',
  'engineering_validation',
  'cad_vlm',
  'findings_generation',
  'finished',
];

function stageRank(stageRaw: unknown): number {
  const s = String(stageRaw || '').toLowerCase();
  const idx = STAGE_ORDER.indexOf(s);
  return idx >= 0 ? idx : -1;
}

function statusPill(st: StageState): { label: string; cls: string; icon: React.ReactNode } {
  if (st === 'done') {
    return {
      label: 'Completed',
      cls: 'bg-success-container text-on-success-container border-success/30',
      icon: <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />,
    };
  }
  if (st === 'active') {
    return {
      label: 'Running Now',
      cls: 'bg-secondary-container text-on-secondary-container border-secondary/40',
      icon: <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />,
    };
  }
  if (st === 'warning') {
    return {
      label: 'Completed w/ Notes',
      cls: 'bg-warning-container text-on-warning-container border-warning/30',
      icon: <Clock className="w-3.5 h-3.5" aria-hidden="true" />,
    };
  }
  return {
    label: 'Awaiting Run',
    cls: 'bg-surface-container-low text-on-surface-variant border-outline-variant',
    icon: <Clock className="w-3.5 h-3.5" aria-hidden="true" />,
  };
}

export const AgentWorkflowFlowView: React.FC<AgentWorkflowFlowViewProps> = ({
  mode = 'architecture',
  pipelineStatus = null,
  filesCount = 0,
  findingsCount = 0,
  judgementCount = 0,
  reviewedCount = 0,
}) => {
  const isLive = mode === 'live';
  const pStatus = String(pipelineStatus?.status || '').toLowerCase();
  const pStage = String(pipelineStatus?.stage || '').toLowerCase();
  const curRank = stageRank(pStage);
  const finished = pStatus === 'completed' || pStatus === 'completed_with_warnings' || pStage === 'finished';
  const counts = (pipelineStatus?.counts as Record<string, number>) || {};
  const comparisons = (pipelineStatus?.comparisons as Record<string, number>) || {};

  function resolveAgentState(agentRank: number, hasWarning = false): StageState {
    if (!isLive) return 'done';
    if (!pipelineStatus && filesCount === 0) return 'pending';
    if (finished) return hasWarning ? 'warning' : 'done';
    if (!pipelineStatus && agentRank === 0 && filesCount > 0) return 'done';
    if (curRank < 0) return 'pending';
    if (curRank > agentRank) return hasWarning ? 'warning' : 'done';
    if (curRank === agentRank) return 'active';
    return 'pending';
  }

  const agents: Array<{
    id: string;
    step: string;
    name: string;
    role: string;
    icon: React.ReactNode;
    inputs: string;
    outputs: string;
    state: StageState;
    metrics: string[];
  }> = [
    {
      id: 'intake',
      step: 'Agent 1',
      name: 'Intake, ZIP & Hygiene Guard Agent',
      role: 'Validates uploads, unpacks ZIP archives, computes SHA-256 hashes, checks mandatory package items, and flags stale template leaks (e.g., wrong NH/city names in metadata, Excel headers, or PPTX slides).',
      icon: <HardDriveUpload className="w-4 h-4 text-secondary" aria-hidden="true" />,
      inputs: 'PDF, XLSX, PPTX, KMZ, ZIP manifests',
      outputs: 'SQLite files + completeness_items + hygiene findings',
      state: resolveAgentState(1),
      metrics: isLive
        ? [
            `Files registered: ${filesCount}`,
            `Hygiene flags: ${counts.hygiene_findings_created ?? 0}`,
            `Blank appendices: ${counts.blank_appendices ?? 0}`,
          ]
        : ['SHA-256 duplicate guard', 'Blank Annexure A-IV check', 'Metadata & sheet leak scan'],
    },
    {
      id: 'ingestion',
      step: 'Agent 2',
      name: 'Multi-Format Extraction & OCR Agent',
      role: 'Extracts text, schedules, TCS tables, BOQ formulas (#REF!/#N/A/#DIV/0!), presentation tables, KMZ geometry (Pure-Python UTM), and runs RapidOCR on scanned/empty-text pages + MiniLM semantic chunking.',
      icon: <ScanText className="w-4 h-4 text-secondary" aria-hidden="true" />,
      inputs: 'Registered DPR PDFs, XLSX, PPTX, KMZ',
      outputs: 'DuckDB tables + SQLite FTS5 & sqlite-vec index',
      state: resolveAgentState(2, Boolean(counts.ocr_pages_deferred || counts.semantic_passages_deferred)),
      metrics: isLive
        ? [
            `PDF pages: ${counts.pages ?? 0} (OCR: ${counts.ocr_pages_processed ?? 0}/${counts.ocr_pages_needed ?? 0})`,
            `Excel sheets: ${counts.sheets ?? 0} | Cached errors: ${counts.cached_errors ?? 0}`,
            `Curve / KMZ: ${counts.curve_rows_persisted ?? 0} / ${counts.kmz_features_persisted ?? 0} | Semantic: ${counts.semantic_chunks_indexed ?? 0}`,
          ]
        : ['PyPDF + Docling + RapidOCR', 'OpenPyXL formula scan', 'Pure-Python KMZ UTM length'],
    },
    {
      id: 'engineering',
      step: 'Agent 3',
      name: 'Deterministic Engineering & IRC Rules Agent',
      role: 'Cross-checks Schedule A/B/C/D vs Draft DPR vs PATSC PPT vs Cost RECAP (structures, costs, pavement, corridor length), enforces Appendix A-IV chainage basis guard, and evaluates verified IRC:SP:84 / SP:23 rules.',
      icon: <Cpu className="w-4 h-4 text-secondary" aria-hidden="true" />,
      inputs: 'Normalized DuckDB schedule, cost, TCS & curve rows',
      outputs: 'Deterministic comparison results & rule findings',
      state: resolveAgentState(4),
      metrics: isLive
        ? [
            `Schedule / TCS rows: ${counts.schedule_candidates ?? 0} / ${counts.tcs_candidates ?? 0}`,
            `Matches / Differences: ${comparisons.match ?? 0} / ${comparisons.difference ?? 0}`,
            `Curated IRC rules seeded: ${counts.curated_rules_seeded ?? 0}`,
          ]
        : ['Zero LLM math — pure Python/SQL', 'Existing vs Design chainage guard', 'IRC:SP:84 & SP:23 rule registry'],
    },
    {
      id: 'cad_vlm',
      step: 'Agent 4',
      name: 'CAD CropBox & Visual VLM Agent',
      role: 'Detects large A1 Plan & Profile and raster drawing pages, renders bounding-box PNG crops anchored in run evidence storage, and invokes local Ollama (Qwen2.5-VL 3B) to extract drawing labels & legend figures.',
      icon: <Eye className="w-4 h-4 text-secondary" aria-hidden="true" />,
      inputs: 'Flagged drawing/figure pages (>50 MiB CAD & rasters)',
      outputs: 'Tier-2 Visual Verification Cards + PNG evidence crops',
      state: resolveAgentState(5, Boolean(counts.vlm_pages_deferred || counts.cad_deferred_pages)),
      metrics: isLive
        ? [
            `Drawing cards flagged: ${counts.cad_flagged_pages ?? 0}`,
            `VLM processed / deferred: ${counts.vlm_pages_processed ?? 0} / ${counts.vlm_pages_deferred ?? 0}`,
            `Large CAD pages deferred: ${counts.cad_deferred_pages ?? 0}`,
          ]
        : ['CropBox PNG generator', 'Local Ollama Qwen2.5-VL 3B', '1-model VRAM swap guard'],
    },
    {
      id: 'guard',
      step: 'Agent 5',
      name: 'Evidence Validation & Audit Guard Agent',
      role: 'Verifies that every generated finding carries exact Source A / Source B locators (file + page/sheet/cell/slide), enforces NHAI severity/tier contracts, and prevents ungrounded or auto-approved conclusions.',
      icon: <ShieldCheck className="w-4 h-4 text-secondary" aria-hidden="true" />,
      inputs: 'All candidate discrepancies, rule hits & visual cards',
      outputs: 'Validated findings + finding_sources + Tier-3 checklist',
      state: resolveAgentState(6),
      metrics: isLive
        ? [
            `Findings persisted: ${findingsCount || (counts.hygiene_findings_created ?? 0)}`,
            `Tier-3 Judgement items: ${judgementCount || counts.judgement_items_seeded || 6}`,
            `Officer decisions recorded: ${reviewedCount}`,
          ]
        : ['Mandatory source locator check', '4 NHAI severities enforcement', 'No automatic engineering approval'],
    },
    {
      id: 'assistant',
      step: 'Agent 6',
      name: 'Officer Review Workbench & Grounded AI Chatbot',
      role: 'Powers officer Confirm/Decline/Needs Info workflows, bulk Excel decisions, R1→R2 revision diffs, clean PDF/JSON exports, and the bilingual local Qwen 2.5 7B chatbot grounded in SQLite FTS + DuckDB + hybrid RAG.',
      icon: <Bot className="w-4 h-4 text-secondary" aria-hidden="true" />,
      inputs: 'Officer queries, decisions, findings & indexed IRC PDFs',
      outputs: 'Grounded answers with [FIND-/IRC] citations + PDF/JSON reports',
      state: isLive ? (findingsCount > 0 ? 'done' : 'pending') : 'done',
      metrics: isLive
        ? [
            `Reviewed / Total: ${reviewedCount} / ${findingsCount}`,
            `Export formats: PDF + JSON`,
            `Chat model: Local Qwen 2.5 7B + WAL fallback`,
          ]
        : ['Review-scoped & Home KB modes', 'Inline Finding & PDF links', 'Interactive Officer HITL gate'],
    },
  ];

  const pipelineLayers = [
    {
      title: '1. DPR Package Intake',
      sub: 'PDFs, XLSX, PPTX, KMZ, ZIP',
      detail: 'SHA-256 Registry & Hygiene',
      icon: <Layers className="w-4 h-4 text-primary" aria-hidden="true" />,
      cls: 'bg-white border-outline-variant',
    },
    {
      title: '2. Local Parsers & OCR',
      sub: 'PyPDF, Docling, RapidOCR, OpenPyXL',
      detail: 'Pages, Sheets, Slides, UTM, Chunks',
      icon: <ScanText className="w-4 h-4 text-primary" aria-hidden="true" />,
      cls: 'bg-white border-outline-variant',
    },
    {
      title: '3. Dual Canonical DB',
      sub: 'SQLite WAL + DuckDB + sqlite-vec',
      detail: 'State, FTS5, Analytical SQL, Crops',
      icon: <Database className="w-4 h-4 text-secondary" aria-hidden="true" />,
      cls: 'bg-surface-container-low border-secondary/30',
    },
    {
      title: '4. Audit & VLM Agents',
      sub: 'Deterministic Rules + Qwen2.5-VL',
      detail: 'Cross-Checks + Evidence Guard',
      icon: <GitBranch className="w-4 h-4 text-secondary" aria-hidden="true" />,
      cls: 'bg-surface-container-low border-secondary/30',
    },
    {
      title: '5. Officer Workbench & AI',
      sub: 'HITL Review + Qwen 2.5 7B + PDF',
      detail: 'Confirm/Decline, Diagnostics, Export',
      icon: <Scale className="w-4 h-4 text-primary" aria-hidden="true" />,
      cls: 'bg-primary-container/50 border-primary/30',
    },
  ];

  return (
    <div className="space-y-5">
      {/* Horizontal Data Flow Strip */}
      <div className="bg-surface border border-outline-variant rounded p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-[15px] font-semibold text-primary flex items-center gap-2">
              <FileCheck2 className="w-4 h-4 text-secondary" aria-hidden="true" />
              <span>End-to-End Local Data Flow Architecture</span>
            </h3>
            <p className="text-[12px] text-on-surface-variant mt-0.5">
              Raw documents never leave your machine — every extracted metric, crop, and discrepancy flows into SQLite WAL + DuckDB under strict evidence validation.
            </p>
          </div>
          <span className="px-2.5 py-1 rounded-sm bg-secondary-container text-on-secondary-container text-[11px] font-semibold">
            100% Local &amp; Offline Pipeline
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-5 gap-2.5 items-stretch">
          {pipelineLayers.map((layer, idx) => (
            <div key={layer.title} className="flex items-stretch gap-2">
              <div className={`flex-1 border rounded p-3 space-y-1 ${layer.cls}`}>
                <div className="flex items-center gap-1.5 text-[12px] font-bold text-primary">
                  {layer.icon}
                  <span>{layer.title}</span>
                </div>
                <div className="text-[11.5px] font-medium text-on-surface">{layer.sub}</div>
                <div className="text-[11px] text-on-surface-variant">{layer.detail}</div>
              </div>
              {idx < pipelineLayers.length - 1 && (
                <div className="hidden md:flex items-center text-secondary shrink-0" aria-hidden="true">
                  <ArrowRight className="w-4 h-4" />
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* 6 Coordinated Specialist Agents */}
      <div className="space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[15px] font-semibold text-primary">
            Multi-Agent Execution Pipeline ({agents.length} Coordinated Specialist Agents)
          </h3>
          {isLive && pipelineStatus && (
            <span className="text-[12px] text-on-surface-variant">
              Current Stage: <strong className="text-primary">{String(pipelineStatus.stage || 'idle').replace(/_/g, ' ')}</strong>
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3.5">
          {agents.map((ag) => {
            const pill = statusPill(ag.state);
            return (
              <article
                key={ag.id}
                className="bg-white border border-outline-variant rounded p-4 flex flex-col justify-between gap-3"
              >
                <div className="space-y-2">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded-sm bg-primary text-on-primary text-[11px] font-bold">
                        {ag.step}
                      </span>
                      <div className="flex items-center gap-1.5 text-[14px] font-semibold text-primary">
                        {ag.icon}
                        <span>{ag.name}</span>
                      </div>
                    </div>
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-sm border text-[11px] font-semibold ${pill.cls}`}
                    >
                      {pill.icon}
                      <span>{pill.label}</span>
                    </span>
                  </div>
                  <p className="text-[12.5px] text-on-surface-variant leading-relaxed">{ag.role}</p>
                </div>

                <div className="space-y-2 pt-2 border-t border-outline-variant text-[11.5px]">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-on-surface-variant">
                    <div>
                      <strong className="text-primary">Reads:</strong> {ag.inputs}
                    </div>
                    <div>
                      <strong className="text-primary">Writes:</strong> {ag.outputs}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                    {ag.metrics.map((m) => (
                      <span
                        key={m}
                        className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px] font-medium text-primary"
                      >
                        {m}
                      </span>
                    ))}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      </div>
    </div>
  );
};

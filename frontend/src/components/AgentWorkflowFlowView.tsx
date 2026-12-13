import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Bot,
  CheckCircle2,
  ChevronRight,
  Clock,
  Cpu,
  Database,
  Eye,
  GitBranch,
  HardDriveUpload,
  Loader2,
  Scale,
  ScanText,
  ShieldCheck,
  X,
} from 'lucide-react';
import type { DprFile, Row } from '../api';
import { cleanDisplayText, estimatePipelineTiming, humanizeEnum } from '../utils/formatters';

export interface AgentWorkflowFlowViewProps {
  mode?: 'architecture' | 'live';
  pipelineStatus?: Row | null;
  files?: DprFile[];
  filesCount?: number;
  findingsCount?: number;
  judgementCount?: number;
  reviewedCount?: number;
}

type StageState = 'done' | 'active' | 'warning' | 'pending';

interface AgentNodeDef {
  id: 'orchestrator' | 'intake' | 'extraction' | 'semantic' | 'engineering' | 'cad_vlm' | 'guard' | 'workbench';
  step: string;
  shortName: string;
  fullName: string;
  currentFileLabel: string;
  role: string;
  tools: string;
  reads: string;
  writes: string;
  state: StageState;
  accentBorder: string;
  accentHeaderBg: string;
  accentBadge: string;
  glowClasses: string;
  icon: React.ReactNode;
  metrics: string[];
}

function statusPill(st: StageState): { label: string; cls: string; icon: React.ReactNode } {
  if (st === 'done') {
    return {
      label: 'Done',
      cls: 'bg-emerald-50 text-emerald-700 border-emerald-200',
      icon: <CheckCircle2 className="w-3 h-3" aria-hidden="true" />,
    };
  }
  if (st === 'active') {
    return {
      label: 'Running',
      cls: 'bg-sky-600 text-white border-sky-500 shadow-sm',
      icon: <Loader2 className="w-3 h-3 animate-spin" aria-hidden="true" />,
    };
  }
  if (st === 'warning') {
    return {
      label: 'Notes',
      cls: 'bg-amber-50 text-amber-800 border-amber-200',
      icon: <Clock className="w-3 h-3" aria-hidden="true" />,
    };
  }
  return {
    label: 'Queued',
    cls: 'bg-slate-100 text-slate-600 border-slate-200',
    icon: <Clock className="w-3 h-3" aria-hidden="true" />,
  };
}

export const AgentWorkflowFlowView: React.FC<AgentWorkflowFlowViewProps> = ({
  mode = 'architecture',
  pipelineStatus = null,
  files = [],
  filesCount = 0,
  findingsCount = 0,
  judgementCount = 0,
  reviewedCount = 0,
}) => {
  const [selectedId, setSelectedId] = useState<AgentNodeDef['id'] | null>(null);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  const isLive = mode === 'live';
  const pStatus = String(pipelineStatus?.status || '').toLowerCase();
  const pStage = String(pipelineStatus?.stage || '').toLowerCase();
  const isRunning = isLive && pStatus === 'processing';
  const isFinished = pStatus === 'completed' || pStatus === 'completed_with_warnings' || pStage === 'finished';

  useEffect(() => {
    if (!isRunning) return;
    setNowMs(Date.now());
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, [isRunning]);

  const timing = useMemo(
    () => (isLive ? estimatePipelineTiming(pipelineStatus, nowMs) : null),
    [isLive, pipelineStatus, nowMs]
  );

  const counts = (pipelineStatus?.counts as Record<string, number>) || {};
  const comparisons = (pipelineStatus?.comparisons as Record<string, number>) || {};
  const agentFiles = (pipelineStatus?.agent_files as Record<string, string>) || {};
  const backendActiveAgent = String(pipelineStatus?.current_agent || '').toLowerCase();
  const backendCurrentFile = pipelineStatus?.current_file ? cleanDisplayText(String(pipelineStatus.current_file)) : '';
  const filesDone = Number(pipelineStatus?.files_done ?? 0);
  const filesTotal = Number(pipelineStatus?.files_total ?? filesCount);

  const cleanFileNames = useMemo(
    () =>
      files.map((f) => cleanDisplayText(String(f.original_name || f.relative_path || f.file_id || ''))).filter(Boolean),
    [files]
  );

  // Determine which agent ID is actively executing right now
  const activeAgentId = useMemo<AgentNodeDef['id'] | null>(() => {
    if (!isRunning) return null;
    if (
      backendActiveAgent === 'orchestrator' ||
      backendActiveAgent === 'intake' ||
      backendActiveAgent === 'extraction' ||
      backendActiveAgent === 'semantic' ||
      backendActiveAgent === 'engineering' ||
      backendActiveAgent === 'cad_vlm' ||
      backendActiveAgent === 'guard' ||
      backendActiveAgent === 'workbench'
    ) {
      return backendActiveAgent;
    }
    if (pStage === 'initializing') return 'orchestrator';
    if (pStage === 'hygiene') return 'intake';
    if (pStage === 'extraction' || pStage === 'ocr' || pStage === 'visual_tables') return 'extraction';
    if (pStage === 'semantic_indexing' || pStage === 'curated_rules') return 'semantic';
    if (pStage === 'engineering' || pStage === 'gis_validation') return 'engineering';
    if (pStage === 'cad_vlm') return 'cad_vlm';
    if (pStage === 'findings') return 'guard';
    return 'orchestrator';
  }, [isRunning, backendActiveAgent, pStage]);

  // Logical completion rank along the real MasterPipeline sequence
  // 0 initializing -> 1 extraction/semantic -> 2 hygiene/intake -> 3 cad_vlm -> 4 engineering -> 5 findings/guard -> 6 finished
  function stageStepOrder(stage: string): number {
    if (stage === 'initializing') return 0;
    if (stage === 'extraction' || stage === 'ocr' || stage === 'visual_tables' || stage === 'semantic_indexing') return 1;
    if (stage === 'curated_rules' || stage === 'hygiene') return 2;
    if (stage === 'cad_vlm') return 3;
    if (stage === 'engineering' || stage === 'gis_validation') return 4;
    if (stage === 'findings') return 5;
    if (stage === 'finished') return 6;
    return -1;
  }

  const curOrder = stageStepOrder(pStage);

  function resolveState(id: AgentNodeDef['id'], nodeOrder: number, hasWarning = false): StageState {
    if (!isLive) return 'done';
    if (!pipelineStatus && filesCount === 0) return 'pending';
    if (isFinished) {
      if (id === 'workbench') return reviewedCount > 0 || findingsCount > 0 ? 'done' : 'pending';
      return hasWarning ? 'warning' : 'done';
    }
    if (!pipelineStatus && filesCount > 0) {
      return id === 'orchestrator' || id === 'intake' ? 'done' : 'pending';
    }
    if (activeAgentId === id) return 'active';
    if (id === 'orchestrator' && isRunning) return 'active';
    if (curOrder > nodeOrder) return hasWarning ? 'warning' : 'done';
    if (id === 'semantic' && (counts.semantic_chunks_indexed ?? 0) > 0 && curOrder >= 1) {
      return counts.semantic_passages_deferred ? 'warning' : 'done';
    }
    if (id === 'extraction' && filesDone > 0 && curOrder >= 1) return 'done';
    return 'pending';
  }

  function resolveFileLabel(id: AgentNodeDef['id'], state: StageState): string {
    if (!isLive) {
      const staticMap: Record<AgentNodeDef['id'], string> = {
        orchestrator: 'All uploaded DPR ZIP / PDF / XLSX / KMZ files',
        intake: 'SHA-256 manifest & Appendix A-IV / metadata check',
        extraction: 'Reports, Schedules, Cost Estimate XLSX, PPTX, KMZ',
        semantic: 'DPR volumes & 17 indexed IRC/MoRTH standards',
        engineering: 'DuckDB schedule_rows, cost_rows, curve_rows, tcs_rows',
        cad_vlm: 'Plan & Profile / TCS vector & raster CAD sheets',
        guard: 'All findings & source_a / source_b evidence records',
        workbench: 'Officer Review Console, PDF Report & Qwen 2.5 7B',
      };
      return staticMap[id];
    }

    if (agentFiles[id]) return cleanDisplayText(agentFiles[id]);
    if (state === 'active' && backendCurrentFile) return backendCurrentFile;

    const pFiles = Array.isArray(pipelineStatus?.files) ? (pipelineStatus.files as Row[]) : [];
    const activePf = pFiles.find((pf) => String(pf.status || '').toLowerCase() === 'processing');
    const activePfIdx = activePf ? files.findIndex((f) => f.file_id === activePf.file_id) : -1;
    const activeFallbackName =
      activePfIdx >= 0
        ? cleanFileNames[activePfIdx]
        : filesDone < cleanFileNames.length
          ? cleanFileNames[filesDone]
          : cleanFileNames[cleanFileNames.length - 1] || '';

    const pdfSample =
      cleanFileNames.find((n) => /p&p|plan|profile|tcs|alignment/i.test(n) && n.toLowerCase().endsWith('.pdf')) ||
      cleanFileNames.find((n) => n.toLowerCase().endsWith('.pdf')) ||
      'CAD / DPR PDFs';
    const xlsxSample = cleanFileNames.find((n) => n.toLowerCase().endsWith('.xlsx')) || 'Cost & Curve XLSX';

    if (id === 'orchestrator') {
      if (state === 'active') return activeFallbackName || `Managing ${filesTotal || filesCount} DPR files`;
      return `${filesTotal || filesCount} registered DPR files`;
    }
    if (id === 'intake') {
      if (state === 'active') return activeFallbackName || 'Scanning appendices & leaks';
      if (state === 'done' || state === 'warning') return `${filesCount} files • ${counts.hygiene_findings_created ?? 0} hygiene hits`;
      return 'Waiting for DPR package';
    }
    if (id === 'extraction') {
      if (state === 'active') return activeFallbackName || `Extracting file ${Math.min(filesDone + 1, filesTotal)}/${filesTotal}`;
      if (state === 'done' || state === 'warning') return `${filesDone || filesCount}/${filesTotal || filesCount} files (${xlsxSample})`;
      return 'Awaiting extraction';
    }
    if (id === 'semantic') {
      if (state === 'active') return activeFallbackName || 'Chunking & MiniLM embedding';
      if (state === 'done' || state === 'warning') return `${counts.semantic_chunks_indexed ?? 0} chunks indexed`;
      return 'Awaiting passages';
    }
    if (id === 'engineering') {
      if (state === 'active') return `${xlsxSample} vs Schedules & PPTX`;
      if (state === 'done' || state === 'warning') return `${comparisons.difference ?? 0} mismatches / ${comparisons.match ?? 0} matches`;
      return 'Awaiting normalized tables';
    }
    if (id === 'cad_vlm') {
      if (state === 'active') return `${pdfSample} (CropBox + Qwen2.5-VL)`;
      if (state === 'done' || state === 'warning') return `${pdfSample} (${counts.vlm_pages_processed ?? 0} VLM crops)`;
      return 'Queued after hygiene';
    }
    if (id === 'guard') {
      if (state === 'active') return 'Validating source locators & severities';
      if (state === 'done' || state === 'warning') return `${findingsCount} verified findings`;
      return 'Awaiting candidate findings';
    }
    if (reviewedCount > 0) return `${reviewedCount}/${findingsCount} officer decisions saved`;
    return findingsCount > 0 ? `${findingsCount} findings ready for officer review` : 'Waiting for findings';
  }

  const agents: Record<AgentNodeDef['id'], AgentNodeDef> = useMemo(() => {
    const sOrch = resolveState('orchestrator', 0);
    const sIntake = resolveState('intake', 2);
    const sExtract = resolveState('extraction', 1, Boolean(counts.ocr_pages_deferred));
    const sSemantic = resolveState('semantic', 1, Boolean(counts.semantic_passages_deferred));
    const sEng = resolveState('engineering', 4);
    const sCad = resolveState('cad_vlm', 3, Boolean(counts.vlm_pages_deferred || counts.cad_deferred_pages));
    const sGuard = resolveState('guard', 5);
    const sWork = resolveState('workbench', 6);

    return {
      orchestrator: {
        id: 'orchestrator',
        step: 'Agent 0',
        shortName: 'Orchestrator & DPR Manager',
        fullName: 'Agent 0: Pipeline Orchestrator & Resource Guard',
        currentFileLabel: resolveFileLabel('orchestrator', sOrch),
        role: 'Coordinates bounded stage execution across registered files, enforces upload/VRAM/token limits, updates durable master-pipeline.json state, and protects single-writer SQLite/DuckDB transactions.',
        tools: 'MasterPipeline, BoundedJobManager, Thread Gate',
        reads: 'Registered SQLite manifest & user pipeline budgets',
        writes: 'Stage journal (master-pipeline.json) & pipeline_events',
        state: sOrch,
        accentBorder: 'border-indigo-300',
        accentHeaderBg: 'bg-indigo-50/70',
        accentBadge: 'bg-indigo-700 text-white',
        glowClasses: 'border-indigo-500 ring-2 ring-indigo-400/80 shadow-[0_0_24px_rgba(99,102,241,0.45)] bg-indigo-50/40',
        icon: <Activity className="w-4 h-4 text-indigo-700" aria-hidden="true" />,
        metrics: isLive
          ? [
              `Stage: ${pStage ? humanizeEnum(pStage) : 'idle'}`,
              `Files: ${filesDone}/${filesTotal || filesCount}`,
              `Profile: ${String((pipelineStatus?.options as Row | undefined)?.audit_profile || 'full_dpr')}`,
            ]
          : ['DAG dependency control', 'Bounded memory/VRAM scheduling', 'Interrupt-safe recovery'],
      },
      intake: {
        id: 'intake',
        step: 'Agent 1',
        shortName: 'Intake & Hygiene Guard',
        fullName: 'Agent 1: Package Intake, Completeness & Leak Guard',
        currentFileLabel: resolveFileLabel('intake', sIntake),
        role: 'Verifies SHA-256 checksums, detects missing mandatory DPR volumes, catches blank ANNEXURE / Appendix A-IV stubs, and flags stale template/city leaks in PDFs, Excel, and PPTX.',
        tools: 'Intake Security, nh753b_hygiene, Completeness Matrix',
        reads: 'Uploaded ZIP, PDF, XLSX, PPTX, KMZ files',
        writes: 'files, completeness_items, hygiene findings',
        state: sIntake,
        accentBorder: 'border-emerald-300',
        accentHeaderBg: 'bg-emerald-50/70',
        accentBadge: 'bg-emerald-700 text-white',
        glowClasses: 'border-emerald-500 ring-2 ring-emerald-400/80 shadow-[0_0_24px_rgba(16,185,129,0.45)] bg-emerald-50/40',
        icon: <HardDriveUpload className="w-4 h-4 text-emerald-700" aria-hidden="true" />,
        metrics: isLive
          ? [
              `Files registered: ${filesCount}`,
              `Hygiene findings: ${counts.hygiene_findings_created ?? 0}`,
              `Blank appendices: ${counts.blank_appendices ?? 0}`,
            ]
          : ['SHA-256 tamper guard', 'Blank Appendix A-IV check', 'Stale NH/city leak scan'],
      },
      extraction: {
        id: 'extraction',
        step: 'Agent 2',
        shortName: 'Extraction & OCR Analyst',
        fullName: 'Agent 2: Multi-Format Extraction, BOQ & RapidOCR Analyst',
        currentFileLabel: resolveFileLabel('extraction', sExtract),
        role: 'Extracts digital PDFs, multi-column Schedule A/B & TCS tables (preserving Existing vs Design chainage basis), scans visible/hidden Excel sheets for #REF!/#N/A/#DIV/0!, parses PPTX/KMZ, and runs RapidOCR + IBM Docling.',
        tools: 'PyPDF, OpenPyXL, python-pptx, RapidOCR, IBM Docling, Pure-Python UTM',
        reads: 'DPR PDF volumes, Cost/Curve XLSX, PATSC PPTX, Alignment KMZ',
        writes: 'DuckDB schedule_rows, tcs_rows, cost_rows, curve_rows, kmz_features',
        state: sExtract,
        accentBorder: 'border-sky-300',
        accentHeaderBg: 'bg-sky-50/70',
        accentBadge: 'bg-sky-700 text-white',
        glowClasses: 'border-sky-500 ring-2 ring-sky-400/85 shadow-[0_0_26px_rgba(14,165,233,0.5)] bg-sky-50/50',
        icon: <ScanText className="w-4 h-4 text-sky-700" aria-hidden="true" />,
        metrics: isLive
          ? [
              `PDF pages: ${counts.pages ?? 0} | OCR: ${counts.ocr_pages_processed ?? 0}/${counts.ocr_pages_needed ?? 0}`,
              `Excel sheets: ${counts.sheets ?? 0} | Cached errors: ${counts.cached_errors ?? 0}`,
              `Schedules: ${counts.schedule_candidates ?? 0} | TCS: ${counts.tcs_candidates ?? 0}`,
            ]
          : ['PyPDF + Docling + RapidOCR', 'Hidden/visible Excel formula audit', 'KMZ centerline projection'],
      },
      semantic: {
        id: 'semantic',
        step: 'Agent 3',
        shortName: 'Semantic & Standards KB',
        fullName: 'Agent 3: Semantic Indexer & IRC/MoRTH Rule Seeder',
        currentFileLabel: resolveFileLabel('semantic', sSemantic),
        role: 'Chunks extracted DPR text and embeds passages locally via CPU all-MiniLM-L6-v2 into SQLite vector + FTS5 tables, while seeding curated IRC:SP:84-2019 rules and Tier-3 officer judgement items.',
        tools: 'all-MiniLM-L6-v2 (384d), sqlite-vec, SQLite FTS5, curated_rules',
        reads: 'Extracted DPR passages + 17 indexed IRC/MoRTH standards',
        writes: 'semantic.sqlite vectors/FTS5 + requirements + judgement_items',
        state: sSemantic,
        accentBorder: 'border-violet-300',
        accentHeaderBg: 'bg-violet-50/70',
        accentBadge: 'bg-violet-700 text-white',
        glowClasses: 'border-violet-500 ring-2 ring-violet-400/85 shadow-[0_0_24px_rgba(139,92,246,0.45)] bg-violet-50/40',
        icon: <Database className="w-4 h-4 text-violet-700" aria-hidden="true" />,
        metrics: isLive
          ? [
              `Passages indexed: ${counts.semantic_passages_indexed ?? 0}/${counts.semantic_passages_discovered ?? 0}`,
              `Vector chunks: ${counts.semantic_chunks_indexed ?? 0}`,
              `Curated IRC rules: ${counts.curated_rules_seeded ?? 0}`,
            ]
          : ['100% offline CPU MiniLM', 'Hybrid vector + FTS5 search', 'IRC:SP:84 & SP:23 registry'],
      },
      engineering: {
        id: 'engineering',
        step: 'Agent 4',
        shortName: 'Engineering Cross-Checks',
        fullName: 'Agent 4: Deterministic Engineering & IRC Compliance Agent',
        currentFileLabel: resolveFileLabel('engineering', sEng),
        role: 'Executes pure-Python/SQL cross-document checks: Cost RECAP (HAM/EPC) vs Draft DPR vs PATSC PPT, Major/Minor Bridge & Culvert counts, Pavement BC/DBM/WMM layers, KMZ vs DPR corridor lengths, and verified IRC curve/TCS rules.',
        tools: 'EngineeringValidation, GISValidation, nh753b_hygiene comparators',
        reads: 'Normalized DuckDB tables (strict Existing vs Design chainage guard)',
        writes: 'Deterministic comparison_results & rule findings',
        state: sEng,
        accentBorder: 'border-amber-300',
        accentHeaderBg: 'bg-amber-50/70',
        accentBadge: 'bg-amber-700 text-white',
        glowClasses: 'border-amber-500 ring-2 ring-amber-400/85 shadow-[0_0_24px_rgba(245,158,11,0.45)] bg-amber-50/40',
        icon: <Cpu className="w-4 h-4 text-amber-700" aria-hidden="true" />,
        metrics: isLive
          ? [
              `Comparisons match/diff: ${comparisons.match ?? 0} / ${comparisons.difference ?? 0}`,
              `Curve rows checked: ${counts.curve_rows_persisted ?? 0}`,
              `Not evaluated (guarded): ${comparisons.not_evaluated ?? 0}`,
            ]
          : ['Zero LLM arithmetic', 'Chainage basis separation', 'Cross-document reconciliation'],
      },
      cad_vlm: {
        id: 'cad_vlm',
        step: 'Agent 5',
        shortName: 'CAD & Visual VLM',
        fullName: 'Agent 5: CAD CropBox Clipper & Qwen2.5-VL Visual Reader',
        currentFileLabel: resolveFileLabel('cad_vlm', sCad),
        role: 'Scans drawing/P&P PDFs with CropBox clipping (preventing off-sheet coordinate leaks), flags rotated/mirrored/raster sheets, generates anchored PNG crops, and runs bounded sequential Qwen2.5-VL 3B inspection.',
        tools: 'cad_vlm_extractor, EvidenceCropper, Local Ollama Qwen2.5-VL 3B',
        reads: 'Drawing/TCS/Plan & Profile PDFs (max_vlm_pages budget)',
        writes: 'evidence/*.png crops + Tier-2 Visual Verification findings',
        state: sCad,
        accentBorder: 'border-rose-300',
        accentHeaderBg: 'bg-rose-50/70',
        accentBadge: 'bg-rose-700 text-white',
        glowClasses: 'border-rose-500 ring-2 ring-rose-400/85 shadow-[0_0_26px_rgba(244,63,94,0.5)] bg-rose-50/50',
        icon: <Eye className="w-4 h-4 text-rose-700" aria-hidden="true" />,
        metrics: isLive
          ? [
              `CAD pages scanned: ${counts.cad_pages_scanned ?? 0} | Flagged: ${counts.cad_flagged_pages ?? 0}`,
              `VLM processed / deferred: ${counts.vlm_pages_processed ?? 0} / ${counts.vlm_pages_deferred ?? 0}`,
              `CAD sheets deferred: ${counts.cad_deferred_pages ?? 0}`,
            ]
          : ['CropBox off-sheet clipping', 'Local Qwen2.5-VL 3B', '1-model VRAM swap safety'],
      },
      guard: {
        id: 'guard',
        step: 'Agent 6',
        shortName: 'Evidence Validation Guard',
        fullName: 'Agent 6: Anti-Hallucination & Evidence Validation Guard',
        currentFileLabel: resolveFileLabel('guard', sGuard),
        role: 'Validates 100% of candidate discrepancies before officer display: enforces verified Source A / Source B locators (file + page/sheet/cell/slide), checks path hashes, assigns 4 NHAI severities, and blocks auto-approval.',
        tools: 'FindingsGenerator, OperationalRepository.save_finding, Source validator',
        reads: 'Candidate comparisons, hygiene outputs & visual findings',
        writes: 'Validated findings + finding_sources + Tier-3 checklist',
        state: sGuard,
        accentBorder: 'border-red-300',
        accentHeaderBg: 'bg-red-50/70',
        accentBadge: 'bg-red-700 text-white',
        glowClasses: 'border-red-500 ring-2 ring-red-400/85 shadow-[0_0_24px_rgba(239,68,68,0.45)] bg-red-50/40',
        icon: <ShieldCheck className="w-4 h-4 text-red-700" aria-hidden="true" />,
        metrics: isLive
          ? [
              `Persisted findings: ${findingsCount || (counts.hygiene_findings_created ?? 0)}`,
              `Tier-3 judgement items: ${judgementCount || counts.judgement_items_seeded || 6}`,
              `Comparisons converted: ${comparisons.difference ?? 0}`,
            ]
          : ['Strict source_a/source_b check', '4 NHAI severities only', 'No automatic engineering sign-off'],
      },
      workbench: {
        id: 'workbench',
        step: 'Agent 7',
        shortName: 'HITL Workbench & AI Chat',
        fullName: 'Agent 7: Officer Review Workbench, Exports & Bilingual Chatbot',
        currentFileLabel: resolveFileLabel('workbench', sWork),
        role: 'Presents grouped failures & visual crops for Confirm / Decline / Needs Info / Digit-Edit revalidation, supports bulk Excel sheet actions & R1->R2 diffs, exports PDF/JSON memos, and grounds Qwen 2.5 7B in run findings + IRC PDFs.',
        tools: 'DprReviewWorkbench, DPRChatbotService (Qwen 2.5 7B), ReportLab PDF Export',
        reads: 'Validated findings, diagnostics, indexed IRC/MoRTH FTS5 chunks',
        writes: 'officer_decisions, revalidation_queue, chat_messages, advisory PDF/JSON',
        state: sWork,
        accentBorder: 'border-slate-300',
        accentHeaderBg: 'bg-slate-100',
        accentBadge: 'bg-primary text-white',
        glowClasses: 'border-primary ring-2 ring-sky-400/80 shadow-[0_0_24px_rgba(14,165,233,0.4)] bg-sky-50/30',
        icon: <Bot className="w-4 h-4 text-primary" aria-hidden="true" />,
        metrics: isLive
          ? [
              `Decisions saved: ${reviewedCount}/${findingsCount}`,
              `Exports: Advisory PDF + JSON`,
              `Chat AI: Local Qwen 2.5 7B + WAL fallback`,
            ]
          : ['Human-in-the-Loop final gate', 'Inline finding & PDF citations', 'Grouped diagnostics & R1->R2 diff'],
      },
    };
  }, [
    isLive,
    pStage,
    filesDone,
    filesTotal,
    filesCount,
    pipelineStatus,
    counts,
    comparisons,
    findingsCount,
    judgementCount,
    reviewedCount,
    isFinished,
    isRunning,
    activeAgentId,
    agentFiles,
    backendCurrentFile,
    files,
    cleanFileNames,
  ]);

  const specialistIds: AgentNodeDef['id'][] = ['intake', 'extraction', 'semantic', 'engineering', 'cad_vlm'];
  const selectedAgent = selectedId ? agents[selectedId] : null;

  function renderNodeCard(ag: AgentNodeDef, compact = false) {
    const isActive = ag.state === 'active';
    const isSelected = selectedId === ag.id;
    const pill = statusPill(ag.state);
    const cardBorder = isActive
      ? ag.glowClasses
      : isSelected
        ? 'border-primary ring-2 ring-primary/30 bg-white shadow-md'
        : `${ag.accentBorder} bg-white hover:border-primary/60 hover:shadow-sm`;

    return (
      <button
        key={ag.id}
        type="button"
        onClick={() => setSelectedId((prev) => (prev === ag.id ? null : ag.id))}
        aria-pressed={isSelected}
        className={`w-full text-left rounded-md border-2 transition-all duration-300 cursor-pointer overflow-hidden focus:outline-none focus-visible:ring-2 focus-visible:ring-primary ${cardBorder}`}
      >
        <div className={`px-3 py-2 flex items-center justify-between gap-2 border-b border-outline-variant/60 ${ag.accentHeaderBg}`}>
          <div className="flex items-center gap-1.5 min-w-0">
            <span className={`px-1.5 py-0.5 rounded-sm text-[10px] font-bold shrink-0 ${ag.accentBadge}`}>
              {ag.step}
            </span>
            <span className="shrink-0">{ag.icon}</span>
            <span className="text-[12.5px] font-bold text-primary truncate">{ag.shortName}</span>
          </div>
          <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-sm border text-[10px] font-semibold shrink-0 ${pill.cls}`}>
            {pill.icon}
            <span>{pill.label}</span>
          </span>
        </div>

        <div className={`px-3 ${compact ? 'py-2.5' : 'py-3'} space-y-1.5`}>
          <div className="flex items-center gap-1.5 text-[11px] text-on-surface-variant">
            {isActive ? (
              <span className="w-2 h-2 rounded-full bg-sky-500 animate-ping shrink-0" aria-hidden="true" />
            ) : (
              <span
                className={`w-2 h-2 rounded-full shrink-0 ${
                  ag.state === 'done' ? 'bg-emerald-500' : ag.state === 'warning' ? 'bg-amber-500' : 'bg-slate-300'
                }`}
                aria-hidden="true"
              />
            )}
            <span className="font-semibold text-primary shrink-0">File:</span>
            <span className="truncate font-medium text-on-surface" title={ag.currentFileLabel}>
              {ag.currentFileLabel}
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] text-on-surface-variant/80">
            <span>{isSelected ? 'Details open below' : 'Click for full details'}</span>
            <ChevronRight className={`w-3 h-3 transition-transform ${isSelected ? 'rotate-90 text-primary' : ''}`} aria-hidden="true" />
          </div>
        </div>
      </button>
    );
  }

  const fanColor = (id: AgentNodeDef['id']) => {
    const st = agents[id].state;
    if (st === 'active') return '#0284c7';
    if (st === 'done') return '#059669';
    if (st === 'warning') return '#d97706';
    return '#94a3b8';
  };

  return (
    <div className="space-y-4">
      <div className="bg-surface border border-outline-variant rounded-md p-4 sm:p-5 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-1">
          <div className="flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-secondary" aria-hidden="true" />
            <h3 className="text-[14px] font-semibold text-primary">
              Real-Time Connected Multi-Agent Execution Graph
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            {timing && timing.isRunning && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm bg-sky-50 border border-sky-200 text-sky-900 font-semibold">
                <Clock className="w-3.5 h-3.5 text-sky-700" aria-hidden="true" />
                <span>
                  Approx. time left: <strong>{timing.remainingLabel}</strong> (Elapsed: {timing.elapsedLabel} • {timing.progressPct}%)
                </span>
              </span>
            )}
            {timing && timing.isFinished && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm bg-emerald-50 border border-emerald-200 text-emerald-800 font-semibold">
                <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Total runtime: {timing.elapsedLabel}</span>
              </span>
            )}
            {isRunning && activeAgentId ? (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm bg-sky-600 text-white font-semibold shadow-sm animate-pulse">
                <Loader2 className="w-3 h-3 animate-spin" aria-hidden="true" />
                <span>
                  Active: {agents[activeAgentId].step} ({agents[activeAgentId].shortName})
                </span>
              </span>
            ) : (
              <span className="px-2.5 py-1 rounded-sm bg-surface-container-low border border-outline-variant text-on-surface-variant font-medium">
                {isFinished
                  ? 'Execution Complete — Click any agent for metrics'
                  : 'Click any agent node to inspect inputs, outputs & live counters'}
              </span>
            )}
          </div>
        </div>

        {timing && timing.isRunning && (
          <div className="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden" aria-label={`Pipeline progress ${timing.progressPct}%`}>
            <div
              className="h-full bg-sky-600 transition-all duration-500"
              style={{ width: `${timing.progressPct}%` }}
            />
          </div>
        )}

        {/* Tier 1: Orchestrator Node (Centered Top) */}
        <div className="max-w-md mx-auto">
          {renderNodeCard(agents.orchestrator, true)}
        </div>

        {/* Connected Fan-Out Arrows: Agent 0 -> Specialist Agents 1..5 */}
        <div className="hidden lg:block w-full h-10 -my-1" aria-hidden="true">
          <svg viewBox="0 0 1000 50" preserveAspectRatio="none" className="w-full h-full overflow-visible">
            <defs>
              <marker id="arrow-muted" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                <path d="M 0 1 L 8 5 L 0 9 z" fill="#94a3b8" />
              </marker>
              <marker id="arrow-active" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                <path d="M 0 1 L 8 5 L 0 9 z" fill="#0284c7" />
              </marker>
              <marker id="arrow-done" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                <path d="M 0 1 L 8 5 L 0 9 z" fill="#059669" />
              </marker>
            </defs>
            <line x1="500" y1="0" x2="500" y2="20" stroke={isRunning || isFinished ? '#0284c7' : '#94a3b8'} strokeWidth="2.5" />
            <line x1="100" y1="20" x2="900" y2="20" stroke={isRunning || isFinished ? '#0284c7' : '#94a3b8'} strokeWidth="2" />
            {[100, 300, 500, 700, 900].map((x, idx) => {
              const sid = specialistIds[idx];
              const st = agents[sid].state;
              const col = fanColor(sid);
              const marker = st === 'active' ? 'url(#arrow-active)' : st === 'done' ? 'url(#arrow-done)' : 'url(#arrow-muted)';
              return (
                <line
                  key={sid}
                  x1={x}
                  y1="20"
                  x2={x}
                  y2="46"
                  stroke={col}
                  strokeWidth={st === 'active' ? '3' : '2'}
                  markerEnd={marker}
                />
              );
            })}
          </svg>
        </div>
        <div className="flex lg:hidden justify-center py-1" aria-hidden="true">
          <div className="w-0.5 h-5 bg-outline-variant" />
        </div>

        {/* Tier 2: 5 Connected Specialist Agents */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {specialistIds.map((id) => renderNodeCard(agents[id]))}
        </div>

        {/* Connected Fan-In Arrows: Specialists -> Evidence Validation Guard & HITL Workbench */}
        <div className="hidden lg:block w-full h-10 -my-1" aria-hidden="true">
          <svg viewBox="0 0 1000 50" preserveAspectRatio="none" className="w-full h-full overflow-visible">
            <defs>
              <marker id="arrow-muted-2" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                <path d="M 0 1 L 8 5 L 0 9 z" fill="#94a3b8" />
              </marker>
              <marker id="arrow-active-2" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                <path d="M 0 1 L 8 5 L 0 9 z" fill="#0284c7" />
              </marker>
              <marker id="arrow-done-2" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                <path d="M 0 1 L 8 5 L 0 9 z" fill="#059669" />
              </marker>
            </defs>
            {[100, 300, 500, 700, 900].map((x, idx) => {
              const sid = specialistIds[idx];
              const col = fanColor(sid);
              return <line key={sid} x1={x} y1="0" x2={x} y2="22" stroke={col} strokeWidth="2" />;
            })}
            <line x1="100" y1="22" x2="900" y2="22" stroke={fanColor('guard')} strokeWidth="2" />
            <line
              x1="250"
              y1="22"
              x2="250"
              y2="46"
              stroke={fanColor('guard')}
              strokeWidth={agents.guard.state === 'active' ? '3' : '2'}
              markerEnd={
                agents.guard.state === 'active'
                  ? 'url(#arrow-active-2)'
                  : agents.guard.state === 'done'
                    ? 'url(#arrow-done-2)'
                    : 'url(#arrow-muted-2)'
              }
            />
          </svg>
        </div>
        <div className="flex lg:hidden justify-center py-1" aria-hidden="true">
          <div className="w-0.5 h-5 bg-outline-variant" />
        </div>

        {/* Tier 3: Evidence Validation Guard -> HITL Workbench & Report Synthesizer */}
        <div className="grid grid-cols-1 lg:grid-cols-11 gap-3 items-center">
          <div className="lg:col-span-5">{renderNodeCard(agents.guard)}</div>
          <div className="hidden lg:flex lg:col-span-1 items-center justify-center" aria-hidden="true">
            <svg viewBox="0 0 80 24" className="w-full h-6 overflow-visible">
              <defs>
                <marker id="arrow-muted-3" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                  <path d="M 0 1 L 8 5 L 0 9 z" fill="#94a3b8" />
                </marker>
                <marker id="arrow-active-3" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                  <path d="M 0 1 L 8 5 L 0 9 z" fill="#0284c7" />
                </marker>
                <marker id="arrow-done-3" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto">
                  <path d="M 0 1 L 8 5 L 0 9 z" fill="#059669" />
                </marker>
              </defs>
              <line
                x1="2"
                y1="12"
                x2="72"
                y2="12"
                stroke={fanColor('workbench')}
                strokeWidth={agents.workbench.state === 'active' ? '3' : '2.5'}
                markerEnd={
                  agents.workbench.state === 'active'
                    ? 'url(#arrow-active-3)'
                    : agents.workbench.state === 'done'
                      ? 'url(#arrow-done-3)'
                      : 'url(#arrow-muted-3)'
                }
              />
            </svg>
          </div>
          <div className="lg:col-span-5">{renderNodeCard(agents.workbench)}</div>
        </div>
      </div>

      {/* Expandable Full Agent Details Drawer (Shown ONLY when an agent node is clicked) */}
      {selectedAgent && (
        <div className="bg-white border-2 border-primary/40 rounded-md p-4 sm:p-5 shadow-sm space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-outline-variant pb-3">
            <div className="flex items-center gap-2.5">
              <span className={`px-2 py-0.5 rounded-sm text-[11px] font-bold ${selectedAgent.accentBadge}`}>
                {selectedAgent.step}
              </span>
              {selectedAgent.icon}
              <div>
                <h4 className="text-[15px] font-bold text-primary">{selectedAgent.fullName}</h4>
                <div className="text-[12px] text-on-surface-variant">
                  Current / Accessed File:{' '}
                  <strong className="text-primary">{selectedAgent.currentFileLabel}</strong>
                </div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {(() => {
                const p = statusPill(selectedAgent.state);
                return (
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-sm border text-[11px] font-semibold ${p.cls}`}>
                    {p.icon}
                    <span>{p.label}</span>
                  </span>
                );
              })()}
              <button
                type="button"
                onClick={() => setSelectedId(null)}
                aria-label="Close agent details"
                className="p-1 rounded-sm border border-outline-variant text-on-surface-variant hover:text-primary hover:bg-surface-container-low cursor-pointer"
              >
                <X className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>
          </div>

          <p className="text-[13px] text-on-surface leading-relaxed">{selectedAgent.role}</p>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-[12px] bg-surface-container-low border border-outline-variant rounded p-3">
            <div>
              <span className="font-semibold text-primary block mb-0.5">Tools / Local Models</span>
              <span className="text-on-surface-variant">{selectedAgent.tools}</span>
            </div>
            <div>
              <span className="font-semibold text-primary block mb-0.5">Reads</span>
              <span className="text-on-surface-variant">{selectedAgent.reads}</span>
            </div>
            <div>
              <span className="font-semibold text-primary block mb-0.5">Writes</span>
              <span className="text-on-surface-variant">{selectedAgent.writes}</span>
            </div>
          </div>

          <div className="flex flex-wrap gap-2 pt-1">
            {selectedAgent.metrics.map((m) => (
              <span
                key={m}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm bg-white border border-outline-variant text-[11.5px] font-semibold text-primary"
              >
                <Scale className="w-3 h-3 text-secondary" aria-hidden="true" />
                <span>{m}</span>
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

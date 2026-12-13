import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  Download,
  ExternalLink,
  Eye,
  FileText,
  FolderOpen,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  Route as RoadIcon,
  Scale,
  Search,
  Upload,
} from 'lucide-react';
import {
  Api,
  runPath,
  type AuthUser,
  type CompletenessItem,
  type DprFile,
  type Finding,
  type Job,
  type JudgementItem,
  type OllamaStatusResponse,
  type RevisionDiffResponse,
  type Row,
  type RulebookResponse,
  type Run,
  type RunSummary,
} from '../api';
import { AgentWorkflowFlowView } from './AgentWorkflowFlowView';
import { FindingEvidencePanel } from './FindingEvidencePanel';
import { FloatingChatbot } from './FloatingChatbot';
import { RunDiagnosticsView } from './RunDiagnosticsView';
import { StandardsLibraryView } from './StandardsLibraryView';
import {
  cleanDisplayText,
  deduplicateSourceLocation,
  estimatePipelineTiming,
  formatRuleMethod,
  formatShortFindingRef,
  humanizeEnum,
} from '../utils/formatters';

interface DprReviewWorkbenchProps {
  api: Api;
  user: AuthUser | null;
  onBackToHome: () => void;
  onGoToPreviousReviews?: () => void;
  onSignOut: () => void;
  initialRunId?: string;
  initialMode?: 'setup' | 'review' | 'rules' | 'agents';
  initialReviewSubTab?: 'diagnostics' | 'pending' | 'confirmed' | 'declined' | 'judgement';
  initialStep?: StepId;
  initialProjectName?: string;
  initialPackageMode?: 'Unknown' | 'HAM' | 'EPC';
  initialRevisionLabel?: string;
  initialParentRunId?: string | null;
}

type StepId = 1 | 2 | 3 | 4 | 5;

const STEPS: Array<{ id: StepId; label: string; shortLabel: string }> = [
  { id: 1, label: '1. Rulebooks', shortLabel: 'Rulebooks' },
  { id: 2, label: '2. Upload DPR / ZIP', shortLabel: 'Upload' },
  { id: 3, label: '3. Inventory & TOC', shortLabel: 'Inventory' },
  { id: 4, label: '4. Run Validations', shortLabel: 'Validate' },
  { id: 5, label: '5. Findings & Export', shortLabel: 'Findings' },
];

function formatBytes(bytes?: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatFileStatus(status?: string): { label: string; cls: string } {
  const s = (status || 'queued').toLowerCase();
  if (s === 'processed') {
    return {
      label: 'Processed (Verified)',
      cls: 'bg-success-container text-on-success-container border-success/30',
    };
  }
  if (s === 'uncertain') {
    return {
      label: 'Extracted — Review Required',
      cls: 'bg-secondary-container text-on-secondary-container border-secondary/30',
    };
  }
  if (s === 'failed' || s === 'protected' || s === 'error') {
    return {
      label: s === 'protected' ? 'Protected (Locked)' : 'Failed',
      cls: 'bg-error-container text-error border-error/30',
    };
  }
  return {
    label: status || 'Queued',
    cls: 'bg-surface-container-low text-on-surface-variant border-outline-variant',
  };
}

function summarizeFileMetrics(summary?: Record<string, unknown>): string[] {
  if (!summary) return [];
  const tags: string[] = [];
  const add = (key: string, label: string) => {
    const val = summary[key];
    if (typeof val === 'number' && val > 0) tags.push(`${val.toLocaleString()} ${label}`);
  };
  add('pages', 'pages');
  add('sheets', 'sheets');
  add('slides', 'slides');
  add('schedule_candidates', 'schedule rows');
  add('tcs_candidates', 'TCS rows');
  add('boq_candidates', 'BOQ rows');
  add('cached_errors', 'cached Excel errors');
  add('line_candidates', 'KMZ segments');
  return tags;
}

const SEVERITY_ORDER: Record<string, number> = { critical: 0, major: 1, minor: 2, advisory: 3 };

function severityBadgeClass(severity?: string): string {
  const s = (severity || '').toLowerCase();
  if (s === 'critical') return 'bg-error-container text-error border-error/30';
  if (s === 'major') return 'bg-warning-container text-warning border-warning/30';
  if (s === 'minor') return 'bg-surface-container-high text-primary border-outline-variant';
  return 'bg-surface-container-low text-on-surface-variant border-outline-variant';
}

const EXCEL_ERR_TOKEN_RE = /#(?:REF!|N\/A|DIV\/0!|VALUE!|NAME\?|NUM!|NULL!|SPILL!|CALC!)/;

function isCachedExcelFinding(f: Finding): boolean {
  const method = String(f.rule_or_method || '');
  const title = String(f.title || '');
  return method.includes('cost_cached_error_v1') || title.startsWith('Cached spreadsheet error');
}

function isRepetitiveBulkRuleFinding(f: Finding): boolean {
  if (isCachedExcelFinding(f)) return false;
  const method = String(f.rule_or_method || '').toLowerCase();
  return method === 'nh753b_chainage_basis_guard_v1' || method.startsWith('comparison:cmp-');
}

interface BulkRuleGroup {
  key: string;
  groupKind: string;
  label: string;
  clause?: string;
  items: Finding[];
  sampleSummary: string;
}

function extractExcelErrorToken(f: Finding): string {
  const src0 = Array.isArray(f.sources) && f.sources.length > 0 ? f.sources[0] : undefined;
  const candidates = [src0?.extracted_value, f.title, f.description];
  for (const c of candidates) {
    if (c == null) continue;
    const m = EXCEL_ERR_TOKEN_RE.exec(String(c));
    if (m) return m[0];
  }
  return 'formula error';
}

interface ExcelErrorGroup {
  key: string;
  workbook: string;
  sheet: string;
  token: string;
  items: Finding[];
  samples: string[];
  pendingCount: number;
}

export const DprReviewWorkbench: React.FC<DprReviewWorkbenchProps> = ({
  api,
  user,
  onBackToHome,
  onGoToPreviousReviews,
  onSignOut,
  initialRunId = '',
  initialMode,
  initialReviewSubTab = 'pending',
  initialStep = 1,
  initialProjectName = '',
  initialPackageMode = 'Unknown',
  initialRevisionLabel = 'R1',
  initialParentRunId = null,
}) => {
  const [workspaceMode, setWorkspaceMode] = useState<'setup' | 'review' | 'rules' | 'agents'>(
    initialMode || (initialRunId ? 'review' : 'setup')
  );
  const [reviewSubTab, setReviewSubTab] = useState<
    'diagnostics' | 'pending' | 'confirmed' | 'declined' | 'judgement'
  >(initialReviewSubTab);
  const [step, setStep] = useState<StepId>(initialStep);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Run management
  const [runs, setRuns] = useState<Run[]>([]);
  const [activeRunId, setActiveRunId] = useState(initialRunId);
  const [newProjectName, setNewProjectName] = useState(initialProjectName);
  const [newPackageMode, setNewPackageMode] = useState<'Unknown' | 'HAM' | 'EPC'>(initialPackageMode);
  const [newRevisionLabel, setNewRevisionLabel] = useState(initialRevisionLabel);
  const [newParentRunId, setNewParentRunId] = useState<string | null>(initialParentRunId);

  // Step 1: Rulebooks
  const [rulebook, setRulebook] = useState<RulebookResponse | null>(null);
  const [selectedStandardIds, setSelectedStandardIds] = useState<string[]>([
    'IRC-SP-84-2019',
    'NHAI-SCHEDULES',
  ]);
  const [rulebookSkipped, setRulebookSkipped] = useState(false);
  const [savedRequirements, setSavedRequirements] = useState<Row[]>([]);
  const [stdFile, setStdFile] = useState<File | null>(null);
  const [stdBody, setStdBody] = useState<'IRC' | 'MoRTH' | 'NHAI' | 'Other'>('IRC');
  const [stdTitle, setStdTitle] = useState('');
  const [stdEdition, setStdEdition] = useState('');

  // Step 2: Uploads
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [uploadReport, setUploadReport] = useState<string>('');
  const [uploadQueue, setUploadQueue] = useState<
    Array<{
      name: string;
      size: number;
      status: 'queued' | 'uploading' | 'processing' | 'done' | 'error';
      percent: number;
      loaded: number;
      detail?: string;
    }>
  >([]);

  // Step 3: Inventory, TOC, Missing/Unreadable
  const [files, setFiles] = useState<DprFile[]>([]);
  const [completeness, setCompleteness] = useState<CompletenessItem[]>([]);
  const [summary, setSummary] = useState<RunSummary | null>(null);
  const [extractedSections, setExtractedSections] = useState<Row[]>([]);
  const [extractOutputs, setExtractOutputs] = useState<Record<string, Row>>({});

  // Step 4: Validation Pipeline
  const [selectedFileIds, setSelectedFileIds] = useState<string[]>([]);
  const [auditProfile, setAuditProfile] = useState<'full_dpr' | 'standard'>('full_dpr');
  const [cadDepth, setCadDepth] = useState<'standard' | 'exhaustive'>('standard');
  const [optOcr, setOptOcr] = useState(true);
  const [optSemantic, setOptSemantic] = useState(true);
  const [optHygiene, setOptHygiene] = useState(true);
  const [optCadVlm, setOptCadVlm] = useState(false);
  const [optSeedRules, setOptSeedRules] = useState(true);
  const [job, setJob] = useState<Job | null>(null);
  const [pipelineStatus, setPipelineStatus] = useState<Row | null>(null);

  // Step 5 / Officer Review Workspace
  const [findings, setFindings] = useState<Finding[]>([]);
  const [comparisons, setComparisons] = useState<Row[]>([]);
  const [judgementItems, setJudgementItems] = useState<JudgementItem[]>([]);
  const [revisionDiff, setRevisionDiff] = useState<RevisionDiffResponse | null>(null);
  const [ollamaStatus, setOllamaStatus] = useState<OllamaStatusResponse | null>(null);
  const [judgementNote, setJudgementNote] = useState('');
  const [severityFilter, setSeverityFilter] = useState<string>('all');
  const [tierFilter, setTierFilter] = useState<'all' | 'tier_1' | 'tier_2'>('all');
  const [findingQuery, setFindingQuery] = useState('');
  const [groupExcelErrors, setGroupExcelErrors] = useState<boolean>(true);
  const [groupRepetitiveRules, setGroupRepetitiveRules] = useState<boolean>(true);
  const [expandedExcelGroups, setExpandedExcelGroups] = useState<Record<string, boolean>>({});
  const [expandedRuleGroups, setExpandedRuleGroups] = useState<Record<string, boolean>>({});
  const [evidenceOpenIds, setEvidenceOpenIds] = useState<Record<string, boolean>>({});
  const [visibleCount, setVisibleCount] = useState<number>(50);
  const [decisionComment, setDecisionComment] = useState('');

  const displayName = user ? user.full_name?.trim() || user.email.split('@')[0] : 'Officer';

  const runAction = async (fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Request failed');
    } finally {
      setBusy(false);
    }
  };

  // Load initial runs & rulebook catalog
  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.runs(),
      api.rulebook(),
      api.ollamaStatus().catch(() => null),
    ])
      .then(([runList, rb, ol]) => {
        if (cancelled) return;
        setRuns(runList);
        setRulebook(rb);
        setOllamaStatus(ol);
        if (initialRunId) {
          void refreshRunData(initialRunId);
        }
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : 'Failed to load initial workbench data');
      });
    return () => {
      cancelled = true;
    };
  }, [api]);

  async function refreshRunData(runId: string) {
    if (!runId) return;
    const [fileList, compList, sum, reqs, findList, compRows, judgList, rDiff] = await Promise.all([
      api.files(runId),
      api.completeness(runId).catch(() => [] as CompletenessItem[]),
      api.summary(runId).catch(() => null),
      api.requirements(runId).catch(() => [] as Row[]),
      api.findings(runId).catch(() => [] as Finding[]),
      api.comparisons(runId).catch(() => [] as Row[]),
      api.judgement(runId).catch(() => [] as JudgementItem[]),
      api.revisionDiff(runId).catch(() => null),
    ]);
    setFiles(fileList);
    setSelectedFileIds(fileList.map((f) => f.file_id));
    setCompleteness(compList);
    setSummary(sum);
    setSavedRequirements(reqs);
    setFindings(findList);
    setComparisons(compRows);
    setJudgementItems(judgList);
    setRevisionDiff(rDiff);
    try {
      const secs = await api.analytical(runId, 'extracted_sections');
      setExtractedSections(secs);
    } catch {
      setExtractedSections([]);
    }
    try {
      const pStatus = await api.pipelineStatus(runId);
      setPipelineStatus(pStatus);
    } catch {
      setPipelineStatus(null);
    }
  }

  async function selectRun(
    runId: string,
    targetMode?: 'setup' | 'review' | 'rules' | 'agents',
    targetSubTab?: 'diagnostics' | 'pending' | 'confirmed' | 'declined' | 'judgement'
  ) {
    setActiveRunId(runId);
    setJob(null);
    setUploadReport('');
    setExtractOutputs({});
    if (targetMode) setWorkspaceMode(targetMode);
    if (targetSubTab) setReviewSubTab(targetSubTab);
    if (!runId) {
      setFiles([]);
      setCompleteness([]);
      setSummary(null);
      setFindings([]);
      setComparisons([]);
      setJudgementItems([]);
      setRevisionDiff(null);
      return;
    }
    await runAction(async () => {
      await refreshRunData(runId);
    });
  }

  async function ensureRun(): Promise<string> {
    if (activeRunId) return activeRunId;
    const name = newProjectName.trim();
    if (!name) {
      throw new Error('Enter a Project Name to create a DPR review run, or select an existing run above.');
    }
    const created = await api.create(name, newPackageMode, newRevisionLabel, newParentRunId);
    const updatedRuns = await api.runs();
    setRuns(updatedRuns);
    setActiveRunId(created.run_id);
    setNewProjectName('');
    setNewRevisionLabel('R1');
    setNewParentRunId(null);
    return created.run_id;
  }

  // Poll active pipeline job OR any run left in 'processing' status (even after page reload)
  useEffect(() => {
    const statusProcessing = String(pipelineStatus?.status || '').toLowerCase() === 'processing';
    const jobActive = Boolean(job && ['queued', 'running'].includes(job.status));
    if (!activeRunId || (!jobActive && !statusProcessing)) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      Promise.all([
        jobActive && job ? api.job(activeRunId, job.job_id).catch(() => null) : Promise.resolve(null),
        api.pipelineStatus(activeRunId).catch(() => null),
      ])
        .then(async ([updatedJob, pStatus]) => {
          if (cancelled) return;
          if (updatedJob) setJob(updatedJob);
          if (pStatus) setPipelineStatus(pStatus);
          const nowStopped =
            (updatedJob && !['queued', 'running'].includes(updatedJob.status)) ||
            (pStatus && String(pStatus.status || '').toLowerCase() !== 'processing');
          if (nowStopped) {
            await refreshRunData(activeRunId);
          }
        })
        .catch(() => {
          if (!cancelled) setError('Pipeline polling interrupted. Click Refresh Status to check.');
        });
    }, 2000);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [api, activeRunId, job, pipelineStatus]);

  const unreadableFiles = useMemo(
    () =>
      files.filter((f) =>
        ['failed', 'protected', 'error'].includes(String(f.ingestion_status || '').toLowerCase())
      ),
    [files]
  );

  const uncertainFiles = useMemo(
    () =>
      files.filter((f) => String(f.ingestion_status || '').toLowerCase() === 'uncertain'),
    [files]
  );

  const pipelineFileSummaryById = useMemo(() => {
    const map: Record<string, Record<string, unknown>> = {};
    const pFiles = Array.isArray(pipelineStatus?.files) ? (pipelineStatus.files as Row[]) : [];
    for (const pf of pFiles) {
      if (typeof pf.file_id === 'string' && pf.summary && typeof pf.summary === 'object') {
        map[pf.file_id] = pf.summary as Record<string, unknown>;
      }
    }
    return map;
  }, [pipelineStatus]);

  const pipelineWarnings = useMemo(
    () => (Array.isArray(pipelineStatus?.warnings) ? (pipelineStatus.warnings as string[]) : []),
    [pipelineStatus]
  );

  const missingCompleteness = useMemo(
    () =>
      completeness.filter((c) =>
        ['missing', 'blank'].includes(String(c.effective_status || c.status || '').toLowerCase())
      ),
    [completeness]
  );

  const decisionBucketCounts = useMemo(() => {
    let pending = 0;
    let confirmed = 0;
    let declined = 0;
    for (const f of findings) {
      const st = String(f.review_status || 'pending').toLowerCase();
      if (st === 'confirmed' || st === 'edited') confirmed += 1;
      else if (st === 'dismissed') declined += 1;
      else pending += 1;
    }
    return { pending, confirmed, declined };
  }, [findings]);

  const bucketFilteredFindings = useMemo(() => {
    if (reviewSubTab === 'confirmed') {
      return findings.filter((f) => ['confirmed', 'edited'].includes(String(f.review_status || '').toLowerCase()));
    }
    if (reviewSubTab === 'declined') {
      return findings.filter((f) => String(f.review_status || '').toLowerCase() === 'dismissed');
    }
    if (reviewSubTab === 'pending') {
      return findings.filter((f) => !['confirmed', 'edited', 'dismissed'].includes(String(f.review_status || '').toLowerCase()));
    }
    return findings;
  }, [findings, reviewSubTab]);

  const filteredFindings = useMemo(() => {
    const q = findingQuery.trim().toLowerCase();
    const base = bucketFilteredFindings.filter((f) => {
      if (severityFilter !== 'all' && String(f.severity || '').toLowerCase() !== severityFilter) {
        return false;
      }
      if (tierFilter !== 'all' && String(f.tier || 'tier_1').toLowerCase() !== tierFilter) {
        return false;
      }
      if (q) {
        const hay = `${f.finding_id} ${f.title || ''} ${f.description || ''} ${f.code_clause_ref || ''} ${f.domain || ''} ${JSON.stringify(f.sources || [])}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    return [...base].sort(
      (a, b) =>
        (SEVERITY_ORDER[String(a.severity || 'advisory').toLowerCase()] ?? 9) -
        (SEVERITY_ORDER[String(b.severity || 'advisory').toLowerCase()] ?? 9)
    );
  }, [bucketFilteredFindings, severityFilter, tierFilter, findingQuery]);

  const totalCachedExcelCount = useMemo(
    () => bucketFilteredFindings.filter((f) => isCachedExcelFinding(f)).length,
    [bucketFilteredFindings]
  );

  const totalRepetitiveRuleCount = useMemo(
    () => bucketFilteredFindings.filter((f) => isRepetitiveBulkRuleFinding(f)).length,
    [bucketFilteredFindings]
  );

  const displayFindings = useMemo(() => {
    return filteredFindings.filter((f) => {
      if (groupExcelErrors && isCachedExcelFinding(f)) return false;
      if (groupRepetitiveRules && isRepetitiveBulkRuleFinding(f)) return false;
      return true;
    });
  }, [filteredFindings, groupExcelErrors, groupRepetitiveRules]);

  const bulkRuleGroups = useMemo(() => {
    if (!groupRepetitiveRules) return [] as BulkRuleGroup[];
    const items = filteredFindings.filter((f) => isRepetitiveBulkRuleFinding(f));
    const map = new Map<string, BulkRuleGroup>();
    for (const f of items) {
      const method = String(f.rule_or_method || '').toLowerCase();
      const isGuard = method === 'nh753b_chainage_basis_guard_v1';
      const clause = f.code_clause_ref ? String(f.code_clause_ref) : '';
      const val = cleanDisplayText(f.value_a ?? '');
      const key = isGuard ? 'chainage_basis_guard' : `rule::${clause}::${val}`;
      let grp = map.get(key);
      if (!grp) {
        grp = {
          key,
          groupKind: isGuard ? 'Cross-Basis Chainage Guard' : 'Registered IRC / MoRTH Rule Check',
          label: isGuard
            ? 'Blocked Cross-Basis Chainage Comparisons (Missing Appendix A-IV Mapping)'
            : `${clause || 'IRC / MoRTH Rule'} — Observed Value: ${val || '—'}`,
          clause: clause || undefined,
          items: [],
          sampleSummary: '',
        };
        map.set(key, grp);
      }
      grp.items.push(f);
    }
    for (const grp of map.values()) {
      const locs = Array.from(
        new Set(
          grp.items
            .flatMap((x) => (Array.isArray(x.sources) ? x.sources : []))
            .map((s) => cleanDisplayText(s.source_locator || ''))
            .filter(Boolean)
        )
      );
      grp.sampleSummary =
        locs.slice(0, 4).join(' | ') + (locs.length > 4 ? ` (+${locs.length - 4} more locations)` : '');
    }
    return Array.from(map.values()).sort((a, b) => b.items.length - a.items.length);
  }, [filteredFindings, groupRepetitiveRules]);

  const excelErrorGroups = useMemo(() => {
    if (!groupExcelErrors) return [] as ExcelErrorGroup[];
    const matchingCached = filteredFindings.filter((f) => isCachedExcelFinding(f));
    const map = new Map<string, ExcelErrorGroup>();
    for (const f of matchingCached) {
      const src0 = Array.isArray(f.sources) && f.sources.length > 0 ? f.sources[0] : undefined;
      const locClean = cleanDisplayText(src0?.source_locator || f.source_locator || '');
      let sheet = String(src0?.sheet_name || '').trim();
      let cell = String(src0?.cell_ref || '').trim();
      let workbook = locClean.includes(':') ? locClean.split(':', 1)[0].trim() : '';
      if (!sheet && locClean.includes('!')) {
        const afterColon = locClean.includes(':') ? locClean.split(':').slice(1).join(':').trim() : locClean;
        const bangIdx = afterColon.indexOf('!');
        if (bangIdx > 0) {
          sheet = afterColon.slice(0, bangIdx).trim();
          if (!cell) cell = afterColon.slice(bangIdx + 1).trim();
        }
      }
      sheet = sheet || 'Workbook Sheet';
      workbook = workbook || 'Submitted Workbook';
      const token = extractExcelErrorToken(f);
      const key = `${workbook}::${sheet}::${token}`;
      let grp = map.get(key);
      if (!grp) {
        grp = { key, workbook, sheet, token, items: [], samples: [], pendingCount: 0 };
        map.set(key, grp);
      }
      grp.items.push(f);
      if (String(f.review_status || 'pending') === 'pending') grp.pendingCount += 1;
      const sampleRef = cell ? `${sheet}!${cell}` : locClean;
      if (sampleRef && grp.samples.length < 10 && !grp.samples.includes(sampleRef)) {
        grp.samples.push(sampleRef);
      }
    }
    return Array.from(map.values()).sort((a, b) => b.items.length - a.items.length);
  }, [filteredFindings, groupExcelErrors]);

  const severityCounts = useMemo(() => {
    const counts: Record<string, number> = { critical: 0, major: 0, minor: 0, advisory: 0 };
    for (const f of bucketFilteredFindings) {
      const s = String(f.severity || 'advisory').toLowerCase();
      counts[s] = (counts[s] || 0) + 1;
    }
    return counts;
  }, [bucketFilteredFindings]);

  const tierCounts = useMemo(() => {
    let tier_1 = 0;
    let tier_2 = 0;
    for (const f of bucketFilteredFindings) {
      if (String(f.tier || 'tier_1').toLowerCase() === 'tier_2') tier_2 += 1;
      else tier_1 += 1;
    }
    return { tier_1, tier_2 };
  }, [bucketFilteredFindings]);

  async function handleSaveRulebooks() {
    await runAction(async () => {
      const runId = await ensureRun();
      const standards = rulebook?.standards || [];
      const chosen = standards.filter((s) => selectedStandardIds.includes(s.id));
      for (const std of chosen) {
        const yearMatch = std.edition.match(/\d{4}/);
        await api.addRequirement(runId, {
          requirement_id: std.id,
          standard_title: std.title,
          edition_year: yearMatch ? Number(yearMatch[0]) : null,
          clause_ref: std.domains.join(', '),
          rule_logic: { standard_id: std.id, body: std.body, mvp_support_status: std.mvp_support_status },
          applicability: 'applicable',
          verification_status: 'unverified',
          authoritative_source: `${std.body} (${std.edition})`,
        });
      }
      setRulebookSkipped(false);
      await refreshRunData(runId);
      setNotice(`Saved ${chosen.length} applicable rulebook(s) to run.`);
      setStep(2);
    });
  }

  async function handleIndexProjectStandard(e: React.FormEvent) {
    e.preventDefault();
    if (!stdFile || !stdTitle.trim() || !stdEdition.trim()) return;
    await runAction(async () => {
      await api.indexStandardPdf(stdFile, stdBody, stdTitle.trim(), stdEdition.trim());
      setStdFile(null);
      setStdTitle('');
      setStdEdition('');
      setNotice('Project-specific rulebook PDF indexed into local standards KB.');
    });
  }

  async function handleUploadFiles() {
    if (!pendingFiles.length) return;
    await runAction(async () => {
      const runId = await ensureRun();
      const initial = pendingFiles.map((f) => ({
        name: f.name,
        size: f.size,
        status: 'queued' as const,
        percent: 0,
        loaded: 0,
      }));
      setUploadQueue(initial);

      let totalRegistered = 0;
      for (let i = 0; i < pendingFiles.length; i++) {
        const file = pendingFiles[i];
        setUploadQueue((prev) =>
          prev.map((item, idx) => (idx === i ? { ...item, status: 'uploading', percent: 0 } : item))
        );
        try {
          const res = await api.uploadWithProgress(runId, file, (loaded, total) => {
            const pct = total > 0 ? Math.min(100, Math.round((loaded / total) * 100)) : 0;
            const nextStatus = pct >= 100 ? 'processing' : 'uploading';
            setUploadQueue((prev) =>
              prev.map((item, idx) =>
                idx === i ? { ...item, status: nextStatus, percent: pct, loaded } : item
              )
            );
          });
          const extracted = Array.isArray(res.extracted_files) ? res.extracted_files.length : 1;
          totalRegistered += extracted;
          setUploadQueue((prev) =>
            prev.map((item, idx) =>
              idx === i
                ? {
                    ...item,
                    status: 'done',
                    percent: 100,
                    loaded: file.size,
                    detail: res.is_archive
                      ? `Unpacked ${extracted} DPR file(s)`
                      : 'Registered',
                  }
                : item
            )
          );
        } catch (err) {
          const msg = err instanceof Error ? err.message : 'Upload failed';
          setUploadQueue((prev) =>
            prev.map((item, idx) => (idx === i ? { ...item, status: 'error', detail: msg } : item))
          );
          throw err;
        }
      }

      setPendingFiles([]);
      setUploadReport(`Uploaded & registered ${totalRegistered} DPR file(s).`);
      await refreshRunData(runId);
      setStep(3);
    });
  }

  async function handleExtractFile(fileId: string) {
    if (!activeRunId) return;
    await runAction(async () => {
      const res = await api.extractFile(activeRunId, fileId);
      setExtractOutputs((prev) => ({ ...prev, [fileId]: res }));
      await refreshRunData(activeRunId);
      setNotice('File extraction completed.');
    });
  }

  async function handleStartValidation() {
    if (!activeRunId) return;
    await runAction(async () => {
      const started = await api.startPipeline(activeRunId, {
        file_ids: selectedFileIds.length ? selectedFileIds : undefined,
        audit_profile: auditProfile,
        cad_depth: cadDepth,
        ocr: optOcr,
        semantic: optSemantic,
        hygiene: optHygiene,
        cad_vlm: optCadVlm,
        seed_curated_rules: optSeedRules,
      });
      setJob(started);
      setNotice(`Validation job ${started.job_id} queued.`);
    });
  }

  async function handleDecision(findingId: string, decision: 'confirm' | 'dismiss' | 'needs_info') {
    if (!activeRunId) return;
    await runAction(async () => {
      await api.decide(activeRunId, findingId, decision, decisionComment.trim());
      setDecisionComment('');
      await refreshRunData(activeRunId);
      setNotice(
        decision === 'dismiss'
          ? 'Finding moved to Declined.'
          : decision === 'confirm'
            ? 'Finding confirmed.'
            : 'Marked as Needs Info.'
      );
    });
  }

  async function handleJudgementDecision(
    itemId: string,
    decision: 'reviewed' | 'needs_info' | 'clarification_required' | 'not_applicable'
  ) {
    if (!activeRunId) return;
    await runAction(async () => {
      await api.decideJudgement(activeRunId, itemId, decision, judgementNote.trim());
      setJudgementNote('');
      await refreshRunData(activeRunId);
      setNotice(`Updated Tier-3 judgement item ${itemId}.`);
    });
  }

  async function handleBulkDecision(
    findingIds: string[],
    decision: 'confirm' | 'dismiss',
    sheetLabel: string
  ) {
    if (!activeRunId || !findingIds.length) return;
    await runAction(async () => {
      const res = await api.bulkDecide(
        activeRunId,
        findingIds,
        decision,
        decisionComment.trim() || `Bulk ${decision === 'dismiss' ? 'declined' : 'confirmed'} for Excel sheet ${sheetLabel}`
      );
      await refreshRunData(activeRunId);
      setNotice(
        `${decision === 'dismiss' ? 'Declined' : 'Confirmed'} ${res.updated_count} cell finding(s) in sheet "${sheetLabel}".`
      );
    });
  }

  function jumpToFinding(findingId: string) {
    const found = findings.find((f) => f.finding_id === findingId);
    setWorkspaceMode('review');
    if (found) {
      const st = String(found.review_status || 'pending').toLowerCase();
      if (st === 'confirmed' || st === 'edited') setReviewSubTab('confirmed');
      else if (st === 'dismissed') setReviewSubTab('declined');
      else setReviewSubTab('pending');
      if (isCachedExcelFinding(found)) setGroupExcelErrors(false);
      if (isRepetitiveBulkRuleFinding(found)) setGroupRepetitiveRules(false);
    } else {
      setReviewSubTab('pending');
    }
    setSeverityFilter('all');
    setTierFilter('all');
    setFindingQuery(findingId);
    setEvidenceOpenIds((prev) => ({ ...prev, [findingId]: true }));
  }

  const activeRun = runs.find((r) => r.run_id === activeRunId) || null;
  const jobRunning = Boolean(job && ['queued', 'running'].includes(job.status));

  return (
    <div className="min-h-screen flex flex-col bg-background text-on-surface antialiased">
      {/* Top Workbench Header */}
      <header className="bg-primary text-on-primary border-b border-primary-navy-soft sticky top-0 z-30">
        <div className="max-w-[1440px] mx-auto px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={onBackToHome}
              className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-primary-container hover:text-on-primary cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Home</span>
            </button>
            <span className="text-on-primary/30">|</span>
            <div className="flex items-center gap-2">
              <span className="w-7 h-7 rounded-sm bg-secondary flex items-center justify-center shrink-0">
                <RoadIcon className="w-4 h-4 text-on-secondary" aria-hidden="true" />
              </span>
              <div>
                <h1 className="font-headline text-[16px] font-bold tracking-tight leading-tight">
                  PATHPRAMAN DPR Review Workbench
                </h1>
                <p className="text-[11px] text-primary-container leading-tight">
                  Officer decision workspace — IRC / MoRTH rules, failure diagnostics &amp; evidence previews
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Select existing DPR review run"
              value={activeRunId}
              disabled={busy}
              onChange={(e) => void selectRun(e.target.value, e.target.value ? 'review' : 'setup')}
              className="bg-primary-navy-soft text-on-primary border border-on-primary/25 rounded-sm px-3 py-1.5 text-[12px] max-w-[240px]"
            >
              <option value="">New DPR Review Run</option>
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.project_name || 'Untitled Review'} ({String(r.revision_label || 'R1')})
                </option>
              ))}
            </select>
            <span className="hidden sm:inline-flex items-center px-2.5 py-1 rounded-sm bg-primary-navy-soft border border-on-primary/20 text-[12px]">
              {displayName}
            </span>
            <button
              type="button"
              onClick={onSignOut}
              className="px-3 py-1.5 rounded-sm border border-on-primary/25 text-[12px] font-semibold hover:bg-primary-navy-soft cursor-pointer"
            >
              Sign Out
            </button>
          </div>
        </div>

        {/* Primary Officer Sections Nav */}
        <nav
          aria-label="Officer workspace sections"
          className="bg-surface text-on-surface border-b border-outline-variant"
        >
          <div className="max-w-[1440px] mx-auto px-4 sm:px-6 flex flex-wrap items-center justify-between gap-2 py-2">
            <div className="flex overflow-x-auto gap-1">
              <button
                type="button"
                onClick={() => {
                  setWorkspaceMode('setup');
                  if (step === 5) setStep(2);
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-sm text-[12px] sm:text-[13px] font-semibold whitespace-nowrap cursor-pointer ${
                  workspaceMode === 'setup'
                    ? 'bg-primary text-on-primary'
                    : 'text-on-surface-variant hover:bg-surface-container-low'
                }`}
              >
                <Upload className="w-4 h-4" aria-hidden="true" />
                <span>Upload &amp; Run Validations</span>
              </button>
              <button
                type="button"
                onClick={() => setWorkspaceMode('agents')}
                className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-sm text-[12px] sm:text-[13px] font-semibold whitespace-nowrap cursor-pointer ${
                  workspaceMode === 'agents'
                    ? 'bg-primary text-on-primary'
                    : 'text-on-surface-variant hover:bg-surface-container-low'
                }`}
              >
                <Layers className="w-4 h-4" aria-hidden="true" />
                <span>Agents &amp; Data Flow</span>
                {(jobRunning || String(pipelineStatus?.status || '').toLowerCase() === 'processing') && (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-current" aria-hidden="true" />
                )}
              </button>
              <button
                type="button"
                onClick={() => {
                  setWorkspaceMode('review');
                  setStep(5);
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-sm text-[12px] sm:text-[13px] font-semibold whitespace-nowrap cursor-pointer ${
                  workspaceMode === 'review'
                    ? 'bg-primary text-on-primary'
                    : 'text-on-surface-variant hover:bg-surface-container-low'
                }`}
              >
                <ClipboardCheck className="w-4 h-4" aria-hidden="true" />
                <span>
                  Review &amp; Fails{activeRun ? `: ${activeRun.project_name || 'Active Run'}` : ''}
                </span>
              </button>
              <button
                type="button"
                onClick={() => setWorkspaceMode('rules')}
                className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-sm text-[12px] sm:text-[13px] font-semibold whitespace-nowrap cursor-pointer ${
                  workspaceMode === 'rules'
                    ? 'bg-primary text-on-primary'
                    : 'text-on-surface-variant hover:bg-surface-container-low'
                }`}
              >
                <BookOpen className="w-4 h-4" aria-hidden="true" />
                <span>IRC &amp; MoRTH Rules Library</span>
              </button>
            </div>

            {workspaceMode === 'setup' && (
              <div className="flex overflow-x-auto gap-1">
                {STEPS.filter((s) => s.id !== 5).map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => setStep(s.id)}
                    className={`px-2.5 py-1 rounded-sm text-[11.5px] font-semibold whitespace-nowrap border cursor-pointer ${
                      step === s.id
                        ? 'bg-secondary text-on-secondary border-secondary'
                        : 'bg-white text-primary border-outline-variant'
                    }`}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        </nav>
      </header>

      <main className="flex-1 max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-6 space-y-5 pb-20">
        {error && (
          <div role="alert" className="bg-error-container border border-error/30 text-error rounded p-3 text-[13px]">
            {error}
          </div>
        )}
        {notice && (
          <div role="status" className="bg-surface border border-secondary/40 text-primary rounded p-3 text-[13px] flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-secondary shrink-0" aria-hidden="true" />
            <span>{notice}</span>
          </div>
        )}

        {/* IRC & MoRTH RULES LIBRARY */}
        {workspaceMode === 'rules' && <StandardsLibraryView api={api} />}

        {/* Active Run Creation Bar when in setup and no run is selected */}
        {workspaceMode === 'setup' && !activeRunId && (
          <section className="bg-surface border border-outline-variant rounded p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-[15px] font-semibold text-primary">Create or Select a DPR Review Run</h2>
              {newParentRunId && (
                <span className="px-2.5 py-0.5 rounded-sm bg-secondary-container text-on-secondary-container text-[11.5px] font-semibold">
                  Revision {newRevisionLabel} linked to prior run {newParentRunId.slice(0, 8)}...
                </span>
              )}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
              <input
                type="text"
                placeholder="Project name (e.g. NH-44 Nagpur–Adilabad Pkg II)"
                value={newProjectName}
                onChange={(e) => setNewProjectName(e.target.value)}
                className="sm:col-span-6 border border-outline-variant rounded-sm px-3 py-2 text-[13px] bg-white"
              />
              <select
                aria-label="Contract package mode"
                value={newPackageMode}
                onChange={(e) => setNewPackageMode(e.target.value as 'Unknown' | 'HAM' | 'EPC')}
                className="sm:col-span-3 border border-outline-variant rounded-sm px-3 py-2 text-[13px] bg-white"
              >
                <option value="Unknown">Package Mode: Unknown</option>
                <option value="HAM">HAM</option>
                <option value="EPC">EPC</option>
              </select>
              <button
                type="button"
                disabled={busy || !newProjectName.trim()}
                onClick={() => void runAction(async () => { await ensureRun(); setNotice('DPR review run created.'); })}
                className="sm:col-span-3 px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold disabled:opacity-50 cursor-pointer"
              >
                Create Run
              </button>
            </div>
          </section>
        )}

        {/* STEP 1: Rulebooks & Standards */}
        {workspaceMode === 'setup' && step === 1 && (
          <section className="space-y-5">
            <div className="bg-surface border border-outline-variant rounded p-5 space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
                    <BookOpen className="w-5 h-5 text-secondary" aria-hidden="true" />
                    <span>Step 1: Select Applicable IRC / MoRTH / NHAI Rulebooks</span>
                  </h2>
                  <p className="text-[13px] text-on-surface-variant mt-1">
                    Choose applicable standards for this DPR review, or skip this step to proceed directly to document upload.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setRulebookSkipped(true);
                    setStep(2);
                  }}
                  className="px-4 py-2 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[13px] font-semibold hover:bg-surface-container-high cursor-pointer"
                >
                  Skip Rulebook Selection →
                </button>
              </div>

              {rulebookSkipped && (
                <p className="text-[12px] text-warning bg-warning-container/60 px-3 py-2 rounded">
                  Rulebook selection was skipped; applicable standards remain unverified unless configured later.
                </p>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {(rulebook?.standards || []).map((std) => {
                  const checked = selectedStandardIds.includes(std.id);
                  return (
                    <label
                      key={std.id}
                      className={`border rounded p-3.5 flex items-start gap-3 cursor-pointer transition-colors ${
                        checked ? 'border-primary bg-surface-container-low' : 'border-outline-variant bg-white'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) =>
                          setSelectedStandardIds((prev) =>
                            e.target.checked ? [...prev, std.id] : prev.filter((x) => x !== std.id)
                          )
                        }
                        className="mt-1"
                      />
                      <div className="space-y-1 text-[13px]">
                        <div className="font-semibold text-primary">{std.title}</div>
                        <div className="text-[12px] text-on-surface-variant">
                          {std.body} • Edition: {std.edition} • Domains: {std.domains.join(', ')}
                        </div>
                        <div className="text-[11px] font-medium text-warning">
                          Support status: {std.mvp_support_status}
                        </div>
                      </div>
                    </label>
                  );
                })}
              </div>

              {savedRequirements.length > 0 && (
                <div className="border-t border-outline-variant pt-3">
                  <p className="text-[12px] font-semibold text-primary mb-1">
                    Registered Run Requirements ({savedRequirements.length}):
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {savedRequirements.map((r, i) => (
                      <span
                        key={i}
                        className="px-2.5 py-1 rounded-sm bg-surface-container-low border border-outline-variant text-[12px]"
                      >
                        {String(r.standard_title || r.requirement_id)} ({String(r.verification_status || 'unverified')})
                      </span>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-end gap-3 pt-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSaveRulebooks()}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-sm bg-primary text-on-primary text-[13px] font-semibold disabled:opacity-50 cursor-pointer"
                >
                  <span>Save Selected Rulebooks & Continue</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>
            </div>

            {/* Project-Specific Rulebook PDF Upload */}
            <form
              onSubmit={handleIndexProjectStandard}
              className="bg-surface border border-outline-variant rounded p-5 space-y-3"
            >
              <h3 className="text-[15px] font-semibold text-primary">
                Index Project-Specific Standard / Addendum PDF (Optional)
              </h3>
              <p className="text-[12px] text-on-surface-variant">
                Uploads a searchable PDF standard into the local standards knowledge base (requires extractable text, max 1500 pages).
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
                <select
                  aria-label="Standard issuing body"
                  value={stdBody}
                  onChange={(e) => setStdBody(e.target.value as 'IRC' | 'MoRTH' | 'NHAI' | 'Other')}
                  className="sm:col-span-2 border border-outline-variant rounded-sm px-2.5 py-2 text-[13px] bg-white"
                >
                  <option value="IRC">IRC</option>
                  <option value="MoRTH">MoRTH</option>
                  <option value="NHAI">NHAI</option>
                  <option value="Other">Other</option>
                </select>
                <input
                  type="text"
                  placeholder="Standard / Addendum Title"
                  value={stdTitle}
                  onChange={(e) => setStdTitle(e.target.value)}
                  className="sm:col-span-4 border border-outline-variant rounded-sm px-3 py-2 text-[13px] bg-white"
                />
                <input
                  type="text"
                  placeholder="Edition / Year"
                  value={stdEdition}
                  onChange={(e) => setStdEdition(e.target.value)}
                  className="sm:col-span-2 border border-outline-variant rounded-sm px-3 py-2 text-[13px] bg-white"
                />
                <input
                  type="file"
                  accept=".pdf"
                  onChange={(e) => setStdFile(e.target.files?.[0] || null)}
                  className="sm:col-span-4 border border-outline-variant rounded-sm px-2 py-1.5 text-[12px] bg-white"
                />
              </div>
              <button
                type="submit"
                disabled={busy || !stdFile || !stdTitle.trim() || !stdEdition.trim()}
                className="px-4 py-2 rounded-sm bg-secondary text-on-secondary text-[13px] font-semibold disabled:opacity-50 cursor-pointer"
              >
                Index Standard PDF
              </button>
            </form>
          </section>
        )}

        {/* STEP 2: Upload Individual Files or ZIP */}
        {workspaceMode === 'setup' && step === 2 && (
          <section className="bg-surface border border-outline-variant rounded p-5 space-y-4">
            <div>
              <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
                <Upload className="w-5 h-5 text-secondary" aria-hidden="true" />
                <span>Step 2: Upload DPR Documents or Complete ZIP Package</span>
              </h2>
              <p className="text-[13px] text-on-surface-variant mt-1">
                Supported formats: <code>.pdf</code>, <code>.xlsx</code>, <code>.pptx</code>,{' '}
                <code>.kmz</code>, <code>.kml</code>, <code>.tif/.tiff</code>, or a complete{' '}
                <code>.zip</code> archive (automatically unpacked by the backend).
              </p>
            </div>

            <div className="border-2 border-dashed border-outline-variant rounded p-6 bg-background text-center space-y-3">
              <input
                type="file"
                multiple
                accept=".pdf,.xlsx,.pptx,.kmz,.kml,.tif,.tiff,.zip"
                onChange={(e) => setPendingFiles(Array.from(e.target.files || []))}
                className="block mx-auto text-[13px]"
              />
              {pendingFiles.length > 0 && (
                <div className="text-left max-w-2xl mx-auto bg-white border border-outline-variant rounded p-3 space-y-1">
                  <div className="text-[12px] font-semibold text-primary">
                    Selected {pendingFiles.length} file(s):
                  </div>
                  {pendingFiles.map((f, idx) => (
                    <div key={idx} className="text-[12px] text-on-surface-variant flex justify-between">
                      <span className="truncate">{f.name}</span>
                      <span className="shrink-0 ml-2">{formatBytes(f.size)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {uploadQueue.length > 0 && (
              <div className="border border-outline-variant rounded p-4 bg-background space-y-3">
                <div className="flex items-center justify-between text-[13px] font-semibold text-primary">
                  <span className="flex items-center gap-2">
                    {busy && <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />}
                    <span>
                      Upload Progress ({uploadQueue.filter((u) => u.status === 'done').length}/{uploadQueue.length} completed)
                    </span>
                  </span>
                </div>
                <div className="space-y-2.5">
                  {uploadQueue.map((item, idx) => (
                    <div key={idx} className="bg-white border border-outline-variant rounded p-3 space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
                        <div className="flex items-center gap-2 font-medium text-primary truncate">
                          {(item.status === 'uploading' || item.status === 'processing') && (
                            <Loader2 className="w-3.5 h-3.5 animate-spin text-secondary shrink-0" aria-hidden="true" />
                          )}
                          {item.status === 'done' && (
                            <CheckCircle2 className="w-3.5 h-3.5 text-secondary shrink-0" aria-hidden="true" />
                          )}
                          {item.status === 'error' && (
                            <AlertTriangle className="w-3.5 h-3.5 text-error shrink-0" aria-hidden="true" />
                          )}
                          <span className="truncate">{item.name}</span>
                        </div>
                        <span className="text-[11px] text-on-surface-variant shrink-0">
                          {item.status === 'queued' && 'Queued'}
                          {item.status === 'uploading' &&
                            `Uploading ${item.percent}% (${formatBytes(item.loaded)} / ${formatBytes(item.size)})`}
                          {item.status === 'processing' &&
                            (item.name.toLowerCase().endsWith('.zip')
                              ? 'Unpacking ZIP & registering DPR files...'
                              : 'Registering file...')}
                          {item.status === 'done' && (item.detail || 'Completed')}
                          {item.status === 'error' && (item.detail || 'Failed')}
                        </span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-surface-container-low overflow-hidden">
                        <div
                          className={`h-full transition-all duration-200 ${
                            item.status === 'error'
                              ? 'bg-error'
                              : item.status === 'processing'
                              ? 'bg-secondary animate-pulse'
                              : 'bg-primary'
                          }`}
                          style={{ width: `${item.status === 'processing' ? 100 : item.percent}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {uploadReport && (
              <p className="text-[13px] text-primary bg-surface-container-low border border-outline-variant rounded p-3">
                {uploadReport}
              </p>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => setStep(1)}
                className="px-4 py-2 rounded-sm border border-outline-variant text-[13px] font-semibold cursor-pointer"
              >
                ← Back to Rulebooks
              </button>
              <div className="flex flex-wrap gap-2">
                {files.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setStep(3)}
                    className="px-4 py-2 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[13px] font-semibold cursor-pointer"
                  >
                    View Existing Inventory ({files.length})
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy || pendingFiles.length === 0}
                  onClick={() => void handleUploadFiles()}
                  className="inline-flex items-center gap-2 px-5 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold disabled:opacity-50 cursor-pointer"
                >
                  {busy ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                      <span>Uploading...</span>
                    </>
                  ) : (
                    <>
                      <span>Upload & Inspect Inventory</span>
                      <ArrowRight className="w-4 h-4" aria-hidden="true" />
                    </>
                  )}
                </button>
              </div>
            </div>
          </section>
        )}

        {/* STEP 3: Inventory, TOC/Sections & Missing/Unreadable Files */}
        {workspaceMode === 'setup' && step === 3 && (
          <section className="space-y-5">
            <div className="bg-surface border border-outline-variant rounded p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
                    <FolderOpen className="w-5 h-5 text-secondary" aria-hidden="true" />
                    <span>Step 3: Document Inventory, TOC / Sections & Missing / Unreadable Files</span>
                  </h2>
                  <p className="text-[13px] text-on-surface-variant mt-1">
                    {summary
                      ? `Registered files: ${summary.file_count} • Missing/blank completeness items: ${summary.missing_blank_count}`
                      : 'Inspect registered files, run extraction, and review unreadable or missing items.'}
                  </p>
                </div>
                {activeRunId && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void runAction(() => refreshRunData(activeRunId))}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant text-[12px] font-semibold cursor-pointer"
                  >
                    <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Refresh</span>
                  </button>
                )}
              </div>

              {/* Missing & Unreadable Files */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="border border-outline-variant rounded p-4 space-y-2 bg-background">
                  <h3 className="text-[14px] font-semibold text-primary flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4 text-warning" aria-hidden="true" />
                    <span>Unreadable / Protected / Failed Files ({unreadableFiles.length})</span>
                  </h3>
                  {unreadableFiles.length === 0 ? (
                    <p className="text-[12px] text-on-surface-variant">
                      No unreadable or failed files reported for this run.
                    </p>
                  ) : (
                    <ul className="space-y-1.5 text-[12px]">
                      {unreadableFiles.map((f) => (
                        <li key={f.file_id} className="p-2 bg-error-container/50 border border-error/20 rounded">
                          <div className="font-semibold text-error">
                            {f.original_name || f.filename || f.file_id} ({f.ingestion_status})
                          </div>
                          {f.error_message && <div className="text-on-surface-variant">{f.error_message}</div>}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="border border-outline-variant rounded p-4 space-y-2 bg-background">
                  <h3 className="text-[14px] font-semibold text-primary flex items-center gap-1.5">
                    <Layers className="w-4 h-4 text-secondary" aria-hidden="true" />
                    <span>Missing / Blank Package Items ({missingCompleteness.length})</span>
                  </h3>
                  {completeness.length === 0 ? (
                    <p className="text-[12px] text-on-surface-variant">
                      Completeness checklist has not been populated by the backend for this run yet.
                    </p>
                  ) : missingCompleteness.length === 0 ? (
                    <p className="text-[12px] text-on-surface-variant">
                      No missing or blank completeness items recorded.
                    </p>
                  ) : (
                    <ul className="space-y-1.5 text-[12px]">
                      {missingCompleteness.map((c) => (
                        <li key={c.item_id} className="p-2 bg-warning-container/60 border border-warning/20 rounded">
                          <span className="font-semibold text-warning">
                            {humanizeEnum(c.category)} — {cleanDisplayText(c.required_document)}
                          </span>{' '}
                          ({humanizeEnum(c.effective_status || c.status)})
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {/* Document Inventory Table */}
              <div className="overflow-x-auto border border-outline-variant rounded">
                <table className="w-full text-left text-[13px]">
                  <thead className="bg-surface-container-low border-b border-outline-variant text-[12px] text-primary">
                    <tr>
                      <th className="p-2.5">File Name</th>
                      <th className="p-2.5">Type</th>
                      <th className="p-2.5">Size</th>
                      <th className="p-2.5">Extraction Status</th>
                      <th className="p-2.5">Processed Output & Uncertainty Notes</th>
                      <th className="p-2.5 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-outline-variant bg-white">
                    {files.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="p-4 text-center text-on-surface-variant">
                          No files registered in this run yet. Upload files in Step 2.
                        </td>
                      </tr>
                    ) : (
                      files.map((f) => {
                        const ext = String(f.extension || '').toLowerCase();
                        const isRasterFile = ext === 'tif' || ext === 'tiff';
                        const st = formatFileStatus(f.ingestion_status);
                        const pSum = pipelineFileSummaryById[f.file_id];
                        const metrics = summarizeFileMetrics(pSum);
                        const cadDeferred =
                          typeof pSum?.cad_deferred_pages === 'number' ? pSum.cad_deferred_pages : 0;
                        return (
                          <tr key={f.file_id}>
                            <td className="p-2.5 font-medium text-primary">
                              {f.original_name || f.filename || f.file_id}
                            </td>
                            <td className="p-2.5 uppercase font-mono text-[11px]">{ext || '—'}</td>
                            <td className="p-2.5">{formatBytes(f.size_bytes)}</td>
                            <td className="p-2.5">
                              <span className={`px-2 py-0.5 rounded-sm border text-[11px] font-semibold ${st.cls}`}>
                                {st.label}
                              </span>
                            </td>
                            <td className="p-2.5 text-[12px] text-on-surface-variant space-y-0.5">
                              <div>
                                {metrics.length > 0 ? metrics.join(' • ') : 'Queued / awaiting extraction'}
                              </div>
                              {(f.error_message || cadDeferred > 0) && (
                                <div className="text-[11px] text-warning font-medium">
                                  {cadDeferred > 0
                                    ? `${cadDeferred} A1 CAD sheets deferred for targeted CropBox/VLM review`
                                    : String(f.error_message)}
                                </div>
                              )}
                            </td>
                            <td className="p-2.5 text-right space-x-1.5 whitespace-nowrap">
                              {ext === 'pdf' && activeRunId && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    void api.openPdfInNewTab(`${runPath(activeRunId)}/files/${encodeURIComponent(f.file_id)}/pdf`)
                                  }
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[11.5px] font-semibold cursor-pointer"
                                >
                                  <ExternalLink className="w-3 h-3" aria-hidden="true" />
                                  <span>Open PDF</span>
                                </button>
                              )}
                              {isRasterFile ? (
                                <span className="text-[11px] text-on-surface-variant">GeoTIFF (use GIS pipeline)</span>
                              ) : (
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void handleExtractFile(f.file_id)}
                                  className="px-2.5 py-1 rounded-sm border border-outline-variant text-[12px] font-semibold hover:bg-surface-container-low cursor-pointer"
                                >
                                  Extract TOC / Text
                                </button>
                              )}
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>

              {/* TOC / Extracted Sections */}
              <div className="border border-outline-variant rounded p-4 space-y-2 bg-background">
                <h3 className="text-[14px] font-semibold text-primary flex items-center gap-1.5">
                  <FileText className="w-4 h-4 text-secondary" aria-hidden="true" />
                  <span>Extracted TOC / Document Sections</span>
                </h3>
                {extractedSections.length === 0 && Object.keys(extractOutputs).length === 0 ? (
                  <p className="text-[12px] text-on-surface-variant">
                    No TOC or section records extracted yet. Click <strong>Extract TOC / Text</strong> on a document above or proceed to Step 4 to run backend validations.
                  </p>
                ) : (
                  <div className="space-y-2 text-[12px]">
                    {Object.entries(extractOutputs).map(([fid, out]) => {
                      const matchedFile = files.find((x) => x.file_id === fid);
                      const fileName = matchedFile?.original_name || matchedFile?.filename || 'Uploaded Document';
                      const metricBits = summarizeFileMetrics(
                        (out.summary && typeof out.summary === 'object' ? out.summary : out) as Record<string, unknown>
                      );
                      return (
                        <div key={fid} className="p-2.5 bg-white border border-outline-variant rounded space-y-1">
                          <div className="font-semibold text-primary">
                            {fileName} — {humanizeEnum(out.status || 'extracted')}
                          </div>
                          {metricBits.length > 0 && (
                            <div className="text-on-surface-variant">{metricBits.join(' • ')}</div>
                          )}
                          <details className="text-[11px]">
                            <summary className="cursor-pointer text-secondary font-medium">View raw extraction payload</summary>
                            <pre className="mt-1 whitespace-pre-wrap break-all text-on-surface-variant">
                              {JSON.stringify(out, null, 2)}
                            </pre>
                          </details>
                        </div>
                      );
                    })}
                    {extractedSections.map((sec, idx) => (
                      <div key={idx} className="p-2.5 bg-white border border-outline-variant rounded">
                        <div className="font-semibold text-primary">
                          {String(sec.section_title || sec.title || sec.source_locator || `Section ${idx + 1}`)}
                        </div>
                        <div className="text-on-surface-variant">
                          {String(sec.source_locator || '')} {sec.page_number ? `• Page ${sec.page_number}` : ''}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap justify-between gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setStep(2)}
                  className="px-4 py-2 rounded-sm border border-outline-variant text-[13px] font-semibold cursor-pointer"
                >
                  ← Back to Upload
                </button>
                <button
                  type="button"
                  disabled={files.length === 0}
                  onClick={() => setStep(4)}
                  className="inline-flex items-center gap-2 px-5 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold disabled:opacity-50 cursor-pointer"
                >
                  <span>Proceed to Validations</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          </section>
        )}

        {/* STEP 4: Run Backend Validations */}
        {workspaceMode === 'setup' && step === 4 && (
          <section className="bg-surface border border-outline-variant rounded p-5 space-y-4">
            <div>
              <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
                <Play className="w-5 h-5 text-secondary" aria-hidden="true" />
                <span>Step 4: Run Automated DPR Validations</span>
              </h2>
              <p className="text-[13px] text-on-surface-variant mt-1">
                Coordinates local intake, extraction/OCR, engineering cross-checks, CAD visual inspection, and evidence guard agents across selected files.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="border border-outline-variant rounded p-4 space-y-3 bg-background">
                <h3 className="text-[14px] font-semibold text-primary">Validation Options</h3>
                <label className="block text-[13px]">
                  <span className="font-medium">Audit Profile</span>
                  <select
                    value={auditProfile}
                    onChange={(e) => setAuditProfile(e.target.value as 'full_dpr' | 'standard')}
                    className="mt-1 w-full border border-outline-variant rounded-sm px-3 py-2 bg-white text-[13px]"
                  >
                    <option value="full_dpr">Full DPR Audit (100% OCR, Semantic &amp; Cross-Document Checks)</option>
                    <option value="standard">Quick Check (Standard Extraction &amp; Rules)</option>
                  </select>
                </label>
                <label className="block text-[13px]">
                  <span className="font-medium">CAD / VLM Extraction Depth</span>
                  <select
                    value={cadDepth}
                    onChange={(e) => setCadDepth(e.target.value as 'standard' | 'exhaustive')}
                    className="mt-1 w-full border border-outline-variant rounded-sm px-3 py-2 bg-white text-[13px]"
                  >
                    <option value="standard">
                      Standard (Balanced — first 4 pages of &gt;50 MiB CAD PDFs, up to 5 VLM pages)
                    </option>
                    <option value="exhaustive">
                      Exhaustive (Deep — all pages of &gt;50 MiB CAD PDFs, up to 25 VLM pages; slower)
                    </option>
                  </select>
                </label>
                <div className="text-[11px] text-on-surface-variant bg-white border border-outline-variant rounded px-2.5 py-2">
                  {auditProfile === 'full_dpr'
                    ? 'Safe full coverage active: extracts 100% of empty-text OCR pages (up to 500) and 100% of narrative semantic passages (up to 5,000) automatically.'
                    : 'Standard profile active: caps OCR at 10 pages and semantic passages at 100.'}
                  {cadDepth === 'exhaustive' &&
                    ' Exhaustive CAD/VLM depth will scan all sheets in large A1 PDFs and queue up to 25 flagged VLM pages.'}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[13px]">
                  <label className="flex items-center gap-2">
                    <input type="checkbox" checked={optOcr} onChange={(e) => setOptOcr(e.target.checked)} />
                    <span>OCR (RapidOCR)</span>
                  </label>
                  <label className="flex items-center gap-2">
                    <input type="checkbox" checked={optSemantic} onChange={(e) => setOptSemantic(e.target.checked)} />
                    <span>Semantic Indexing</span>
                  </label>
                  <label className="flex items-center gap-2">
                    <input type="checkbox" checked={optHygiene} onChange={(e) => setOptHygiene(e.target.checked)} />
                    <span>Schedule Hygiene</span>
                  </label>
                  <label className="flex items-center gap-2">
                    <input type="checkbox" checked={optSeedRules} onChange={(e) => setOptSeedRules(e.target.checked)} />
                    <span>Curated IRC Rules</span>
                  </label>
                  <label className="flex items-center gap-2 sm:col-span-2">
                    <input type="checkbox" checked={optCadVlm} onChange={(e) => setOptCadVlm(e.target.checked)} />
                    <span>CAD / VLM Extraction (requires local Ollama VLM)</span>
                  </label>
                </div>

                {/* Local Ollama Readiness Indicator */}
                <div className="border border-outline-variant rounded bg-white p-2.5 text-[11.5px] space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-primary">
                      Local AI Service (Ollama):{' '}
                      <span className={ollamaStatus?.reachable ? 'text-secondary' : 'text-warning'}>
                        {ollamaStatus?.reachable ? 'Online' : 'Offline / Checking'}
                      </span>
                    </span>
                    <button
                      type="button"
                      onClick={() => void api.ollamaStatus().then(setOllamaStatus).catch(() => {})}
                      className="text-secondary underline cursor-pointer font-medium"
                    >
                      Refresh
                    </button>
                  </div>
                  {ollamaStatus && (
                    <div className="flex flex-wrap gap-2 text-on-surface-variant">
                      <span>
                        Chat ({ollamaStatus.chat_model}):{' '}
                        <strong className={ollamaStatus.chat_model_ready ? 'text-secondary' : 'text-error'}>
                          {ollamaStatus.chat_model_ready ? 'Ready' : 'Not loaded'}
                        </strong>
                      </span>
                      <span>&middot;</span>
                      <span>
                        Vision VLM ({ollamaStatus.vlm_model}):{' '}
                        <strong className={ollamaStatus.vlm_model_ready ? 'text-secondary' : 'text-error'}>
                          {ollamaStatus.vlm_model_ready ? 'Ready' : 'Not loaded'}
                        </strong>
                      </span>
                      {ollamaStatus.loaded_in_vram.length > 0 && (
                        <>
                          <span>&middot;</span>
                          <span>VRAM: {ollamaStatus.loaded_in_vram.join(', ')}</span>
                        </>
                      )}
                    </div>
                  )}
                </div>
              </div>

              <div className="border border-outline-variant rounded p-4 space-y-2 bg-background">
                <h3 className="text-[14px] font-semibold text-primary">
                  Files Included ({selectedFileIds.length}/{files.length})
                </h3>
                <div className="max-h-48 overflow-y-auto space-y-1 text-[12px]">
                  {files.map((f) => (
                    <label key={f.file_id} className="flex items-center gap-2 p-1.5 bg-white border border-outline-variant rounded">
                      <input
                        type="checkbox"
                        disabled={jobRunning}
                        checked={selectedFileIds.includes(f.file_id)}
                        onChange={(e) =>
                          setSelectedFileIds((prev) =>
                            e.target.checked ? [...prev, f.file_id] : prev.filter((x) => x !== f.file_id)
                          )
                        }
                      />
                      <span className="truncate">{f.original_name || f.filename || f.file_id}</span>
                    </label>
                  ))}
                </div>
              </div>
            </div>

            {job && (
              <div className="border border-outline-variant rounded p-3 bg-surface-container-low space-y-1 text-[13px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-primary flex items-center gap-2">
                    {jobRunning && <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />}
                    <span>Validation Job: {humanizeEnum(job.status)}</span>
                  </div>
                  <span className="text-[11px] text-on-surface-variant">
                    {job.status === 'running' || job.status === 'queued'
                      ? 'Multi-agent pipeline running locally...'
                      : 'Local execution update'}
                  </span>
                </div>
                {job.error && <div className="text-error text-[12px]">{job.error}</div>}
              </div>
            )}

            {pipelineStatus && (
              <div className="border border-outline-variant rounded p-4 bg-surface-container-low space-y-4 text-[13px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-primary flex items-center gap-2">
                    <span>
                      Pipeline Status: {humanizeEnum(pipelineStatus.status || 'unknown')}
                      {pipelineStatus.stage ? ` (${humanizeEnum(pipelineStatus.stage)})` : ''}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-3 text-[12px] text-on-surface-variant">
                    {(() => {
                      const t = estimatePipelineTiming(pipelineStatus);
                      if (!t) return null;
                      return t.isRunning ? (
                        <span className="px-2 py-0.5 rounded-sm bg-sky-50 border border-sky-200 text-sky-900 font-semibold">
                          Est. remaining: {t.remainingLabel} (Elapsed: {t.elapsedLabel})
                        </span>
                      ) : t.isFinished ? (
                        <span className="px-2 py-0.5 rounded-sm bg-emerald-50 border border-emerald-200 text-emerald-800 font-semibold">
                          Completed in {t.elapsedLabel}
                        </span>
                      ) : null;
                    })()}
                    <span>
                      Files processed: {String(pipelineStatus.files_done ?? 0)} / {String(pipelineStatus.files_total ?? files.length)}
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  {/* Processed Results Card */}
                  <div className="bg-white border border-outline-variant rounded p-3.5 space-y-2">
                    <h3 className="text-[13px] font-semibold text-primary flex items-center gap-1.5">
                      <CheckCircle2 className="w-4 h-4 text-secondary" aria-hidden="true" />
                      <span>Processed & Extracted Results</span>
                    </h3>
                    {(() => {
                      const c = (pipelineStatus.counts as Record<string, unknown>) || {};
                      const fnd = (pipelineStatus.findings as Record<string, unknown>) || {};
                      const cmp = (pipelineStatus.comparisons as Record<string, unknown>) || {};
                      return (
                        <ul className="grid grid-cols-2 gap-1.5 text-[12px] text-on-surface-variant">
                          <li>PDF pages parsed: <strong className="text-primary">{String(c.pages ?? 0)}</strong></li>
                          <li>Excel sheets: <strong className="text-primary">{String(c.sheets ?? 0)}</strong></li>
                          <li>PPTX slides: <strong className="text-primary">{String(c.slides ?? 0)}</strong></li>
                          <li>Schedule / TCS rows: <strong className="text-primary">{String(c.schedule_candidates ?? 0)} / {String(c.tcs_candidates ?? 0)}</strong></li>
                          <li>Curve / KMZ rows: <strong className="text-primary">{String(c.curve_rows_persisted ?? 0)} / {String(c.kmz_features_persisted ?? 0)}</strong></li>
                          <li>OCR / Semantic chunks: <strong className="text-primary">{String(c.ocr_lines ?? 0)} / {String(c.semantic_chunks_indexed ?? 0)}</strong></li>
                          <li>
                            Semantic passages (indexed / total):{' '}
                            <strong className="text-primary">
                              {String(c.semantic_passages_indexed ?? 0)} / {String(c.semantic_passages_discovered ?? 0)}
                            </strong>
                          </li>
                          <li>
                            CAD deferred / VLM ok:{' '}
                            <strong className="text-primary">
                              {String(c.cad_deferred_pages ?? 0)} / {String(c.vlm_pages_processed ?? 0)}
                            </strong>
                          </li>
                          <li>Findings generated: <strong className="text-primary">{String(fnd.created ?? findings.length)}</strong></li>
                          <li>Matches / Differences: <strong className="text-primary">{String(cmp.match ?? 0)} / {String(cmp.difference ?? 0)}</strong></li>
                        </ul>
                      );
                    })()}
                  </div>

                  {/* Uncertain / Deferred Items Card */}
                  <div className="bg-white border border-warning/30 rounded p-3.5 space-y-2">
                    <h3 className="text-[13px] font-semibold text-warning flex items-center gap-1.5">
                      <AlertTriangle className="w-4 h-4 text-warning" aria-hidden="true" />
                      <span>Uncertain / Deferred Items Requiring Review ({pipelineWarnings.length})</span>
                    </h3>
                    {pipelineWarnings.length === 0 ? (
                      <p className="text-[12px] text-on-surface-variant">No deferred or uncertain extraction warnings.</p>
                    ) : (
                      <ul className="list-disc pl-4 space-y-1 text-[12px] text-on-surface-variant">
                        {pipelineWarnings.map((w, idx) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>

                <details className="text-[12px]">
                  <summary className="cursor-pointer font-semibold text-primary">
                    Technical Details &amp; Raw Telemetry
                  </summary>
                  {job && (
                    <div className="mt-1 text-[11px] font-mono text-on-surface-variant">Job ID: {job.job_id}</div>
                  )}
                  <pre className="mt-2 text-[11px] bg-white border border-outline-variant rounded p-2.5 overflow-x-auto">
                    {JSON.stringify(pipelineStatus, null, 2)}
                  </pre>
                </details>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
              <button
                type="button"
                onClick={() => setStep(3)}
                className="px-4 py-2 rounded-sm border border-outline-variant text-[13px] font-semibold cursor-pointer"
              >
                ← Back to Inventory
              </button>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy || jobRunning || !activeRunId || selectedFileIds.length === 0}
                  onClick={() => void handleStartValidation()}
                  className="inline-flex items-center gap-2 px-5 py-2 rounded-sm bg-secondary text-on-secondary text-[13px] font-semibold disabled:opacity-50 cursor-pointer"
                >
                  <Play className="w-4 h-4" aria-hidden="true" />
                  <span>{jobRunning ? 'Validation Running...' : 'Run Backend Validation'}</span>
                </button>
                <button
                  type="button"
                  onClick={() => setWorkspaceMode('agents')}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-sm border border-outline-variant bg-white text-primary text-[13px] font-semibold hover:bg-surface-container-low cursor-pointer"
                >
                  <Layers className="w-4 h-4" aria-hidden="true" />
                  <span>Agents &amp; Data Flow</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setWorkspaceMode('review');
                    setReviewSubTab('pending');
                  }}
                  className="inline-flex items-center gap-2 px-5 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
                >
                  <span>Open Officer Review &amp; Fails</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          </section>
        )}

        {/* VIEW 4: OFFICER REVIEW WORKSPACE (Fails, Needs Review, Confirmed, Declined, Tier-3) */}
        {workspaceMode === 'review' && (
          <section className="space-y-5">
            {!activeRunId ? (
              <div className="bg-surface border border-outline-variant rounded p-6 text-center space-y-3">
                <h2 className="text-[16px] font-semibold text-primary">No DPR Review Selected</h2>
                <p className="text-[13px] text-on-surface-variant">
                  Choose a saved review from Previous DPR Reviews or upload a new DPR package.
                </p>
                <div className="flex justify-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      if (onGoToPreviousReviews) {
                        onGoToPreviousReviews();
                      } else {
                        onBackToHome();
                      }
                    }}
                    className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
                  >
                    Browse Previous DPR Reviews
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setWorkspaceMode('setup');
                      setStep(2);
                    }}
                    className="px-4 py-2 rounded-sm border border-outline-variant bg-white text-primary text-[13px] font-semibold cursor-pointer"
                  >
                    Start New Review
                  </button>
                </div>
              </div>
            ) : (
              <div className="bg-surface border border-outline-variant rounded p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
                      <ClipboardCheck className="w-5 h-5 text-secondary" aria-hidden="true" />
                      <span>
                        Officer Review Workspace &mdash; {activeRun?.project_name || 'Active Review'}
                      </span>
                    </h2>
                    <p className="text-[13px] text-on-surface-variant mt-1">
                      Inspect failures with exact File &bull; Page / Sheet / Slide evidence, confirm or decline items, and review unprocessed pages.
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void runAction(() =>
                          api.download(`${runPath(activeRunId)}/export/pdf`, `run_${activeRunId}_findings.pdf`)
                        )
                      }
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer"
                    >
                      <Download className="w-4 h-4" aria-hidden="true" />
                      <span>Export PDF</span>
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void runAction(() =>
                          api.download(`${runPath(activeRunId)}/export/json`, `run_${activeRunId}_findings.json`)
                        )
                      }
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant bg-white text-primary text-[12px] font-semibold cursor-pointer"
                    >
                      <Download className="w-4 h-4" aria-hidden="true" />
                      <span>Export JSON</span>
                    </button>
                  </div>
                </div>

                {/* Revision Diff Banner (R1 -> R2) */}
                {revisionDiff?.has_prior_run && revisionDiff.prior_run && (
                  <div className="border border-secondary/40 rounded bg-secondary-container/25 p-3.5 space-y-2 text-[12.5px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="font-semibold text-primary">
                        Revision Comparison vs {revisionDiff.prior_run.revision_label || 'R1'} (
                        {revisionDiff.prior_run.project_name})
                      </div>
                      <div className="flex flex-wrap gap-2 text-[11.5px] font-semibold">
                        <span className="px-2 py-0.5 rounded-sm bg-success-container text-on-success-container border border-success/30">
                          Resolved since {revisionDiff.prior_run.revision_label || 'R1'}: {revisionDiff.summary.resolved_count}
                        </span>
                        <span className="px-2 py-0.5 rounded-sm bg-warning-container text-warning border border-warning/30">
                          Still Open: {revisionDiff.summary.still_open_count}
                        </span>
                        <span className="px-2 py-0.5 rounded-sm bg-error-container text-error border border-error/30">
                          New in {String(activeRun?.revision_label || 'R2')}: {revisionDiff.summary.new_count}
                        </span>
                      </div>
                    </div>
                    {revisionDiff.resolved_from_prior.length > 0 && (
                      <details className="text-[12px]">
                        <summary className="cursor-pointer font-medium text-secondary">
                          View {revisionDiff.resolved_from_prior.length} issue(s) resolved since {revisionDiff.prior_run.revision_label || 'R1'}
                        </summary>
                        <ul className="list-disc pl-5 mt-1.5 space-y-0.5 text-on-surface-variant max-h-40 overflow-y-auto">
                          {revisionDiff.resolved_from_prior.slice(0, 40).map((rf) => (
                            <li key={rf.prior_finding_id}>
                              [{rf.severity}] {rf.title}
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}
                  </div>
                )}

                {/* Officer Decision & Failure Sub-Tabs */}
                <div className="flex flex-wrap gap-2 border-b border-outline-variant pb-3">
                  {(
                    [
                      { id: 'pending', label: `Needs Review (${decisionBucketCounts.pending})` },
                      { id: 'confirmed', label: `Confirmed (${decisionBucketCounts.confirmed})` },
                      { id: 'declined', label: `Declined (${decisionBucketCounts.declined})` },
                      { id: 'diagnostics', label: 'Fails & Unprocessed (OCR / Excel / Calc / AI / Unprocessed)' },
                      { id: 'judgement', label: `Tier-3 Judgement & Completeness (${judgementItems.length})` },
                    ] as const
                  ).map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => {
                        setReviewSubTab(t.id);
                        setVisibleCount(50);
                      }}
                      className={`px-3 py-2 rounded-sm text-[12px] font-semibold border cursor-pointer ${
                        reviewSubTab === t.id
                          ? 'bg-secondary text-on-secondary border-secondary'
                          : 'bg-white text-primary border-outline-variant hover:bg-surface-container-low'
                      }`}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>

                {/* Sub-Tab: Fails & Unprocessed */}
                {reviewSubTab === 'diagnostics' && (
                  <RunDiagnosticsView
                    api={api}
                    runId={activeRunId}
                    onJumpToFinding={jumpToFinding}
                    onBulkChanged={() => refreshRunData(activeRunId)}
                  />
                )}

                {/* Sub-Tab: Tier-3 Judgement & Completeness */}
                {reviewSubTab === 'judgement' && (
                  <div className="space-y-5">
                    <div className="space-y-2">
                      <h3 className="text-[15px] font-semibold text-primary flex items-center gap-2">
                        <Scale className="w-4 h-4 text-secondary" aria-hidden="true" />
                        <span>Tier-3 Human Engineering Judgement Checklist ({judgementItems.length})</span>
                      </h3>
                      <input
                        type="text"
                        placeholder="Optional officer note for Tier-3 judgement decision..."
                        value={judgementNote}
                        onChange={(e) => setJudgementNote(e.target.value)}
                        className="w-full border border-outline-variant rounded-sm px-3 py-2 text-[13px] bg-white"
                      />
                      <div className="space-y-2.5">
                        {judgementItems.map((j) => (
                          <div key={j.item_id} className="border border-outline-variant rounded p-3.5 bg-white space-y-2">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="font-semibold text-[14px] text-primary">{j.title || j.item_id}</div>
                              <span className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px] font-semibold">
                                {humanizeEnum(j.officer_decision?.decision || 'pending')}
                              </span>
                            </div>
                            <div className="text-[12px] text-on-surface-variant">
                              Category: <strong>{humanizeEnum(j.category || 'general')}</strong>
                              {j.source_ref ? ` • Ref: ${j.source_ref}` : ''}
                              {j.officer_decision?.note ? ` • Note: ${j.officer_decision.note}` : ''}
                            </div>
                            <div className="flex flex-wrap gap-2">
                              {(
                                [
                                  ['reviewed', 'Mark Reviewed'],
                                  ['needs_info', 'Needs Info'],
                                  ['clarification_required', 'Clarification Required'],
                                  ['not_applicable', 'Not Applicable'],
                                ] as const
                              ).map(([val, lbl]) => (
                                <button
                                  key={val}
                                  type="button"
                                  disabled={busy}
                                  onClick={() => void handleJudgementDecision(j.item_id, val)}
                                  className="px-2.5 py-1 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer hover:bg-surface-container-high"
                                >
                                  {lbl}
                                </button>
                              ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="border-t border-outline-variant pt-4 space-y-2">
                      <h3 className="text-[15px] font-semibold text-primary">
                        Package Completeness &amp; Missing / Blank Disclosures ({completeness.length})
                      </h3>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                        {completeness.map((c) => {
                          const eff = String(c.effective_status || c.status || 'unknown');
                          return (
                            <div key={c.item_id} className="border border-outline-variant rounded p-3 bg-white text-[12px] space-y-1">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-semibold text-primary">
                                  {cleanDisplayText(c.required_document || humanizeEnum(c.category))}
                                </span>
                                <span
                                  className={`px-2 py-0.5 rounded-sm border text-[10.5px] font-bold uppercase ${
                                    eff === 'present'
                                      ? 'bg-success-container text-on-success-container border-success/30'
                                      : 'bg-error-container text-error border-error/30'
                                  }`}
                                >
                                  {humanizeEnum(eff)}
                                </span>
                              </div>
                              <div className="text-on-surface-variant">{cleanDisplayText(c.source_locator || c.notes || '-')}</div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  </div>
                )}

                {/* Sub-Tabs: Needs Review | Confirmed | Declined */}
                {(reviewSubTab === 'pending' || reviewSubTab === 'confirmed' || reviewSubTab === 'declined') && (
                  <div className="space-y-4">
                    {/* Severity Filter + Tier Filter + Search + Grouping */}
                    <div className="bg-background border border-outline-variant rounded p-3.5 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[11px] font-semibold text-on-surface-variant uppercase mr-1">Severity:</span>
                          {(['all', 'critical', 'major', 'minor', 'advisory'] as const).map((sev) => (
                            <button
                              key={sev}
                              type="button"
                              onClick={() => {
                                setSeverityFilter(sev);
                                setVisibleCount(50);
                              }}
                              className={`px-2.5 py-1 rounded-sm text-[11.5px] font-semibold border cursor-pointer ${
                                severityFilter === sev
                                  ? 'bg-primary text-on-primary border-primary'
                                  : 'bg-white text-primary border-outline-variant'
                              }`}
                            >
                              {sev.toUpperCase()} ({sev === 'all' ? bucketFilteredFindings.length : severityCounts[sev] || 0})
                            </button>
                          ))}
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[11px] font-semibold text-on-surface-variant uppercase mr-1">Tier:</span>
                          {(
                            [
                              ['all', `All (${bucketFilteredFindings.length})`],
                              ['tier_1', `Tier 1 Automated (${tierCounts.tier_1})`],
                              ['tier_2', `Tier 2 AI/Visual (${tierCounts.tier_2})`],
                            ] as const
                          ).map(([tVal, tLbl]) => (
                            <button
                              key={tVal}
                              type="button"
                              onClick={() => {
                                setTierFilter(tVal);
                                setVisibleCount(50);
                              }}
                              className={`px-2.5 py-1 rounded-sm text-[11.5px] font-semibold border cursor-pointer ${
                                tierFilter === tVal
                                  ? 'bg-secondary text-on-secondary border-secondary'
                                  : 'bg-white text-primary border-outline-variant'
                              }`}
                            >
                              {tLbl}
                            </button>
                          ))}
                          <button
                            type="button"
                            onClick={() => setReviewSubTab('judgement')}
                            className="px-2.5 py-1 rounded-sm text-[11.5px] font-semibold border bg-white text-primary border-outline-variant hover:bg-surface-container-low cursor-pointer"
                          >
                            Tier 3 Judgement ({judgementItems.length})
                          </button>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-3">
                        <div className="relative flex-1 min-w-[220px]">
                          <Search className="w-4 h-4 text-on-surface-variant absolute left-3 top-2.5" aria-hidden="true" />
                          <input
                            type="text"
                            placeholder="Filter by file name, page, sheet, IRC clause, or FIND-ID..."
                            value={findingQuery}
                            onChange={(e) => {
                              setFindingQuery(e.target.value);
                              setVisibleCount(50);
                            }}
                            className="w-full border border-outline-variant rounded-sm pl-9 pr-3 py-1.5 text-[12.5px] bg-white"
                          />
                        </div>
                        {totalCachedExcelCount > 0 && (
                          <label className="inline-flex items-center gap-2 text-[12px] font-medium text-primary cursor-pointer select-none bg-white border border-outline-variant px-2.5 py-1.5 rounded-sm">
                            <input
                              type="checkbox"
                              checked={groupExcelErrors}
                              onChange={(e) => {
                                setGroupExcelErrors(e.target.checked);
                                setVisibleCount(50);
                              }}
                            />
                            <span>Group Excel errors ({totalCachedExcelCount})</span>
                          </label>
                        )}
                        {totalRepetitiveRuleCount > 0 && (
                          <label className="inline-flex items-center gap-2 text-[12px] font-medium text-primary cursor-pointer select-none bg-white border border-outline-variant px-2.5 py-1.5 rounded-sm">
                            <input
                              type="checkbox"
                              checked={groupRepetitiveRules}
                              onChange={(e) => {
                                setGroupRepetitiveRules(e.target.checked);
                                setVisibleCount(50);
                              }}
                            />
                            <span>Group chainage/rule checks ({totalRepetitiveRuleCount})</span>
                          </label>
                        )}
                      </div>

                      <input
                        type="text"
                        placeholder="Optional officer review note for Confirm / Decline / Needs Info..."
                        value={decisionComment}
                        onChange={(e) => setDecisionComment(e.target.value)}
                        className="w-full border border-outline-variant rounded-sm px-3 py-1.5 text-[12.5px] bg-white"
                      />
                    </div>

                    {/* Findings List */}
                    {displayFindings.length === 0 && excelErrorGroups.length === 0 && bulkRuleGroups.length === 0 ? (
                      <div className="border border-outline-variant rounded p-6 text-center text-[13px] text-on-surface-variant bg-background">
                        No findings in <strong>{reviewSubTab}</strong> matching the current Severity / Tier / Search filters.
                      </div>
                    ) : (
                      <div className="space-y-3">
                        {(() => {
                          const renderFindingCard = (f: Finding) => {
                            const evOpen = Boolean(evidenceOpenIds[f.finding_id] || f.tier === 'tier_2');
                            return (
                              <article
                                key={f.finding_id}
                                className="border border-outline-variant rounded p-4 bg-white space-y-2.5"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span
                                      className={`px-2 py-0.5 rounded-sm border text-[11px] font-bold uppercase ${severityBadgeClass(
                                        f.severity
                                      )}`}
                                    >
                                      {f.severity || 'advisory'}
                                    </span>
                                    {f.domain && (
                                      <span className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px]">
                                        {humanizeEnum(f.domain)}
                                      </span>
                                    )}
                                    {f.tier && (
                                      <span className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px]">
                                        {humanizeEnum(f.tier)}
                                      </span>
                                    )}
                                    {f.extraction_status && (
                                      <span
                                        className={`px-2 py-0.5 rounded-sm border text-[11px] font-medium ${
                                          f.extraction_status === 'verified'
                                            ? 'bg-success-container text-on-success-container border-success/30'
                                            : 'bg-warning-container text-on-warning-container border-warning/30'
                                        }`}
                                      >
                                        Extraction: {humanizeEnum(f.extraction_status)}
                                      </span>
                                    )}
                                    <span className="text-[12px] font-semibold text-secondary">
                                      Decision: {humanizeEnum(f.review_status)}
                                    </span>
                                    {revisionDiff?.has_prior_run &&
                                      (revisionDiff.still_open_ids.includes(f.finding_id) ? (
                                        <span className="px-2 py-0.5 rounded-sm bg-warning-container text-warning border border-warning/30 text-[10.5px] font-bold">
                                          Still Open from {revisionDiff.prior_run?.revision_label || 'R1'}
                                        </span>
                                      ) : revisionDiff.new_in_current_ids.includes(f.finding_id) ? (
                                        <span className="px-2 py-0.5 rounded-sm bg-error-container text-error border border-error/30 text-[10.5px] font-bold">
                                          New in {String(activeRun?.revision_label || 'R2')}
                                        </span>
                                      ) : null)}
                                  </div>
                                  <span
                                    title={f.finding_id}
                                    className="font-mono text-[11px] text-on-surface-variant"
                                  >
                                    {formatShortFindingRef(f.finding_id)}
                                  </span>
                                </div>

                                <div className="text-[14px] font-semibold text-primary">
                                  {cleanDisplayText(f.title || formatRuleMethod(f.rule_or_method) || f.description || f.message || 'Finding')}
                                </div>
                                {(f.description || f.message) && (
                                  <p className="text-[13px] text-on-surface-variant">
                                    {cleanDisplayText(f.description || f.message)}
                                  </p>
                                )}
                                {f.code_clause_ref && (
                                  <div className="text-[12px] text-secondary font-medium">
                                    Standard Clause: {f.code_clause_ref}
                                  </div>
                                )}

                                {Array.isArray(f.sources) && f.sources.length > 0 && (
                                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                                    {f.sources.map((src, sIdx) => {
                                      const cleanLoc = deduplicateSourceLocation(src);
                                      const badgeParts: string[] = [];
                                      if (src.page_number != null) badgeParts.push(`Page ${src.page_number}`);
                                      if (src.slide_number != null) badgeParts.push(`Slide ${src.slide_number}`);
                                      if (src.sheet_name) {
                                        badgeParts.push(`Sheet ${src.sheet_name}${src.cell_ref ? `!${src.cell_ref}` : ''}`);
                                      }
                                      return (
                                        <div
                                          key={src.source_id || sIdx}
                                          className="text-[12px] bg-surface-container-low border border-outline-variant px-2.5 py-1.5 rounded space-y-0.5"
                                        >
                                          <div className="flex items-center justify-between gap-2 font-semibold text-primary">
                                            <span>{humanizeEnum(src.source_label || src.source_role || `Source ${sIdx + 1}`)}</span>
                                            {badgeParts.length > 0 && (
                                              <span className="text-[10.5px] font-mono text-secondary">
                                                {badgeParts.join(' • ')}
                                              </span>
                                            )}
                                          </div>
                                          {cleanLoc && (
                                            <div className="text-[11.5px] text-on-surface-variant break-words">
                                              {cleanLoc}
                                            </div>
                                          )}
                                          {src.extracted_value != null && src.extracted_value !== '' && (
                                            <div className="text-[12px] text-primary">
                                              Value: <strong>{cleanDisplayText(src.extracted_value)}</strong>
                                            </div>
                                          )}
                                        </div>
                                      );
                                    })}
                                  </div>
                                )}

                                {f.suggested_action && (
                                  <div className="text-[12px] text-on-surface-variant">
                                    <strong>Suggested Action:</strong> {cleanDisplayText(f.suggested_action)}
                                  </div>
                                )}

                                {evOpen && (
                                  <FindingEvidencePanel api={api} runId={activeRunId} findingId={f.finding_id} />
                                )}

                                <div className="flex flex-wrap items-center gap-2 pt-1">
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => void handleDecision(f.finding_id, 'confirm')}
                                    className="px-3 py-1 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                                  >
                                    Confirm
                                  </button>
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => void handleDecision(f.finding_id, 'dismiss')}
                                    className="px-3 py-1 rounded-sm border border-error/40 bg-error-container/30 text-error text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                                  >
                                    Decline
                                  </button>
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => void handleDecision(f.finding_id, 'needs_info')}
                                    className="px-3 py-1 rounded-sm border border-outline-variant bg-white text-primary text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                                  >
                                    Needs Info
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      setEvidenceOpenIds((prev) => ({
                                        ...prev,
                                        [f.finding_id]: !evOpen,
                                      }))
                                    }
                                    className="inline-flex items-center gap-1.5 px-3 py-1 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                                  >
                                    <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                                    <span>{evOpen ? 'Hide Source Evidence' : 'Show Image / Table / Paragraph'}</span>
                                  </button>
                                </div>
                              </article>
                            );
                          };

                          return (
                            <>
                              {displayFindings.slice(0, visibleCount).map((f) => renderFindingCard(f))}
                              {displayFindings.length > visibleCount && (
                                <div className="text-center pt-2">
                                  <button
                                    type="button"
                                    onClick={() => setVisibleCount((prev) => prev + 50)}
                                    className="px-4 py-2 rounded-sm border border-outline-variant bg-white text-primary text-[13px] font-semibold hover:bg-surface-container-low cursor-pointer"
                                  >
                                    Show 50 more findings ({visibleCount} / {displayFindings.length} shown)
                                  </button>
                                </div>
                              )}

                              {bulkRuleGroups.length > 0 && (
                                <div className="border-t border-outline-variant pt-4 mt-4 space-y-2.5">
                                  <h3 className="text-[14px] font-semibold text-primary">
                                    Grouped Chainage Guard &amp; Bulk Rule Evaluations ({bulkRuleGroups.length} groups,{' '}
                                    {bulkRuleGroups.reduce((acc, g) => acc + g.items.length, 0)} items)
                                  </h3>
                                  {bulkRuleGroups.map((grp) => {
                                    const isExpanded = Boolean(expandedRuleGroups[grp.key]);
                                    return (
                                      <div
                                        key={grp.key}
                                        className="border border-outline-variant rounded bg-surface-container-low p-3 space-y-2"
                                      >
                                        <div className="flex flex-wrap items-center justify-between gap-2">
                                          <div className="space-y-0.5">
                                            <div className="flex flex-wrap items-center gap-2">
                                              <span className="px-2 py-0.5 rounded-sm border text-[11px] font-bold bg-white text-primary border-outline-variant">
                                                {grp.groupKind}
                                              </span>
                                              <span className="text-[13px] font-semibold text-primary">
                                                {grp.label} ({grp.items.length} items)
                                              </span>
                                            </div>
                                            {grp.sampleSummary && (
                                              <div className="text-[11.5px] text-on-surface-variant">
                                                Locations: {grp.sampleSummary}
                                              </div>
                                            )}
                                          </div>
                                          <div className="flex flex-wrap gap-2">
                                            <button
                                              type="button"
                                              disabled={busy}
                                              onClick={() =>
                                                void handleBulkDecision(
                                                  grp.items.map((x) => x.finding_id),
                                                  'confirm',
                                                  grp.groupKind
                                                )
                                              }
                                              className="px-3 py-1 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                                            >
                                              Confirm All ({grp.items.length})
                                            </button>
                                            <button
                                              type="button"
                                              disabled={busy}
                                              onClick={() =>
                                                void handleBulkDecision(
                                                  grp.items.map((x) => x.finding_id),
                                                  'dismiss',
                                                  grp.groupKind
                                                )
                                              }
                                              className="px-3 py-1 rounded-sm border border-error/40 bg-error-container/30 text-error text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                                            >
                                              Decline All ({grp.items.length})
                                            </button>
                                            <button
                                              type="button"
                                              onClick={() =>
                                                setExpandedRuleGroups((prev) => ({
                                                  ...prev,
                                                  [grp.key]: !prev[grp.key],
                                                }))
                                              }
                                              className="px-3 py-1 rounded-sm border border-outline-variant bg-white text-primary text-[12px] font-semibold cursor-pointer"
                                            >
                                              {isExpanded ? 'Hide items' : `Inspect ${grp.items.length} items`}
                                            </button>
                                          </div>
                                        </div>
                                        {isExpanded && (
                                          <div className="space-y-2 pt-2 border-t border-outline-variant">
                                            {grp.items.slice(0, 50).map((f) => renderFindingCard(f))}
                                          </div>
                                        )}
                                      </div>
                                    );
                                  })}
                                </div>
                              )}

                              {excelErrorGroups.length > 0 && (
                                <div className="border-t border-outline-variant pt-4 mt-4 space-y-2.5">
                                  <h3 className="text-[14px] font-semibold text-primary">
                                    Cached Spreadsheet Formula Errors — Grouped by Sheet ({excelErrorGroups.length} groups,{' '}
                                    {excelErrorGroups.reduce((acc, g) => acc + g.items.length, 0)} cells)
                                  </h3>
                                  {excelErrorGroups.map((grp) => {
                                    const isExpanded = Boolean(expandedExcelGroups[grp.key]);
                                    return (
                                      <div
                                        key={grp.key}
                                        className="border border-outline-variant rounded bg-surface-container-low p-3 space-y-2"
                                      >
                                        <div className="flex flex-wrap items-center justify-between gap-2">
                                          <div className="space-y-0.5">
                                            <div className="flex flex-wrap items-center gap-2">
                                              <span className="px-2 py-0.5 rounded-sm border text-[11px] font-bold uppercase bg-white text-primary border-outline-variant">
                                                {grp.token}
                                              </span>
                                              <span className="text-[13px] font-semibold text-primary">
                                                {grp.sheet} ({grp.items.length} cells)
                                              </span>
                                              <span className="text-[12px] text-on-surface-variant">
                                                {grp.workbook}
                                              </span>
                                            </div>
                                            <div className="font-mono text-[11px] text-on-surface-variant">
                                              Sample cells: {grp.samples.join(', ')}
                                              {grp.items.length > grp.samples.length
                                                ? ` (+${grp.items.length - grp.samples.length} more)`
                                                : ''}
                                            </div>
                                          </div>
                                          <div className="flex flex-wrap gap-2">
                                            <button
                                              type="button"
                                              disabled={busy}
                                              onClick={() =>
                                                void handleBulkDecision(
                                                  grp.items.map((x) => x.finding_id),
                                                  'confirm',
                                                  grp.sheet
                                                )
                                              }
                                              className="px-3 py-1 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                                            >
                                              Confirm All ({grp.items.length})
                                            </button>
                                            <button
                                              type="button"
                                              disabled={busy}
                                              onClick={() =>
                                                void handleBulkDecision(
                                                  grp.items.map((x) => x.finding_id),
                                                  'dismiss',
                                                  grp.sheet
                                                )
                                              }
                                              className="px-3 py-1 rounded-sm border border-error/40 bg-error-container/30 text-error text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                                            >
                                              Decline All ({grp.items.length})
                                            </button>
                                            <button
                                              type="button"
                                              onClick={() =>
                                                setExpandedExcelGroups((prev) => ({
                                                  ...prev,
                                                  [grp.key]: !prev[grp.key],
                                                }))
                                              }
                                              className="px-3 py-1 rounded-sm border border-outline-variant bg-white text-primary text-[12px] font-semibold cursor-pointer"
                                            >
                                              {isExpanded ? 'Hide cells' : `Inspect ${grp.items.length} cells`}
                                            </button>
                                          </div>
                                        </div>
                                        {isExpanded && (
                                          <div className="space-y-2 pt-2 border-t border-outline-variant">
                                            {grp.items.slice(0, 50).map((f) => renderFindingCard(f))}
                                          </div>
                                        )}
                                      </div>
                                    );
                                  })}
                                </div>
                              )}
                            </>
                          );
                        })()}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {/* VIEW 5: MULTI-AGENT PIPELINE & DATA FLOW */}
        {workspaceMode === 'agents' && (
          <section className="space-y-4">
            <div className="bg-surface border border-outline-variant rounded p-4 sm:p-5 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-[16px] font-semibold text-primary flex items-center gap-2">
                  <Layers className="w-4 h-4 text-secondary" aria-hidden="true" />
                  <span>
                    Multi-Agent Pipeline &amp; Data Flow
                    {activeRun ? ` — ${activeRun.project_name || 'Active Run'}` : ''}
                  </span>
                </h2>
                <p className="text-[12.5px] text-on-surface-variant mt-0.5">
                  {activeRunId
                    ? `Live local execution state (${
                        pipelineStatus?.stage ? humanizeEnum(String(pipelineStatus.stage)) : 'Queued / Idle'
                      }${
                        pipelineStatus?.files_total
                          ? ` • ${String(pipelineStatus.files_done ?? 0)}/${String(pipelineStatus.files_total)} files`
                          : ''
                      }).`
                    : 'No active DPR run selected — showing end-to-end local multi-agent architecture.'}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {activeRunId && (
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void refreshRunData(activeRunId)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant bg-white text-[12px] font-semibold text-primary hover:bg-surface-container-low cursor-pointer disabled:opacity-50"
                    >
                      <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>Refresh Status</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setWorkspaceMode('review');
                        setReviewSubTab('pending');
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer"
                    >
                      <span>Open Review &amp; Fails</span>
                      <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </>
                )}
                {!activeRunId && (
                  <button
                    type="button"
                    onClick={() => {
                      setWorkspaceMode('setup');
                      setStep(1);
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer"
                  >
                    <Upload className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Upload &amp; Start Run</span>
                  </button>
                )}
              </div>
            </div>

            <AgentWorkflowFlowView
              mode={activeRunId ? 'live' : 'architecture'}
              pipelineStatus={pipelineStatus}
              files={files}
              filesCount={files.length}
              findingsCount={findings.length}
              judgementCount={judgementItems.length}
              reviewedCount={decisionBucketCounts.confirmed + decisionBucketCounts.declined}
            />
          </section>
        )}
      </main>

      <FloatingChatbot
        api={api}
        runId={activeRunId || null}
        projectName={activeRun?.project_name}
        onJumpToFinding={jumpToFinding}
      />
    </div>
  );
};

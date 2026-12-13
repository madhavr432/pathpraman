import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  Download,
  FileText,
  FolderOpen,
  Image as ImageIcon,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  Route as RoadIcon,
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
  type Row,
  type RulebookResponse,
  type Run,
  type RunSummary,
} from '../api';

interface DprReviewWorkbenchProps {
  api: Api;
  user: AuthUser | null;
  onBackToHome: () => void;
  onSignOut: () => void;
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

function severityBadgeClass(severity?: string): string {
  const s = (severity || '').toLowerCase();
  if (s === 'critical') return 'bg-error-container text-error border-error/30';
  if (s === 'major') return 'bg-warning-container text-warning border-warning/30';
  if (s === 'minor') return 'bg-surface-container-high text-primary border-outline-variant';
  return 'bg-surface-container-low text-on-surface-variant border-outline-variant';
}

export const DprReviewWorkbench: React.FC<DprReviewWorkbenchProps> = ({
  api,
  user,
  onBackToHome,
  onSignOut,
}) => {
  const [step, setStep] = useState<StepId>(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Run management
  const [runs, setRuns] = useState<Run[]>([]);
  const [activeRunId, setActiveRunId] = useState('');
  const [newProjectName, setNewProjectName] = useState('');
  const [newPackageMode, setNewPackageMode] = useState<'Unknown' | 'HAM' | 'EPC'>('Unknown');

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
  const [optOcr, setOptOcr] = useState(true);
  const [optSemantic, setOptSemantic] = useState(true);
  const [optHygiene, setOptHygiene] = useState(true);
  const [optCadVlm, setOptCadVlm] = useState(false);
  const [optSeedRules, setOptSeedRules] = useState(true);
  const [job, setJob] = useState<Job | null>(null);
  const [pipelineStatus, setPipelineStatus] = useState<Row | null>(null);

  // Step 5: Findings & Exports
  const [findings, setFindings] = useState<Finding[]>([]);
  const [comparisons, setComparisons] = useState<Row[]>([]);
  const [severityFilter, setSeverityFilter] = useState<string>('all');
  const [decisionComment, setDecisionComment] = useState('');
  const [cropUrls, setCropUrls] = useState<Record<string, string>>({});
  const [cropErrors, setCropErrors] = useState<Record<string, string>>({});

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
    Promise.all([api.runs(), api.rulebook()])
      .then(([runList, rb]) => {
        if (cancelled) return;
        setRuns(runList);
        setRulebook(rb);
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
    const [fileList, compList, sum, reqs, findList, compRows] = await Promise.all([
      api.files(runId),
      api.completeness(runId).catch(() => [] as CompletenessItem[]),
      api.summary(runId).catch(() => null),
      api.requirements(runId).catch(() => [] as Row[]),
      api.findings(runId).catch(() => [] as Finding[]),
      api.comparisons(runId).catch(() => [] as Row[]),
    ]);
    setFiles(fileList);
    setSelectedFileIds(fileList.map((f) => f.file_id));
    setCompleteness(compList);
    setSummary(sum);
    setSavedRequirements(reqs);
    setFindings(findList);
    setComparisons(compRows);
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

  async function selectRun(runId: string) {
    setActiveRunId(runId);
    setJob(null);
    setUploadReport('');
    setExtractOutputs({});
    if (!runId) {
      setFiles([]);
      setCompleteness([]);
      setSummary(null);
      setFindings([]);
      setComparisons([]);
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
    const created = await api.create(name, newPackageMode);
    const updatedRuns = await api.runs();
    setRuns(updatedRuns);
    setActiveRunId(created.run_id);
    setNewProjectName('');
    return created.run_id;
  }

  // Poll active pipeline job
  useEffect(() => {
    if (!activeRunId || !job || !['queued', 'running'].includes(job.status)) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      Promise.all([
        api.job(activeRunId, job.job_id),
        api.pipelineStatus(activeRunId).catch(() => null),
      ])
        .then(async ([updatedJob, pStatus]) => {
          if (cancelled) return;
          setJob(updatedJob);
          if (pStatus) setPipelineStatus(pStatus);
          if (!['queued', 'running'].includes(updatedJob.status)) {
            await refreshRunData(activeRunId);
          }
        })
        .catch(() => {
          if (!cancelled) setError('Job polling interrupted. Click Refresh Status to check.');
        });
    }, 2500);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [api, activeRunId, job]);

  // Cleanup crop object URLs
  useEffect(() => {
    return () => {
      Object.values(cropUrls).forEach((url) => URL.revokeObjectURL(url));
    };
  }, [cropUrls]);

  const unreadableFiles = useMemo(
    () =>
      files.filter(
        (f) =>
          ['failed', 'protected', 'error', 'uncertain'].includes(
            String(f.ingestion_status || '').toLowerCase()
          ) || Boolean(f.error_message)
      ),
    [files]
  );

  const missingCompleteness = useMemo(
    () =>
      completeness.filter((c) =>
        ['missing', 'blank'].includes(String(c.effective_status || c.status || '').toLowerCase())
      ),
    [completeness]
  );

  const filteredFindings = useMemo(() => {
    if (severityFilter === 'all') return findings;
    return findings.filter((f) => String(f.severity || '').toLowerCase() === severityFilter);
  }, [findings, severityFilter]);

  const severityCounts = useMemo(() => {
    const counts: Record<string, number> = { critical: 0, major: 0, minor: 0, advisory: 0 };
    for (const f of findings) {
      const s = String(f.severity || 'advisory').toLowerCase();
      counts[s] = (counts[s] || 0) + 1;
    }
    return counts;
  }, [findings]);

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

  async function handleLoadCrop(findingId: string) {
    if (!activeRunId) return;
    setCropErrors((prev) => ({ ...prev, [findingId]: '' }));
    try {
      const blob = await api.fetchBlob(
        `${runPath(activeRunId)}/findings/${encodeURIComponent(findingId)}/crop`
      );
      const url = URL.createObjectURL(blob);
      setCropUrls((prev) => ({ ...prev, [findingId]: url }));
    } catch (e) {
      setCropErrors((prev) => ({
        ...prev,
        [findingId]: e instanceof Error ? e.message : 'Evidence crop unavailable for this finding.',
      }));
    }
  }

  async function handleDecision(findingId: string, decision: 'confirm' | 'dismiss' | 'needs_info') {
    if (!activeRunId) return;
    await runAction(async () => {
      await api.decide(activeRunId, findingId, decision, decisionComment.trim());
      setDecisionComment('');
      await refreshRunData(activeRunId);
      setNotice(`Recorded decision "${decision}" for finding.`);
    });
  }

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
                  Advisory engineering validation — human sign-off required
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Select existing DPR review run"
              value={activeRunId}
              disabled={busy}
              onChange={(e) => void selectRun(e.target.value)}
              className="bg-primary-navy-soft text-on-primary border border-on-primary/25 rounded-sm px-3 py-1.5 text-[12px] max-w-[240px]"
            >
              <option value="">New DPR Review Run</option>
              {runs.map((r) => (
                <option key={r.run_id} value={r.run_id}>
                  {r.project_name || r.run_id}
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

        {/* 5-Step Flow Bar */}
        <nav
          aria-label="DPR Review workflow steps"
          className="bg-surface text-on-surface border-b border-outline-variant"
        >
          <div className="max-w-[1440px] mx-auto px-4 sm:px-6 flex overflow-x-auto gap-1 py-2">
            {STEPS.map((s) => {
              const active = step === s.id;
              return (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setStep(s.id)}
                  className={`px-3 py-2 rounded-sm text-[12px] sm:text-[13px] font-semibold whitespace-nowrap transition-colors cursor-pointer ${
                    active
                      ? 'bg-primary text-on-primary'
                      : 'text-on-surface-variant hover:bg-surface-container-low'
                  }`}
                >
                  <span className="hidden md:inline">{s.label}</span>
                  <span className="md:hidden">{s.id}. {s.shortLabel}</span>
                </button>
              );
            })}
          </div>
        </nav>
      </header>

      <main className="flex-1 max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-6 space-y-5">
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

        {/* Active Run Creation Bar when no run is selected */}
        {!activeRunId && (
          <section className="bg-surface border border-outline-variant rounded p-4 space-y-3">
            <h2 className="text-[15px] font-semibold text-primary">Create or Select a DPR Review Run</h2>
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
        {step === 1 && (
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
        {step === 2 && (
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
        {step === 3 && (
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
                            {c.category} — {c.required_document}
                          </span>{' '}
                          ({c.effective_status || c.status})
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
                      <th className="p-2.5">Status</th>
                      <th className="p-2.5 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-outline-variant bg-white">
                    {files.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="p-4 text-center text-on-surface-variant">
                          No files registered in this run yet. Upload files in Step 2.
                        </td>
                      </tr>
                    ) : (
                      files.map((f) => {
                        const ext = String(f.extension || '').toLowerCase();
                        const isRasterFile = ext === 'tif' || ext === 'tiff';
                        return (
                          <tr key={f.file_id}>
                            <td className="p-2.5 font-medium text-primary">
                              {f.original_name || f.filename || f.file_id}
                            </td>
                            <td className="p-2.5 uppercase font-mono text-[11px]">{ext || '—'}</td>
                            <td className="p-2.5">{formatBytes(f.size_bytes)}</td>
                            <td className="p-2.5">
                              <span className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px]">
                                {f.ingestion_status || 'queued'}
                              </span>
                            </td>
                            <td className="p-2.5 text-right">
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
                    {Object.entries(extractOutputs).map(([fid, out]) => (
                      <div key={fid} className="p-2.5 bg-white border border-outline-variant rounded">
                        <div className="font-semibold text-primary">File {fid}: {String(out.status || 'extracted')}</div>
                        <pre className="mt-1 whitespace-pre-wrap break-all text-[11px] text-on-surface-variant">
                          {JSON.stringify(out, null, 2)}
                        </pre>
                      </div>
                    ))}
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
        {step === 4 && (
          <section className="bg-surface border border-outline-variant rounded p-5 space-y-4">
            <div>
              <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
                <Play className="w-5 h-5 text-secondary" aria-hidden="true" />
                <span>Step 4: Run Existing Backend Validations</span>
              </h2>
              <p className="text-[13px] text-on-surface-variant mt-1">
                Executes the local <code>MasterPipeline</code> job (<code>/api/runs/&#123;run_id&#125;/jobs/pipeline</code>) on selected files.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="border border-outline-variant rounded p-4 space-y-3 bg-background">
                <h3 className="text-[14px] font-semibold text-primary">Pipeline Options</h3>
                <label className="block text-[13px]">
                  <span className="font-medium">Audit Profile</span>
                  <select
                    value={auditProfile}
                    onChange={(e) => setAuditProfile(e.target.value as 'full_dpr' | 'standard')}
                    className="mt-1 w-full border border-outline-variant rounded-sm px-3 py-2 bg-white text-[13px]"
                  >
                    <option value="full_dpr">full_dpr (Master DPR Pipeline)</option>
                    <option value="standard">standard (Lightweight Extraction & Rules)</option>
                  </select>
                </label>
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
              <div className="border border-outline-variant rounded p-4 bg-surface-container-low space-y-2 text-[13px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-primary flex items-center gap-2">
                    {jobRunning && <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />}
                    <span>Job Status: {job.status}</span>
                  </div>
                  <span className="font-mono text-[11px] text-on-surface-variant">{job.job_id}</span>
                </div>
                {job.error && <div className="text-error text-[12px]">{job.error}</div>}
                {pipelineStatus && (
                  <pre className="text-[11px] bg-white border border-outline-variant rounded p-2.5 overflow-x-auto">
                    {JSON.stringify(pipelineStatus, null, 2)}
                  </pre>
                )}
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
                  onClick={() => setStep(5)}
                  className="inline-flex items-center gap-2 px-5 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
                >
                  <span>View Findings & Export</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>
            </div>
          </section>
        )}

        {/* STEP 5: Evidence-Linked Findings & PDF/JSON Exports */}
        {step === 5 && (
          <section className="space-y-5">
            <div className="bg-surface border border-outline-variant rounded p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
                    <ClipboardCheck className="w-5 h-5 text-secondary" aria-hidden="true" />
                    <span>Step 5: Evidence-Linked Findings & Audit Exports</span>
                  </h2>
                  <p className="text-[13px] text-on-surface-variant mt-1">
                    Review backend findings, inspect source evidence crops, record officer decisions, and export PDF/JSON dossiers.
                  </p>
                </div>

                {activeRunId && (
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void runAction(() =>
                          api.download(`${runPath(activeRunId)}/export/pdf`, `run_${activeRunId}_findings.pdf`)
                        )
                      }
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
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
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-sm border border-outline-variant bg-white text-primary text-[13px] font-semibold cursor-pointer"
                    >
                      <Download className="w-4 h-4" aria-hidden="true" />
                      <span>Export JSON</span>
                    </button>
                  </div>
                )}
              </div>

              {/* Severity Filter Chips */}
              <div className="flex flex-wrap gap-2">
                {(['all', 'critical', 'major', 'minor', 'advisory'] as const).map((sev) => (
                  <button
                    key={sev}
                    type="button"
                    onClick={() => setSeverityFilter(sev)}
                    className={`px-3 py-1 rounded-sm text-[12px] font-semibold border cursor-pointer ${
                      severityFilter === sev
                        ? 'bg-primary text-on-primary border-primary'
                        : 'bg-white text-primary border-outline-variant'
                    }`}
                  >
                    {sev.toUpperCase()} ({sev === 'all' ? findings.length : severityCounts[sev] || 0})
                  </button>
                ))}
              </div>

              <input
                type="text"
                placeholder="Optional officer review comment for Confirm / Dismiss / Needs Info..."
                value={decisionComment}
                onChange={(e) => setDecisionComment(e.target.value)}
                className="w-full border border-outline-variant rounded-sm px-3 py-2 text-[13px] bg-white"
              />

              {/* Findings List */}
              {filteredFindings.length === 0 ? (
                <div className="border border-outline-variant rounded p-6 text-center text-[13px] text-on-surface-variant bg-background">
                  No findings returned for this filter. Run backend validation in Step 4 or adjust the severity filter.
                </div>
              ) : (
                <div className="space-y-3">
                  {filteredFindings.map((f) => (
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
                              {f.domain}
                            </span>
                          )}
                          {f.tier && (
                            <span className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px]">
                              Tier {f.tier}
                            </span>
                          )}
                          <span className="text-[12px] font-semibold text-secondary">
                            Status: {f.review_status}
                          </span>
                        </div>
                        <span className="font-mono text-[11px] text-on-surface-variant">{f.finding_id}</span>
                      </div>

                      <div className="text-[14px] font-semibold text-primary">
                        {String(f.title || f.rule_or_method || f.description || f.message || 'Finding')}
                      </div>
                      {(f.description || f.message) && (
                        <p className="text-[13px] text-on-surface-variant">
                          {String(f.description || f.message)}
                        </p>
                      )}
                      {f.source_locator && (
                        <div className="text-[12px] font-mono text-primary bg-surface-container-low px-2.5 py-1.5 rounded">
                          Evidence Locator: {f.source_locator} {f.file_id ? `(File: ${f.file_id})` : ''}
                        </div>
                      )}

                      {cropUrls[f.finding_id] && (
                        <div className="border border-outline-variant rounded p-2 bg-background">
                          <img
                            src={cropUrls[f.finding_id]}
                            alt={`Evidence crop for ${f.finding_id}`}
                            className="max-h-72 object-contain mx-auto"
                          />
                        </div>
                      )}
                      {cropErrors[f.finding_id] && (
                        <p className="text-[12px] text-on-surface-variant">{cropErrors[f.finding_id]}</p>
                      )}

                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        {(['confirm', 'dismiss', 'needs_info'] as const).map((dec) => (
                          <button
                            key={dec}
                            type="button"
                            disabled={busy}
                            onClick={() => void handleDecision(f.finding_id, dec)}
                            className="px-3 py-1 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                          >
                            {dec === 'needs_info' ? 'Needs Info' : dec.charAt(0).toUpperCase() + dec.slice(1)}
                          </button>
                        ))}
                        <button
                          type="button"
                          onClick={() => void handleLoadCrop(f.finding_id)}
                          className="inline-flex items-center gap-1.5 px-3 py-1 rounded-sm border border-outline-variant text-[12px] font-semibold cursor-pointer"
                        >
                          <ImageIcon className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>View Evidence Crop</span>
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}

              {/* Cross-Document Comparisons */}
              {comparisons.length > 0 && (
                <div className="border-t border-outline-variant pt-4 space-y-2">
                  <h3 className="text-[14px] font-semibold text-primary">
                    Cross-Document Comparisons ({comparisons.length})
                  </h3>
                  <div className="space-y-2 text-[12px]">
                    {comparisons.map((c, idx) => (
                      <details key={idx} className="border border-outline-variant rounded p-2.5 bg-background">
                        <summary className="cursor-pointer font-semibold text-primary">
                          {String(c.comparison_id || c.rule_or_method || `Comparison ${idx + 1}`)}
                        </summary>
                        <pre className="mt-2 whitespace-pre-wrap break-all text-[11px]">
                          {JSON.stringify(c, null, 2)}
                        </pre>
                      </details>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex justify-between pt-2">
                <button
                  type="button"
                  onClick={() => setStep(4)}
                  className="px-4 py-2 rounded-sm border border-outline-variant text-[13px] font-semibold cursor-pointer"
                >
                  ← Back to Validations
                </button>
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  );
};

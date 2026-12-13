import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  Calculator,
  ExternalLink,
  EyeOff,
  FileSpreadsheet,
  Loader2,
  ScanText,
  Table2,
} from 'lucide-react';
import type { Api, RunDiagnosticsResponse, SheetPreview } from '../api';
import { formatShortFindingRef, humanizeEnum } from '../utils/formatters';
import { AuthBlobImage } from './AuthBlobImage';
import { FindingEvidencePanel, SheetMiniTable } from './FindingEvidencePanel';

type DiagBucket = 'ocr' | 'excel' | 'calc' | 'ai' | 'unprocessed';

interface RunDiagnosticsViewProps {
  api: Api;
  runId: string;
  onJumpToFinding?: (findingId: string) => void;
  onBulkChanged?: () => Promise<void> | void;
}

export const RunDiagnosticsView: React.FC<RunDiagnosticsViewProps> = ({
  api,
  runId,
  onJumpToFinding,
  onBulkChanged,
}) => {
  const [bucket, setBucket] = useState<DiagBucket>('ocr');
  const [diag, setDiag] = useState<RunDiagnosticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [sheetPreviews, setSheetPreviews] = useState<Record<string, SheetPreview>>({});
  const [loadingSheetKey, setLoadingSheetKey] = useState<string>('');
  const [expandedCalcId, setExpandedCalcId] = useState<string>('');
  const [selectedCadPage, setSelectedCadPage] = useState<Record<string, number>>({});
  const [bulkBusyKey, setBulkBusyKey] = useState<string>('');
  const [bulkMsg, setBulkMsg] = useState<string>('');

  async function handleBulkExcel(
    groupKey: string,
    findingIds: string[],
    decision: 'confirm' | 'dismiss',
    sheetLabel: string
  ) {
    if (!findingIds.length) return;
    setBulkBusyKey(groupKey);
    setBulkMsg('');
    setError('');
    try {
      const res = await api.bulkDecide(
        runId,
        findingIds,
        decision,
        `Bulk ${decision === 'dismiss' ? 'declined' : 'confirmed'} on Excel sheet ${sheetLabel}`
      );
      setBulkMsg(
        `${decision === 'dismiss' ? 'Declined' : 'Confirmed'} ${res.updated_count} cell finding(s) in sheet "${sheetLabel}".`
      );
      if (onBulkChanged) await onBulkChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Bulk update failed');
    } finally {
      setBulkBusyKey('');
    }
  }

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    api
      .diagnostics(runId)
      .then((res) => {
        if (!cancelled) setDiag(res);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : 'Unable to load diagnostics');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api, runId]);

  async function handleLoadSheet(fileId: string, sheetName: string, cell?: string) {
    const key = `${fileId}::${sheetName}::${cell || ''}`;
    setLoadingSheetKey(key);
    try {
      const prev = await api.sheetPreview(runId, fileId, sheetName, cell);
      setSheetPreviews((m) => ({ ...m, [key]: prev }));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load Excel sheet preview');
    } finally {
      setLoadingSheetKey('');
    }
  }

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-[13px] text-on-surface-variant p-6 bg-white border border-outline-variant rounded">
        <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />
        <span>Loading OCR fails, Excel errors, calculation issues, AI fails, and unprocessed pages...</span>
      </div>
    );
  }

  if (error && !diag) {
    return (
      <div className="p-4 border border-error/30 bg-error-container/30 text-error text-[13px] rounded">
        {error}
      </div>
    );
  }

  if (!diag) return null;

  const s = diag.summary;
  const buckets: Array<{ id: DiagBucket; label: string; count: number; icon: React.ReactNode }> = [
    { id: 'ocr', label: 'OCR Fails / Unverified', count: s.ocr_fails_count, icon: <ScanText className="w-4 h-4" /> },
    { id: 'excel', label: 'Excel Fails', count: s.excel_fail_cells, icon: <FileSpreadsheet className="w-4 h-4" /> },
    { id: 'calc', label: 'Calculation Issues', count: s.calculation_issues_count, icon: <Calculator className="w-4 h-4" /> },
    { id: 'ai', label: 'AI Fails / Deferred', count: s.ai_fails_count, icon: <Bot className="w-4 h-4" /> },
    { id: 'unprocessed', label: 'Unprocessed (With Images)', count: s.unprocessed_items_count, icon: <EyeOff className="w-4 h-4" /> },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {buckets.map((b) => (
          <button
            key={b.id}
            type="button"
            onClick={() => setBucket(b.id)}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-sm text-[12px] font-semibold border cursor-pointer ${
              bucket === b.id
                ? 'bg-primary text-on-primary border-primary'
                : 'bg-white text-primary border-outline-variant hover:bg-surface-container-low'
            }`}
          >
            {b.icon}
            <span>{b.label}</span>
            <span className="px-1.5 py-0.5 rounded bg-black/10 text-[11px]">{b.count}</span>
          </button>
        ))}
      </div>

      {error && (
        <div className="p-2.5 border border-error/30 bg-error-container/30 text-error text-[12px] rounded">
          {error}
        </div>
      )}

      {/* 1. OCR Fails / Unverified */}
      {bucket === 'ocr' && (
        <div className="space-y-3">
          {diag.ocr_fails.length === 0 ? (
            <div className="p-4 border border-outline-variant rounded bg-background text-[13px] text-on-surface-variant">
              No OCR failures or scanned-page OCR warnings in this run (deferred OCR pages: {s.ocr_pages_deferred}).
            </div>
          ) : (
            diag.ocr_fails.map((item, idx) => (
              <div key={idx} className="border border-outline-variant rounded p-4 bg-white space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-semibold text-[14px] text-primary">{item.location_label}</div>
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded-sm bg-warning-container text-warning border border-warning/30 text-[11px] font-bold">
                      {item.tag}
                    </span>
                    <span className="text-[12px] text-on-surface-variant">{item.line_count} OCR lines</span>
                  </div>
                </div>
                {item.error_message && (
                  <p className="text-[12px] text-error">Error: {item.error_message}</p>
                )}
                {item.sample_text && (
                  <blockquote className="text-[12px] bg-background border-l-4 border-warning px-3 py-2 text-on-surface-variant">
                    {item.sample_text}
                  </blockquote>
                )}
                {item.image_url && (
                  <AuthBlobImage api={api} src={item.image_url} alt={`OCR page ${item.location_label}`} />
                )}
                {item.pdf_url && (
                  <button
                    type="button"
                    onClick={() => void api.openPdfInNewTab(item.pdf_url!, item.page_number)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                  >
                    <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Open Full DPR PDF{item.page_number ? ` (Page ${item.page_number})` : ''}</span>
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {/* 2. Excel Fails */}
      {bucket === 'excel' && (
        <div className="space-y-3">
          {bulkMsg && (
            <div className="p-2.5 border border-secondary/40 bg-surface text-primary text-[12px] rounded font-medium">
              {bulkMsg}
            </div>
          )}
          {diag.excel_fails.length === 0 ? (
            <div className="p-4 border border-outline-variant rounded bg-background text-[13px] text-on-surface-variant">
              No cached Excel formula errors (#REF!, #N/A, #DIV/0!) found in this run.
            </div>
          ) : (
            diag.excel_fails.map((grp, idx) => {
              const sampleCell = grp.sample_cells[0] || '';
              const key = `${grp.file_id}::${grp.sheet_name}::${sampleCell}`;
              const preview = sheetPreviews[key];
              const isBulkBusy = bulkBusyKey === key;
              return (
                <div key={idx} className="border border-outline-variant rounded p-4 bg-white space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="px-2 py-0.5 rounded-sm bg-error-container text-error border border-error/30 text-[11px] font-bold">
                          {grp.error_token}
                        </span>
                        <span className="text-[14px] font-semibold text-primary">{grp.location_label}</span>
                      </div>
                      <div className="text-[12px] font-mono text-on-surface-variant mt-1">
                        {grp.count} failing cell(s) &middot; Samples: {grp.sample_cells.join(', ')}
                      </div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {grp.finding_ids.length > 0 && (
                        <>
                          <button
                            type="button"
                            disabled={isBulkBusy}
                            onClick={() => void handleBulkExcel(key, grp.finding_ids, 'confirm', grp.sheet_name)}
                            className="px-3 py-1.5 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                          >
                            {isBulkBusy ? 'Updating...' : `Confirm All (${grp.finding_ids.length})`}
                          </button>
                          <button
                            type="button"
                            disabled={isBulkBusy}
                            onClick={() => void handleBulkExcel(key, grp.finding_ids, 'dismiss', grp.sheet_name)}
                            className="px-3 py-1.5 rounded-sm border border-error/40 bg-error-container/30 text-error text-[12px] font-semibold cursor-pointer disabled:opacity-50"
                          >
                            Decline All ({grp.finding_ids.length})
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        disabled={loadingSheetKey === key}
                        onClick={() => void handleLoadSheet(grp.file_id, grp.sheet_name, sampleCell)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                      >
                        <Table2 className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>{loadingSheetKey === key ? 'Loading...' : preview ? 'Reload Excel Table' : 'View Excel Table & Formula'}</span>
                      </button>
                    </div>
                  </div>
                  {preview && <SheetMiniTable preview={preview} />}
                </div>
              );
            })
          )}
        </div>
      )}

      {/* 3. Calculation Issues */}
      {bucket === 'calc' && (
        <div className="space-y-3">
          {diag.calculation_issues.length === 0 ? (
            <div className="p-4 border border-outline-variant rounded bg-background text-[13px] text-on-surface-variant">
              No cost, count, length, or engineering calculation discrepancies recorded.
            </div>
          ) : (
            diag.calculation_issues.map((c) => {
              const isOpen = expandedCalcId === c.finding_id;
              return (
                <div key={c.finding_id} className="border border-outline-variant rounded p-4 bg-white space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="px-2 py-0.5 rounded-sm bg-warning-container text-warning border border-warning/30 text-[11px] font-bold uppercase">
                        {c.severity || 'major'}
                      </span>
                      <span className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px]">
                        {humanizeEnum(c.tier || 'tier_1')}
                      </span>
                      <span className="text-[12px] font-medium text-secondary">
                        Review: {humanizeEnum(c.review_status)}
                      </span>
                    </div>
                    <span
                      title={c.finding_id}
                      className="font-mono text-[11px] text-on-surface-variant"
                    >
                      {formatShortFindingRef(c.finding_id)}
                    </span>
                  </div>
                  <div className="text-[14px] font-semibold text-primary">{c.title}</div>
                  {c.locations.length > 0 && (
                    <div className="text-[12px] text-on-surface-variant">
                      <strong>Source Locations:</strong> {c.locations.join(' vs ')}
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => setExpandedCalcId(isOpen ? '' : c.finding_id)}
                      className="px-3 py-1 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                    >
                      {isOpen ? 'Hide Source Evidence' : 'Inspect Page / Table / Paragraph'}
                    </button>
                    {onJumpToFinding && (
                      <button
                        type="button"
                        onClick={() => onJumpToFinding(c.finding_id)}
                        className="px-3 py-1 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer"
                      >
                        Review &amp; Confirm / Decline
                      </button>
                    )}
                  </div>
                  {isOpen && <FindingEvidencePanel api={api} runId={runId} findingId={c.finding_id} />}
                </div>
              );
            })
          )}
        </div>
      )}

      {/* 4. AI Fails / Deferred */}
      {bucket === 'ai' && (
        <div className="space-y-3">
          {diag.ai_fails.length === 0 ? (
            <div className="p-4 border border-outline-variant rounded bg-background text-[13px] text-on-surface-variant">
              No AI / VLM or semantic indexing failures in this run.
            </div>
          ) : (
            diag.ai_fails.map((item, idx) => (
              <div key={idx} className="border border-outline-variant rounded p-4 bg-white space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-[14px] font-semibold text-primary">{item.location_label}</div>
                  <span className="px-2 py-0.5 rounded-sm bg-error-container text-error border border-error/30 text-[11px] font-bold">
                    {item.tag}
                  </span>
                </div>
                <div className="text-[12px] text-on-surface-variant">
                  Reason: {item.reasons.join(', ')}
                </div>
                {item.image_url && (
                  <AuthBlobImage api={api} src={item.image_url} alt={`AI fail ${item.location_label}`} />
                )}
                {item.pdf_url && (
                  <button
                    type="button"
                    onClick={() => void api.openPdfInNewTab(item.pdf_url!, item.page_number)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                  >
                    <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Open Full DPR PDF{item.page_number ? ` (Page ${item.page_number})` : ''}</span>
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {/* 5. Unprocessed (UNPROCESSED tag + Images) */}
      {bucket === 'unprocessed' && (
        <div className="space-y-4">
          {diag.unprocessed.length === 0 && diag.deferred_cad_files.length === 0 ? (
            <div className="p-4 border border-outline-variant rounded bg-background text-[13px] text-on-surface-variant">
              Everything was processed — zero deferred pages, blank appendices, or unreadable files!
            </div>
          ) : (
            <>
              {diag.unprocessed.map((u, idx) => (
                <div key={idx} className="border border-warning/40 rounded p-4 bg-white space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded-sm bg-warning-container text-warning border border-warning/40 text-[11px] font-bold uppercase">
                        {u.tag}
                      </span>
                      <span className="text-[14px] font-semibold text-primary">{u.location_label}</span>
                    </div>
                    <span className="text-[11px] text-on-surface-variant uppercase">{u.kind.replace(/_/g, ' ')}</span>
                  </div>
                  <p className="text-[12px] text-on-surface-variant">{u.reason}</p>
                  {u.image_url && (
                    <AuthBlobImage api={api} src={u.image_url} alt={`Unprocessed ${u.location_label}`} />
                  )}
                  {u.pdf_url && (
                    <button
                      type="button"
                      onClick={() => void api.openPdfInNewTab(u.pdf_url!, u.page_number)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                    >
                      <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>Open Full DPR PDF{u.page_number ? ` (Page ${u.page_number})` : ''}</span>
                    </button>
                  )}
                </div>
              ))}

              {diag.deferred_cad_files.map((df) => {
                const chosenPage = selectedCadPage[df.file_id] ?? df.deferred_pages[0];
                const chosenUrl = `/api/runs/${runId}/files/${df.file_id}/pages/${chosenPage}/image?scale=0.8`;
                return (
                  <div key={df.file_id} className="border border-warning/40 rounded p-4 bg-white space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="px-2 py-0.5 rounded-sm bg-warning-container text-warning border border-warning/40 text-[11px] font-bold uppercase">
                          UNPROCESSED
                        </span>
                        <span className="text-[14px] font-semibold text-primary">
                          {df.file_name} &mdash; {df.deferred_count} CAD Sheet(s) Not Scanned
                        </span>
                      </div>
                      <AlertTriangle className="w-4 h-4 text-warning shrink-0" aria-hidden="true" />
                    </div>
                    <p className="text-[12px] text-on-surface-variant">
                      Pages {df.deferred_pages[0]}–{df.deferred_pages[df.deferred_pages.length - 1]} were skipped under balanced CAD mode. Select any unprocessed page below to preview its rendered sheet image, or switch CAD Depth to <strong>Exhaustive</strong> in Setup Step 4.
                    </p>

                    <div className="flex flex-wrap items-center gap-3">
                      <label className="text-[12px] font-medium text-primary">
                        Inspect Page:{' '}
                        <select
                          value={chosenPage}
                          onChange={(e) =>
                            setSelectedCadPage((prev) => ({
                              ...prev,
                              [df.file_id]: Number(e.target.value),
                            }))
                          }
                          className="ml-1 border border-outline-variant rounded-sm px-2 py-1 text-[12px] bg-white"
                        >
                          {df.deferred_pages.map((p) => (
                            <option key={p} value={p}>
                              Page {p} (UNPROCESSED)
                            </option>
                          ))}
                        </select>
                      </label>
                      {df.pdf_url && (
                        <button
                          type="button"
                          onClick={() => void api.openPdfInNewTab(df.pdf_url!, chosenPage)}
                          className="inline-flex items-center gap-1.5 px-3 py-1 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                        >
                          <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Open Full PDF (Page {chosenPage})</span>
                        </button>
                      )}
                    </div>

                    <AuthBlobImage
                      api={api}
                      src={chosenUrl}
                      alt={`Unprocessed CAD sheet ${df.file_name} Page ${chosenPage}`}
                    />
                  </div>
                );
              })}
            </>
          )}
        </div>
      )}
    </div>
  );
};

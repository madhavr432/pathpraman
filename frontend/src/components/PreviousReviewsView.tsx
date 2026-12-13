import React, { useEffect, useState } from 'react';
import { History, Loader2, Plus } from 'lucide-react';
import type { Api, RunOverview } from '../api';
import { humanizeEnum } from '../utils/formatters';

interface PreviousReviewsViewProps {
  api: Api;
  activeRunId?: string;
  onOpenReview: (runId: string, subTab: 'pending' | 'diagnostics') => void;
  onOpenFiles?: (runId: string) => void;
  onStartNew: () => void;
  onStartRevision?: (run: RunOverview) => void;
  onNeedSignIn?: () => void;
}

export const PreviousReviewsView: React.FC<PreviousReviewsViewProps> = ({
  api,
  activeRunId = '',
  onOpenReview,
  onOpenFiles,
  onStartNew,
  onStartRevision,
  onNeedSignIn,
}) => {
  const [runs, setRuns] = useState<RunOverview[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    api
      .runsOverview()
      .then((list) => {
        if (!cancelled) setRuns(list || []);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : 'Unable to load previous DPR reviews.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api]);

  const authError = error.toLowerCase().includes('bearer') || error.toLowerCase().includes('401');

  return (
    <section className="max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-6">
      <div className="bg-surface border border-outline-variant rounded p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[18px] font-semibold text-primary flex items-center gap-2">
              <History className="w-5 h-5 text-secondary" aria-hidden="true" />
              <span>Previous DPR Reviews ({runs.length})</span>
            </h2>
            <p className="text-[13px] text-on-surface-variant mt-1">
              Open any past DPR audit to inspect OCR/Excel/calculation/AI failures, unprocessed pages, or confirm and decline findings.
            </p>
          </div>
          <button
            type="button"
            onClick={onStartNew}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
          >
            <Plus className="w-4 h-4" aria-hidden="true" />
            <span>Start New DPR Review</span>
          </button>
        </div>

        {loading ? (
          <div className="flex items-center gap-2 text-[13px] text-on-surface-variant p-6">
            <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />
            <span>Loading saved DPR reviews...</span>
          </div>
        ) : error ? (
          <div className="p-5 border border-outline-variant rounded bg-background space-y-3 text-[13px]">
            <p className="text-error font-medium">{error}</p>
            {authError && onNeedSignIn && (
              <button
                type="button"
                onClick={onNeedSignIn}
                className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
              >
                Sign In to View Saved DPR Reviews
              </button>
            )}
          </div>
        ) : runs.length === 0 ? (
          <div className="p-8 border border-outline-variant rounded text-center bg-background space-y-3">
            <p className="text-[14px] text-primary font-semibold">No DPR review runs saved yet.</p>
            <button
              type="button"
              onClick={onStartNew}
              className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
            >
              Upload Your First DPR Package
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {runs.map((r) => (
              <div
                key={r.run_id}
                className={`border rounded p-4 bg-white space-y-3 ${
                  activeRunId === r.run_id ? 'border-primary ring-1 ring-primary' : 'border-outline-variant'
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="text-[16px] font-semibold text-primary">
                      {r.project_name || 'Untitled DPR Review'}
                    </div>
                    <div className="text-[12px] text-on-surface-variant">
                      Mode: <strong>{r.package_mode || 'Unknown'}</strong> &middot; Rev:{' '}
                      <strong>{String(r.revision_label || 'R1')}</strong> &middot; {r.file_count} files &middot;{' '}
                      {r.created_at ? new Date(r.created_at).toLocaleDateString() : ''}
                    </div>
                  </div>
                  <span className="px-2 py-0.5 rounded-sm bg-surface-container-low border border-outline-variant text-[11px] font-semibold">
                    {humanizeEnum(r.status || 'queued')}
                  </span>
                </div>

                <div className="flex flex-wrap gap-1.5 text-[11px] font-semibold">
                  <span className="px-2 py-0.5 rounded-sm bg-error-container text-error border border-error/30">
                    Critical: {r.severity_counts.critical}
                  </span>
                  <span className="px-2 py-0.5 rounded-sm bg-warning-container text-warning border border-warning/30">
                    Major: {r.severity_counts.major}
                  </span>
                  <span className="px-2 py-0.5 rounded-sm bg-surface-container-high text-primary border border-outline-variant">
                    Minor: {r.severity_counts.minor}
                  </span>
                  <span className="px-2 py-0.5 rounded-sm bg-surface-container-low text-on-surface-variant border border-outline-variant">
                    Advisory: {r.severity_counts.advisory}
                  </span>
                </div>

                <div className="text-[12px] text-on-surface-variant flex flex-wrap gap-3">
                  <span>Needs Review: <strong className="text-primary">{r.review_counts.pending}</strong></span>
                  <span>Confirmed: <strong className="text-secondary">{r.review_counts.confirmed}</strong></span>
                  <span>Declined: <strong className="text-primary">{r.review_counts.declined}</strong></span>
                  {(r.cad_deferred_pages > 0 || r.vlm_pages_deferred > 0) && (
                    <span className="text-warning font-medium">
                      Unprocessed CAD/VLM: {r.cad_deferred_pages + r.vlm_pages_deferred} pages
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => onOpenReview(r.run_id, 'pending')}
                    className="px-3 py-1.5 rounded-sm bg-primary text-on-primary text-[12px] font-semibold cursor-pointer"
                  >
                    Open Review ({r.review_counts.pending} pending)
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenReview(r.run_id, 'diagnostics')}
                    className="px-3 py-1.5 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold cursor-pointer"
                  >
                    Fails &amp; Unprocessed
                  </button>
                  {onOpenFiles && (
                    <button
                      type="button"
                      onClick={() => onOpenFiles(r.run_id)}
                      className="px-3 py-1.5 rounded-sm border border-outline-variant bg-white text-primary text-[12px] font-semibold cursor-pointer"
                    >
                      Files / Re-Run
                    </button>
                  )}
                  {onStartRevision && (
                    <button
                      type="button"
                      onClick={() => onStartRevision(r)}
                      className="px-3 py-1.5 rounded-sm border border-secondary/40 bg-secondary-container/40 text-primary text-[12px] font-semibold cursor-pointer"
                    >
                      Upload Revised DPR ({r.revision_label === 'R2' ? 'R3' : 'R2'})
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
};

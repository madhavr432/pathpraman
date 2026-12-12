import React from 'react';
import { RefreshCw, AlertCircle } from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { DprProject } from '../shared/types';

interface ProcessingMonitorViewProps {
  project: DprProject;
  onProjectUpdated: (project: DprProject) => void;
  onNavigate: (route: AppRoute) => void;
}

export const ProcessingMonitorView: React.FC<ProcessingMonitorViewProps> = ({
  project,
  onProjectUpdated,
  onNavigate,
}) => {
  const [refreshing, setRefreshing] = React.useState(false);

  const handleRefreshStatus = async () => {
    setRefreshing(true);
    try {
      const res = await fetch(`/api/projects/${project.id}/runs/advance`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        onProjectUpdated(data.project);
      }
    } finally {
      setRefreshing(false);
    }
  };

  const job = project.latestJob;

  if (!job) {
    return (
      <div className="max-w-[1440px] w-full mx-auto px-6 py-8">
        <div className="bg-surface border border-outline-variant rounded p-8 flex flex-col items-start gap-3">
          <h1 className="text-[18px] font-semibold text-on-surface">No Processing Run Active</h1>
          <p className="text-[13px] text-on-surface-variant">
            Start a validation pipeline from Document Intake to monitor extraction, OCR, semantic indexing, and engineering check stages.
          </p>
          <button
            type="button"
            onClick={() => onNavigate('intake')}
            className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
          >
            Return to Document Intake
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6">
      {/* Job Summary Header */}
      <section className="bg-surface border border-outline-variant rounded p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[18px] font-semibold text-on-surface">
              Live Processing Monitor — {job.id}
            </h1>
            <span className="px-2.5 py-0.5 rounded-sm bg-secondary-container text-on-secondary-container text-[11px] font-semibold tabular-nums">
              {job.status} • Stage {job.currentStage} of {job.totalStages}
            </span>
          </div>
          <p className="text-[13px] text-on-surface-variant">
            Real-time job stage statuses polled from backend worker. Percentages are omitted when indeterminate.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={refreshing}
            onClick={handleRefreshStatus}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-sm bg-surface text-primary border border-outline-variant hover:bg-surface-container-low text-[13px] font-semibold cursor-pointer disabled:opacity-60"
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>{job.currentStage < job.totalStages ? 'Advance / Refresh Status' : 'Refresh Status'}</span>
          </button>
          <button
            type="button"
            onClick={() => onNavigate('validation-gis')}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer"
          >
            <span>Open Validation & GIS</span>
          </button>
        </div>
      </section>

      {/* 8-Stage Pipeline Grid */}
      <section aria-label="8-stage processing pipeline" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-stretch">
        {job.stages.map((st) => {
          const isRunning = st.status === 'Running';
          const isWarning = st.status === 'Warning';
          const isCompleted = st.status === 'Completed';

          const cardCls = isRunning
            ? 'bg-primary-container border-secondary'
            : isWarning
            ? 'bg-surface border-warning/40'
            : 'bg-surface border-outline-variant';

          const badgeCls = isCompleted
            ? 'bg-success-container text-on-success-container'
            : isWarning
            ? 'bg-warning-container text-on-warning-container'
            : isRunning
            ? 'bg-secondary text-on-secondary'
            : 'bg-surface-container text-on-surface-variant';

          return (
            <article
              key={st.stageNumber}
              className={`border rounded p-3.5 flex flex-col justify-between gap-2 ${cardCls}`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className={`text-[13px] font-semibold ${isRunning ? 'text-primary' : 'text-on-surface'}`}>
                  {st.stageNumber}. {st.name}
                </span>
                <span className={`px-2 py-0.5 rounded-sm text-[11px] font-semibold shrink-0 ${badgeCls}`}>
                  {st.status}
                </span>
              </div>
              <p className={`text-[13px] ${isRunning ? 'text-on-primary-container' : 'text-on-surface-variant'}`}>
                {st.detail}
              </p>
              <span
                className={`font-mono text-[12px] tabular-nums ${
                  isWarning ? 'text-warning' : isRunning ? 'text-primary' : 'text-on-surface-variant'
                }`}
              >
                {st.durationLabel}
              </span>
            </article>
          );
        })}
      </section>

      {/* Processing Logs & Failure Alert */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-8 bg-surface border border-outline-variant rounded overflow-hidden">
          <header className="px-4 py-3 bg-surface-container-low border-b border-outline-variant flex items-center justify-between">
            <h2 className="text-[18px] font-semibold text-on-surface">Worker Execution Log</h2>
            <span className="font-mono text-[12px] text-on-surface-variant">UTC / IST</span>
          </header>
          <div className="p-4 font-mono text-[12px] flex flex-col gap-1.5 text-on-surface">
            {job.logs.map((entry, idx) => (
              <p
                key={`${entry.timestamp}-${idx}`}
                className={
                  entry.level === 'ERROR'
                    ? 'text-error'
                    : entry.level === 'WARN'
                    ? 'text-warning'
                    : 'text-on-surface'
                }
              >
                [{entry.timestamp}] {entry.level.padEnd(5, ' ')} {entry.worker}: {entry.message}
              </p>
            ))}
          </div>
        </div>

        {job.warningCallout ? (
          <aside className="lg:col-span-4 bg-error-container border border-error/25 rounded p-4 flex flex-col gap-2.5">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-5 h-5 text-error shrink-0" aria-hidden="true" />
              <h2 className="text-[18px] font-semibold text-on-error-container">
                {job.warningCallout.title}
              </h2>
            </div>
            <p className="text-[13px] text-on-error-container">{job.warningCallout.message}</p>
            <button
              type="button"
              onClick={() => onNavigate('intake')}
              className="text-left text-[12px] font-semibold text-primary hover:underline pt-1 cursor-pointer"
            >
              {job.warningCallout.actionLabel}
            </button>
          </aside>
        ) : (
          <aside className="lg:col-span-4 bg-success-container border border-success/25 rounded p-4 flex flex-col gap-2">
            <h2 className="text-[16px] font-semibold text-on-success-container">
              All Mandatory Package Inputs Present
            </h2>
            <p className="text-[13px] text-on-success-container">
              Main DPR, BOQ, KML alignment, and 3A Gazette inputs are verified for evaluation.
            </p>
          </aside>
        )}
      </section>
    </div>
  );
};

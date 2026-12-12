import React from 'react';
import { ArrowRight } from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { DprProject, Observation, ObservationReviewStatus } from '../shared/types';

interface ObservationReviewViewProps {
  project: DprProject;
  compactTables: boolean;
  selectedObservationId: string | null;
  onSelectObservation: (obsId: string) => void;
  onSelectComparison: (compId: string) => void;
  onProjectUpdated: (project: DprProject) => void;
  onNavigate: (route: AppRoute) => void;
}

export const ObservationReviewView: React.FC<ObservationReviewViewProps> = ({
  project,
  compactTables,
  selectedObservationId,
  onSelectObservation,
  onSelectComparison,
  onProjectUpdated,
  onNavigate,
}) => {
  const [severityFilter, setSeverityFilter] = React.useState('All');
  const [categoryFilter, setCategoryFilter] = React.useState('All');
  const [statusFilter, setStatusFilter] = React.useState('All');
  const [noteDraft, setNoteDraft] = React.useState('');
  const [saving, setSaving] = React.useState(false);

  const filteredObs = React.useMemo(() => {
    return project.observations.filter((o) => {
      const okSev = severityFilter === 'All' || o.severity === severityFilter;
      const okCat = categoryFilter === 'All' || o.category === categoryFilter;
      const okStat = statusFilter === 'All' || o.reviewStatus === statusFilter;
      return okSev && okCat && okStat;
    });
  }, [project.observations, severityFilter, categoryFilter, statusFilter]);

  const activeObs: Observation | null = React.useMemo(() => {
    if (filteredObs.length === 0) return null;
    return filteredObs.find((o) => o.id === selectedObservationId) || filteredObs[0];
  }, [filteredObs, selectedObservationId]);

  React.useEffect(() => {
    setNoteDraft(activeObs?.reviewerNote || '');
  }, [activeObs?.id, activeObs?.reviewerNote]);

  const handleDecision = async (reviewStatus: ObservationReviewStatus) => {
    if (!activeObs) return;
    setSaving(true);
    try {
      const res = await fetch(`/api/projects/${project.id}/observations/${activeObs.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          reviewStatus,
          reviewerNote: noteDraft,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        onProjectUpdated(data.project);
      }
    } finally {
      setSaving(false);
    }
  };

  const cellPad = compactTables ? 'py-2.5' : 'py-3.5';

  const getStatusStyle = (status: ObservationReviewStatus) => {
    switch (status) {
      case 'Confirmed Discrepancy':
        return 'bg-error-container text-on-error-container';
      case 'Clarification Requested':
        return 'bg-primary-container text-on-primary-container';
      case 'Dismissed':
        return 'bg-surface-container text-on-surface-variant';
      default:
        return 'bg-warning-container text-on-warning-container';
    }
  };

  const getShortStatusLabel = (status: ObservationReviewStatus) => {
    switch (status) {
      case 'Pending Human Review':
        return 'Pending Review';
      case 'Clarification Requested':
        return 'Clarification';
      default:
        return status;
    }
  };

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-6 grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      {/* Left 8 Columns: Observation Review Queue */}
      <section className="lg:col-span-8 bg-surface border border-outline-variant rounded overflow-hidden">
        <header className="p-4 border-b border-outline-variant flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-col gap-0.5">
            <h1 className="text-[18px] font-semibold text-on-surface">Observation Review Centre</h1>
            <p className="text-[13px] text-muted">
              Distinguish automated candidate observations from confirmed engineering discrepancies.
            </p>
          </div>
          <span className="font-mono text-[12px] text-muted tabular-nums">
            Showing {filteredObs.length} of {project.observations.length}
          </span>
        </header>

        {/* Filter Bar */}
        <div className="p-3 border-b border-outline-variant bg-surface-container-low flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by severity"
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="text-[13px] bg-surface border border-outline-variant rounded-sm px-3 py-1.5 text-on-surface"
          >
            <option value="All">Severity: All</option>
            <option value="Critical">Critical</option>
            <option value="Warning">Warning</option>
            <option value="Advisory">Advisory</option>
          </select>

          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="text-[13px] bg-surface border border-outline-variant rounded-sm px-3 py-1.5 text-on-surface"
          >
            <option value="All">Category: All</option>
            <option value="Cross-Document">Cross-Document</option>
            <option value="GIS / Alignment">GIS / Alignment</option>
            <option value="BOQ Arithmetic">BOQ Arithmetic</option>
            <option value="Compliance">Compliance</option>
          </select>

          <select
            aria-label="Filter by review status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="text-[13px] bg-surface border border-outline-variant rounded-sm px-3 py-1.5 text-on-surface"
          >
            <option value="All">Review Status: All</option>
            <option value="Pending Human Review">Pending Human Review</option>
            <option value="Confirmed Discrepancy">Confirmed Discrepancy</option>
            <option value="Clarification Requested">Clarification Requested</option>
            <option value="Dismissed">Dismissed</option>
          </select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-container-low border-b border-outline-variant">
              <tr>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">ID</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Observation Title</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Severity</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Chainage</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Review Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant">
              {filteredObs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-[13px] text-muted">
                    No observations match the selected filters.
                  </td>
                </tr>
              ) : (
                filteredObs.map((obs) => {
                  const isSelected = activeObs?.id === obs.id;
                  const sevCls =
                    obs.severity === 'Critical'
                      ? 'bg-error-container text-on-error-container'
                      : obs.severity === 'Warning'
                      ? 'bg-warning-container text-on-warning-container'
                      : 'bg-surface-container text-on-surface-variant';

                  return (
                    <tr
                      key={obs.id}
                      aria-selected={isSelected}
                      onClick={() => onSelectObservation(obs.id)}
                      className={`cursor-pointer transition-colors ${
                        isSelected ? 'bg-primary-container' : 'hover:bg-surface-container-low'
                      }`}
                    >
                      <td className={`px-3 ${cellPad} font-mono text-[12px] text-primary whitespace-nowrap`}>
                        {obs.id}
                      </td>
                      <td className={`px-3 ${cellPad}`}>
                        <div className="flex flex-col">
                          <span
                            className={`text-[14px] font-semibold ${
                              isSelected ? 'text-on-primary-container' : 'text-on-surface'
                            }`}
                          >
                            {obs.title}
                          </span>
                          <span className="text-[12px] text-on-surface-variant">{obs.sourceSummary}</span>
                        </div>
                      </td>
                      <td className={`px-3 ${cellPad} whitespace-nowrap`}>
                        <span className={`px-2 py-0.5 rounded-sm text-[11px] font-semibold ${sevCls}`}>
                          {obs.severity}
                        </span>
                      </td>
                      <td className={`px-3 ${cellPad} font-mono text-[12px] text-on-surface whitespace-nowrap`}>
                        {obs.chainage}
                      </td>
                      <td className={`px-3 ${cellPad} whitespace-nowrap`}>
                        <span className={`px-2 py-0.5 rounded-sm text-[11px] font-semibold ${getStatusStyle(obs.reviewStatus)}`}>
                          {getShortStatusLabel(obs.reviewStatus)}
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Right 4 Columns: Evidence & Reviewer Decision Panel */}
      <aside className="lg:col-span-4 bg-surface border border-outline-variant rounded p-4 flex flex-col gap-4 lg:sticky lg:top-4">
        {activeObs ? (
          <>
            <header className="border-b border-outline-variant pb-3 flex items-start justify-between gap-2">
              <div className="flex flex-col">
                <span className="font-mono text-[12px] text-primary">
                  {activeObs.id} • {activeObs.category}
                </span>
                <h2 className="text-[18px] font-semibold text-on-surface">Evidence & Decision</h2>
              </div>
              <span className={`px-2 py-0.5 rounded-sm text-[11px] font-semibold shrink-0 ${getStatusStyle(activeObs.reviewStatus)}`}>
                {getShortStatusLabel(activeObs.reviewStatus)}
              </span>
            </header>

            <div className="flex flex-col gap-3 text-[13px]">
              <div className="p-3 rounded-sm bg-surface-container-low border border-outline-variant flex flex-col gap-1">
                <span className="text-[11px] font-semibold text-on-surface-variant uppercase">Source Evidence</span>
                {activeObs.evidenceDocs.map((docLoc) => (
                  <span key={docLoc} className="font-mono text-[12px] text-primary">
                    {docLoc}
                  </span>
                ))}
                {activeObs.comparisonId ? (
                  <button
                    type="button"
                    onClick={() => {
                      onSelectComparison(activeObs.comparisonId!);
                      onNavigate('cross-doc');
                    }}
                    className="inline-flex items-center gap-1 text-left text-[12px] font-semibold text-secondary hover:underline pt-1 cursor-pointer"
                  >
                    <span>Open Split Comparison</span>
                    <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => onNavigate('cross-doc')}
                    className="inline-flex items-center gap-1 text-left text-[12px] font-semibold text-secondary hover:underline pt-1 cursor-pointer"
                  >
                    <span>Open Cross-Document Viewer</span>
                    <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                  </button>
                )}
              </div>

              <div className="p-3 rounded-sm bg-surface-container-low border border-outline-variant flex flex-col gap-1">
                <span className="text-[11px] font-semibold text-on-surface-variant uppercase">Calculation & Rule</span>
                <span className="text-[13px] text-on-surface">{activeObs.declaredDetail}</span>
                <span className="font-mono text-[12px] text-muted tabular-nums">
                  Confidence: {activeObs.confidence.toFixed(2)} (Automated Candidate)
                </span>
              </div>
            </div>

            <div className="flex flex-col gap-1">
              <label htmlFor="reviewer-note" className="text-[13px] font-semibold text-on-surface">
                Reviewer Notes
              </label>
              <textarea
                id="reviewer-note"
                rows={3}
                value={noteDraft}
                onChange={(e) => setNoteDraft(e.target.value)}
                placeholder="Record engineering justification or consultant query..."
                className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[13px] text-on-surface placeholder:text-muted focus:border-secondary focus:outline-none"
              />
            </div>

            <div className="flex flex-col gap-2 pt-2 border-t border-outline-variant">
              <button
                type="button"
                disabled={saving}
                onClick={() => handleDecision('Confirmed Discrepancy')}
                className="w-full px-3 py-2 rounded-sm bg-error text-on-error hover:bg-primary text-[13px] font-semibold cursor-pointer transition-colors disabled:opacity-60"
              >
                Confirm as Discrepancy
              </button>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => handleDecision('Clarification Requested')}
                  className="px-3 py-2 rounded-sm bg-surface text-primary border border-outline-variant hover:bg-surface-container-low text-[12px] font-semibold cursor-pointer disabled:opacity-60"
                >
                  Request Clarification
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => handleDecision('Dismissed')}
                  className="px-3 py-2 rounded-sm bg-surface text-on-surface-variant border border-outline-variant hover:bg-surface-container-low text-[12px] font-semibold cursor-pointer disabled:opacity-60"
                >
                  Dismiss
                </button>
              </div>
            </div>
          </>
        ) : (
          <div className="py-6 text-center text-[13px] text-muted">
            Select an observation row to inspect evidence and record an engineering decision.
          </div>
        )}
      </aside>
    </div>
  );
};

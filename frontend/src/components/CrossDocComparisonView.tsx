import React from 'react';
import { ArrowLeft, AlertTriangle } from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { DprProject } from '../shared/types';

interface CrossDocComparisonViewProps {
  project: DprProject;
  selectedComparisonId: string | null;
  onSelectComparison: (compId: string) => void;
  onSelectObservation: (obsId: string) => void;
  onNavigate: (route: AppRoute) => void;
}

export const CrossDocComparisonView: React.FC<CrossDocComparisonViewProps> = ({
  project,
  selectedComparisonId,
  onSelectComparison,
  onSelectObservation,
  onNavigate,
}) => {
  const [mismatchFilter, setMismatchFilter] = React.useState('All');

  const filtered = React.useMemo(() => {
    if (mismatchFilter === 'All') return project.comparisons;
    return project.comparisons.filter((c) => c.mismatchType === mismatchFilter);
  }, [project.comparisons, mismatchFilter]);

  const activeComparison = React.useMemo(() => {
    if (filtered.length === 0) return null;
    return filtered.find((c) => c.id === selectedComparisonId) || filtered[0];
  }, [filtered, selectedComparisonId]);

  const countByType = (t: string) => project.comparisons.filter((c) => c.mismatchType === t).length;

  return (
    <div className="flex flex-col flex-1">
      {/* Contextual Back Bar */}
      <nav aria-label="Breadcrumb" className="bg-surface border-b border-outline-variant text-on-surface">
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex flex-wrap items-center justify-between gap-4">
          <button
            type="button"
            onClick={() => onNavigate('observations')}
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-secondary hover:underline cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            <span>Back to Observations & Evidence</span>
          </button>
          <div className="flex items-center gap-3">
            <span className="font-mono text-[12px] text-primary">{project.code}</span>
            <span className="text-[13px] text-on-surface-variant">D11 • Cross-Document Comparison</span>
          </div>
        </div>
      </nav>

      <div className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-5">
        {!activeComparison ? (
          <section className="bg-surface border border-outline-variant rounded p-8 text-center flex flex-col items-center gap-3">
            <h1 className="text-[18px] font-semibold text-on-surface">
              No Cross-Document Comparisons Available
            </h1>
            <p className="text-[13px] text-on-surface-variant max-w-md">
              Upload at least two processed DPR artifacts (such as Main DPR PDF + BOQ XLSX) and run the validation pipeline to generate split-view discrepancy comparisons.
            </p>
            <button
              type="button"
              onClick={() => onNavigate('observations')}
              className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
            >
              Return to Observations
            </button>
          </section>
        ) : (
          <>
            {/* Comparison Filter & Mismatch Selector Bar */}
            <section className="bg-surface border border-outline-variant rounded p-4 flex flex-wrap items-center justify-between gap-4">
              <div className="flex flex-col gap-1">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h1 className="text-[18px] font-semibold text-on-surface">{activeComparison.title}</h1>
                  <span className="px-2 py-0.5 rounded-sm bg-error-container text-on-error-container text-[11px] font-semibold">
                    {activeComparison.severity} Mismatch
                  </span>
                </div>
                <p className="text-[13px] text-on-surface-variant">{activeComparison.summary}</p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Filter by mismatch type"
                  value={mismatchFilter}
                  onChange={(e) => setMismatchFilter(e.target.value)}
                  className="text-[13px] bg-surface border border-outline-variant rounded-sm px-3 py-1.5 text-on-surface focus:border-secondary"
                >
                  <option value="All">All Mismatch Types ({project.comparisons.length})</option>
                  <option value="Quantities & Counts">
                    Quantities & Counts ({countByType('Quantities & Counts')})
                  </option>
                  <option value="Costs & Totals">Costs & Totals ({countByType('Costs & Totals')})</option>
                  <option value="Chainage Bounds">Chainage Bounds ({countByType('Chainage Bounds')})</option>
                </select>

                <button
                  type="button"
                  onClick={() => {
                    onSelectObservation(activeComparison.observationId);
                    onNavigate('observations');
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer"
                >
                  <span>Review in {activeComparison.observationId}</span>
                </button>
              </div>
            </section>

            {/* Quick Comparison Pair Switcher */}
            {filtered.length > 1 && (
              <div className="flex flex-wrap items-center gap-2">
                {filtered.map((cmp) => (
                  <button
                    key={cmp.id}
                    type="button"
                    onClick={() => onSelectComparison(cmp.id)}
                    className={`px-3 py-1.5 rounded-sm border text-[12px] font-semibold cursor-pointer transition-colors ${
                      cmp.id === activeComparison.id
                        ? 'bg-primary text-on-primary border-primary'
                        : 'bg-surface text-on-surface border-outline-variant hover:bg-surface-container-low'
                    }`}
                  >
                    {cmp.observationId}: {cmp.mismatchType}
                  </button>
                ))}
              </div>
            )}

            {/* Split-View Source Document Comparison */}
            <section className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
              {/* Source Document A */}
              <article className="bg-surface border border-outline-variant rounded overflow-hidden flex flex-col">
                <header className="px-4 py-3 bg-surface-container-low border-b border-outline-variant flex items-center justify-between gap-2">
                  <div className="flex flex-col">
                    <span className="text-[11px] font-semibold text-secondary uppercase">
                      {activeComparison.docA.label}
                    </span>
                    <span className="font-mono text-[12px] text-on-surface">{activeComparison.docA.locator}</span>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-sm text-[11px] font-semibold shrink-0 ${
                      activeComparison.docA.statusTone === 'success'
                        ? 'bg-success-container text-on-success-container'
                        : 'bg-warning-container text-on-warning-container'
                    }`}
                  >
                    {activeComparison.docA.statusTag}
                  </span>
                </header>

                <div className="p-4 flex flex-col gap-4 flex-1">
                  {activeComparison.docA.excerptSegments && (
                    <div className="p-3 bg-surface-container-low border border-outline-variant rounded-sm text-[13px] text-on-surface flex flex-col gap-1.5">
                      <p className="text-[11px] font-semibold text-on-surface-variant">
                        {activeComparison.docA.excerptTitle}
                      </p>
                      <p className="leading-relaxed">
                        {activeComparison.docA.excerptSegments.map((seg, i) =>
                          seg.highlight ? (
                            <mark
                              key={i}
                              className={`px-1 rounded-sm font-semibold ${
                                seg.highlight === 'warning'
                                  ? 'bg-warning-container text-on-warning-container'
                                  : 'bg-success-container text-on-success-container'
                              }`}
                            >
                              {seg.text}
                            </mark>
                          ) : (
                            <React.Fragment key={i}>{seg.text}</React.Fragment>
                          )
                        )}
                      </p>
                    </div>
                  )}

                  <div className="border border-outline-variant rounded-sm overflow-hidden">
                    <table className="w-full text-left border-collapse">
                      <thead className="bg-surface-container-low border-b border-outline-variant">
                        <tr>
                          {activeComparison.docA.tableColumns.map((col, idx) => (
                            <th
                              key={col}
                              className={`px-3 py-2 text-[11px] font-semibold text-on-surface-variant ${
                                idx > 0 ? 'text-right' : ''
                              }`}
                            >
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-outline-variant">
                        {activeComparison.docA.tableRows.map((row, rIdx) => (
                          <tr
                            key={rIdx}
                            className={row.tone === 'warning' ? 'bg-warning-container' : ''}
                          >
                            {row.cells.map((cell, cIdx) => (
                              <td
                                key={cIdx}
                                className={`px-3 py-2 text-[13px] ${
                                  cIdx > 0 ? 'font-mono text-[12px] text-right tabular-nums' : ''
                                } ${
                                  row.tone === 'warning' ? 'text-on-warning-container font-medium' : 'text-on-surface'
                                }`}
                              >
                                {cell}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </article>

              {/* Source Document B */}
              <article className="bg-surface border border-outline-variant rounded overflow-hidden flex flex-col">
                <header className="px-4 py-3 bg-surface-container-low border-b border-outline-variant flex items-center justify-between gap-2">
                  <div className="flex flex-col">
                    <span className="text-[11px] font-semibold text-error uppercase">
                      {activeComparison.docB.label}
                    </span>
                    <span className="font-mono text-[12px] text-on-surface">{activeComparison.docB.locator}</span>
                  </div>
                  <span className="px-2 py-0.5 rounded-sm bg-error-container text-on-error-container text-[11px] font-semibold shrink-0">
                    {activeComparison.docB.statusTag}
                  </span>
                </header>

                <div className="p-4 flex flex-col gap-4 flex-1">
                  {activeComparison.docB.alertTitle && (
                    <div className="p-3 bg-error-container border border-error/20 rounded-sm flex items-start gap-2.5">
                      <AlertTriangle className="w-4 h-4 text-error shrink-0 mt-0.5" aria-hidden="true" />
                      <div className="flex flex-col gap-0.5">
                        <span className="text-[11px] font-semibold text-on-error-container">
                          {activeComparison.docB.alertTitle}
                        </span>
                        <p className="text-[13px] text-on-error-container">
                          {activeComparison.docB.alertMessage}
                        </p>
                      </div>
                    </div>
                  )}

                  <div className="border border-outline-variant rounded-sm overflow-hidden">
                    <table className="w-full text-left border-collapse">
                      <thead className="bg-surface-container-low border-b border-outline-variant">
                        <tr>
                          {activeComparison.docB.tableColumns.map((col, idx) => (
                            <th
                              key={col}
                              className={`px-3 py-2 text-[11px] font-semibold text-on-surface-variant ${
                                idx >= 2 ? 'text-right' : ''
                              }`}
                            >
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-outline-variant">
                        {activeComparison.docB.tableRows.map((row, rIdx) => (
                          <tr key={rIdx} className={row.tone === 'error' ? 'bg-error-container' : ''}>
                            {row.cells.map((cell, cIdx) => (
                              <td
                                key={cIdx}
                                className={`px-3 py-2 text-[13px] ${
                                  cIdx === 0 || cIdx >= 2 ? 'font-mono text-[12px]' : ''
                                } ${cIdx >= 2 ? 'text-right tabular-nums' : ''} ${
                                  row.tone === 'error' ? 'text-on-error-container font-medium' : 'text-on-surface'
                                }`}
                              >
                                {cell}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {activeComparison.docB.footerNote && (
                    <div className="p-2.5 rounded-sm bg-warning-container border border-warning/20 flex items-center justify-between">
                      <span className="text-[13px] text-on-warning-container">
                        {activeComparison.docB.footerNote}
                      </span>
                      <span className="text-[11px] font-semibold text-warning shrink-0">Needs Check</span>
                    </div>
                  )}
                </div>
              </article>
            </section>
          </>
        )}
      </div>
    </div>
  );
};

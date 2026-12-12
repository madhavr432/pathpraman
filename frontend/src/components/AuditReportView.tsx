import React from 'react';
import { FileDown, FileJson, AlertTriangle } from 'lucide-react';
import { jsPDF } from 'jspdf';
import type { DprProject, UserProfile } from '../shared/types';

interface AuditReportViewProps {
  project: DprProject;
  user: UserProfile;
  onProjectUpdated: (project: DprProject) => void;
}

export const AuditReportView: React.FC<AuditReportViewProps> = ({
  project,
  user,
  onProjectUpdated,
}) => {
  const [exporting, setExporting] = React.useState<'PDF' | 'JSON' | null>(null);
  const [exportBanner, setExportBanner] = React.useState<string | null>(null);

  const confirmedCount = project.observations.filter((o) => o.reviewStatus === 'Confirmed Discrepancy').length;
  const pendingCount = project.observations.filter((o) => o.reviewStatus === 'Pending Human Review').length;
  const passedCount = project.validationChecks.filter((c) => c.state === 'Passed').length;
  const has3A = project.documents.some((d) => d.category === 'Land Acquisition 3A Gazette');

  const logExportEvent = async (format: 'PDF' | 'JSON') => {
    const res = await fetch(`/api/projects/${project.id}/reports/export`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ format }),
    });
    if (res.ok) {
      const data = await res.json();
      onProjectUpdated(data.project);
    }
  };

  const handleExportPdf = async () => {
    setExporting('PDF');
    setExportBanner(null);
    try {
      const pdf = new jsPDF({ unit: 'pt', format: 'a4' });
      let y = 48;
      pdf.setFont('helvetica', 'bold');
      pdf.setFontSize(16);
      pdf.text('PATHPRAMAN — Highway DPR Audit Summary Report', 40, y);
      y += 20;

      pdf.setFont('helvetica', 'normal');
      pdf.setFontSize(10);
      pdf.text('Hackathon Prototype — Not an Official NHAI Service. Decision-support summary only.', 40, y);
      y += 22;

      pdf.setFont('helvetica', 'bold');
      pdf.setFontSize(11);
      pdf.text(`Project: ${project.code} — ${project.title}`, 40, y);
      y += 16;
      pdf.setFont('helvetica', 'normal');
      pdf.text(
        `Corridor: ${project.startChainage} to ${project.endChainage} (${project.declaredLengthKm.toFixed(2)} km) | Reviewer: ${user.name} (${user.role})`,
        40,
        y
      );
      y += 22;

      pdf.setFont('helvetica', 'bold');
      pdf.text('Validation Summary Metrics', 40, y);
      y += 14;
      pdf.setFont('helvetica', 'normal');
      pdf.text(
        `Documents Indexed: ${project.documents.length} | Passed Checks: ${passedCount} | Confirmed Discrepancies: ${confirmedCount} | Pending Review: ${pendingCount}`,
        40,
        y
      );
      y += 24;

      pdf.setFont('helvetica', 'bold');
      pdf.text('Reviewed & Candidate Observations', 40, y);
      y += 16;
      pdf.setFont('helvetica', 'normal');

      for (const obs of project.observations.slice(0, 12)) {
        if (y > 760) {
          pdf.addPage();
          y = 48;
        }
        const line = `[${obs.id}] (${obs.severity} | ${obs.reviewStatus}) ${obs.title} — ${obs.chainage}`;
        const splitLines = pdf.splitTextToSize(line, 510);
        pdf.text(splitLines, 40, y);
        y += splitLines.length * 13 + 4;
      }

      pdf.save(`${project.code}_Audit_Report.pdf`);
      await logExportEvent('PDF');
      setExportBanner(`Generated and downloaded ${project.code}_Audit_Report.pdf.`);
    } finally {
      setExporting(null);
    }
  };

  const handleExportJson = async () => {
    setExporting('JSON');
    setExportBanner(null);
    try {
      const payload = {
        generatedAt: new Date().toISOString(),
        disclaimer: 'Hackathon Prototype — Not an Official NHAI Service. Automated findings require human engineering sign-off.',
        reviewer: { name: user.name, role: user.role, organization: user.organization },
        project: {
          code: project.code,
          title: project.title,
          nhNumber: project.nhNumber,
          chainage: `${project.startChainage} – ${project.endChainage}`,
          declaredLengthKm: project.declaredLengthKm,
          declaredCostCr: project.declaredCostCr,
        },
        summary: {
          documentsReviewed: project.documents.length,
          confirmedDiscrepancies: confirmedCount,
          pendingReview: pendingCount,
          passedChecks: passedCount,
        },
        validationChecks: project.validationChecks,
        observations: project.observations,
        auditHistory: project.auditHistory,
      };

      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${project.code}_Audit_Report.json`;
      a.click();
      URL.revokeObjectURL(url);

      await logExportEvent('JSON');
      setExportBanner(`Generated and downloaded ${project.code}_Audit_Report.json.`);
    } finally {
      setExporting(null);
    }
  };

  const getToneClass = (tone: string) => {
    switch (tone) {
      case 'error':
        return 'text-error';
      case 'secondary':
        return 'text-secondary';
      case 'success':
        return 'text-success';
      case 'warning':
        return 'text-warning';
      default:
        return 'text-primary';
    }
  };

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-6 grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      {/* Left 7 Columns: Audit Report Summary & Export */}
      <section className="lg:col-span-7 bg-surface border border-outline-variant rounded p-6 flex flex-col gap-5">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b border-outline-variant pb-4">
          <div className="flex flex-col gap-0.5">
            <h1 className="text-[18px] font-semibold text-on-surface">Audit Report Centre</h1>
            <p className="text-[13px] text-on-surface-variant">
              Compile reviewed observations, coverage, and limitations into PDF or JSON.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={exporting !== null}
              onClick={handleExportPdf}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer transition-colors disabled:opacity-60"
            >
              <FileDown className="w-4 h-4" aria-hidden="true" />
              <span>{exporting === 'PDF' ? 'Generating...' : 'Export PDF'}</span>
            </button>
            <button
              type="button"
              disabled={exporting !== null}
              onClick={handleExportJson}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-sm bg-surface text-primary border border-outline-variant hover:bg-surface-container-low text-[13px] font-semibold cursor-pointer transition-colors disabled:opacity-60"
            >
              <FileJson className="w-4 h-4" aria-hidden="true" />
              <span>{exporting === 'JSON' ? 'Exporting...' : 'Export JSON'}</span>
            </button>
          </div>
        </header>

        {exportBanner && (
          <div className="p-3 rounded-sm bg-success-container border border-success/25 text-[13px] text-on-success-container">
            {exportBanner}
          </div>
        )}

        {/* Report Contents Preview */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3.5 bg-surface-container-low border border-outline-variant rounded-sm">
            <span className="text-[11px] font-semibold text-muted">Docs Reviewed</span>
            <p className="text-[18px] font-semibold text-on-surface tabular-nums mt-1">
              {project.documents.length} / {has3A ? project.documents.length : project.documents.length + 1}
            </p>
          </div>
          <div className="p-3.5 bg-surface-container-low border border-outline-variant rounded-sm">
            <span className="text-[11px] font-semibold text-muted">Confirmed</span>
            <p className="text-[18px] font-semibold text-error tabular-nums mt-1">{confirmedCount}</p>
          </div>
          <div className="p-3.5 bg-surface-container-low border border-outline-variant rounded-sm">
            <span className="text-[11px] font-semibold text-muted">Pending Review</span>
            <p className="text-[18px] font-semibold text-warning tabular-nums mt-1">{pendingCount}</p>
          </div>
          <div className="p-3.5 bg-surface-container-low border border-outline-variant rounded-sm">
            <span className="text-[11px] font-semibold text-muted">Passed Checks</span>
            <p className="text-[18px] font-semibold text-success tabular-nums mt-1">{passedCount}</p>
          </div>
        </div>

        {/* Limitations & Disclaimer */}
        <div className="p-3.5 rounded-sm bg-warning-container border border-warning/20 flex items-start gap-2.5">
          <AlertTriangle className="w-4 h-4 text-warning shrink-0 mt-0.5" aria-hidden="true" />
          <div className="flex flex-col gap-0.5">
            <span className="text-[11px] font-semibold text-on-warning-container">
              Report Limitations & Disclaimer
            </span>
            <p className="text-[13px] text-on-warning-container">
              {has3A
                ? 'All mandatory DPR volumes and 3A Gazette schedules are included in this summary. This report is a prototype decision-support summary and does not constitute official NHAI approval.'
                : 'Land Acquisition 3A Gazette PDF was not uploaded; ROW boundary checks are marked Insufficient Data. This report is a prototype review summary and does not constitute official NHAI approval.'}
            </p>
          </div>
        </div>

        {/* Included Observations Digest */}
        <div className="border border-outline-variant rounded-sm overflow-hidden">
          <div className="px-3 py-2 bg-surface-container-low border-b border-outline-variant flex items-center justify-between">
            <span className="text-[12px] font-semibold text-on-surface">
              Findings Included in Export ({project.observations.length})
            </span>
            <span className="font-mono text-[11px] text-muted">Traceable to source locators</span>
          </div>
          <div className="divide-y divide-outline-variant max-h-[260px] overflow-y-auto">
            {project.observations.length === 0 ? (
              <p className="p-4 text-[13px] text-muted text-center">
                No observations recorded for this corridor yet.
              </p>
            ) : (
              project.observations.map((obs) => (
                <div key={obs.id} className="px-3 py-2.5 flex items-center justify-between gap-3 text-[13px]">
                  <div className="flex flex-col">
                    <span className="font-medium text-on-surface">
                      <span className="font-mono text-[12px] text-primary mr-1.5">{obs.id}</span>
                      {obs.title}
                    </span>
                    <span className="text-[12px] text-muted">{obs.sourceSummary}</span>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-sm text-[11px] font-semibold shrink-0 ${
                      obs.reviewStatus === 'Confirmed Discrepancy'
                        ? 'bg-error-container text-on-error-container'
                        : obs.reviewStatus === 'Dismissed'
                        ? 'bg-surface-container text-on-surface-variant'
                        : 'bg-warning-container text-on-warning-container'
                    }`}
                  >
                    {obs.reviewStatus}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      </section>

      {/* Right 5 Columns: Audit History Timeline */}
      <aside className="lg:col-span-5 bg-surface border border-outline-variant rounded p-4 flex flex-col gap-3">
        <header className="border-b border-outline-variant pb-2.5 flex items-center justify-between">
          <h2 className="text-[18px] font-semibold text-on-surface">Project Audit History</h2>
          <span className="font-mono text-[12px] text-muted">Backend Events</span>
        </header>
        <ul className="divide-y divide-outline-variant">
          {project.auditHistory.map((evt) => (
            <li key={evt.id} className="py-2.5 flex flex-col gap-0.5">
              <div className="flex items-center justify-between gap-2">
                <span className={`text-[12px] font-semibold ${getToneClass(evt.tone)}`}>{evt.eventType}</span>
                <span className="font-mono text-[12px] text-muted">{evt.timestampLabel}</span>
              </div>
              <p className="text-[13px] text-on-surface">{evt.summary}</p>
            </li>
          ))}
        </ul>
      </aside>
    </div>
  );
};

import React from 'react';
import {
  UploadCloud,
  FolderOpen,
  CheckCircle2,
  AlertCircle,
  Play,
  Activity,
  X,
  FileWarning,
} from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { DprDocument, DprProject } from '../shared/types';

interface DocumentIntakeViewProps {
  project: DprProject;
  compactTables: boolean;
  onProjectUpdated: (project: DprProject) => void;
  onNavigate: (route: AppRoute) => void;
}

export const DocumentIntakeView: React.FC<DocumentIntakeViewProps> = ({
  project,
  compactTables,
  onProjectUpdated,
  onNavigate,
}) => {
  const fileInputRef = React.useRef<HTMLInputElement | null>(null);
  const [selectedCategory, setSelectedCategory] = React.useState('Auto-detect Category');
  const [isDragging, setIsDragging] = React.useState(false);
  const [uploading, setUploading] = React.useState(false);
  const [uploadError, setUploadError] = React.useState<string | null>(null);
  const [runningPipeline, setRunningPipeline] = React.useState(false);
  const [inspectedDoc, setInspectedDoc] = React.useState<DprDocument | null>(null);

  const hasMainDpr = project.documents.some((d) => d.category === 'Main DPR Report');
  const hasBoq = project.documents.some((d) => d.category === 'BOQ & Cost');
  const hasKml = project.documents.some((d) => d.category === 'GIS Alignment');
  const has3A = project.documents.some((d) => d.category === 'Land Acquisition 3A Gazette');
  const missingCount = [hasMainDpr, hasBoq, hasKml, has3A].filter((v) => !v).length;

  const uploadSingleFile = async (file: File) => {
    setUploadError(null);
    setUploading(true);
    try {
      const base64Data = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
          const result = String(reader.result || '');
          const commaIdx = result.indexOf(',');
          resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
        };
        reader.onerror = () => reject(new Error('Failed to read file.'));
        reader.readAsDataURL(file);
      });

      const res = await fetch(`/api/projects/${project.id}/documents`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          filename: file.name,
          sizeBytes: file.size,
          base64Data,
          requestedCategory: selectedCategory,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setUploadError(data.error || 'Upload rejected by backend.');
      } else {
        onProjectUpdated(data.project);
      }
    } catch {
      setUploadError('Network error while uploading file.');
    } finally {
      setUploading(false);
    }
  };

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    for (const f of Array.from(files)) {
      await uploadSingleFile(f);
    }
  };

  const handleUpload3ASample = async () => {
    setUploadError(null);
    setUploading(true);
    try {
      const res = await fetch(`/api/projects/${project.id}/documents`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          filename: 'NH44_Land_Acquisition_3A_Gazette.pdf',
          sizeBytes: 3840000,
          requestedCategory: 'Land Acquisition 3A Gazette',
        }),
      });
      const data = await res.json();
      if (res.ok) onProjectUpdated(data.project);
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteDoc = async (docId: string) => {
    const res = await fetch(`/api/projects/${project.id}/documents/${docId}`, {
      method: 'DELETE',
    });
    if (res.ok) {
      const data = await res.json();
      onProjectUpdated(data.project);
    }
  };

  const handleRunPipeline = async () => {
    setUploadError(null);
    setRunningPipeline(true);
    try {
      const res = await fetch(`/api/projects/${project.id}/runs`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) {
        setUploadError(data.error || 'Unable to start validation pipeline.');
      } else {
        onProjectUpdated(data.project);
        onNavigate('processing-monitor');
      }
    } catch {
      setUploadError('Failed to start validation pipeline.');
    } finally {
      setRunningPipeline(false);
    }
  };

  const cellPad = compactTables ? 'py-2.5' : 'py-3.5';

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6">
      {/* Top Split */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
        {/* Drag & Drop Zone (7 cols) */}
        <section className="lg:col-span-7 bg-surface border border-outline-variant rounded p-4 flex flex-col justify-between gap-4">
          <header className="flex items-center justify-between">
            <div className="flex flex-col gap-0.5">
              <h1 className="text-[18px] font-semibold text-on-surface">Upload DPR Package Files</h1>
              <p className="text-[13px] text-on-surface-variant">
                Accepted backend formats: PDF, XLSX, PPTX, KML, KMZ
              </p>
            </div>
            <span className="font-mono text-[12px] text-muted">Max 250 MB / file</span>
          </header>

          {uploadError && (
            <div className="p-3 rounded-sm bg-error-container border border-error/30 flex items-start gap-2 text-[13px] text-on-error-container">
              <FileWarning className="w-4 h-4 text-error shrink-0 mt-0.5" aria-hidden="true" />
              <div className="flex-1">
                <p className="font-semibold">Upload Failure</p>
                <p>{uploadError}</p>
              </div>
              <button
                type="button"
                onClick={() => setUploadError(null)}
                aria-label="Dismiss upload error"
                className="text-on-error-container hover:text-error cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setIsDragging(false);
              handleFiles(e.dataTransfer.files);
            }}
            className={`border-2 border-dashed rounded p-6 flex flex-col items-center justify-center text-center gap-2 transition-colors ${
              isDragging
                ? 'border-secondary bg-primary-container/50'
                : 'border-secondary/40 bg-surface-container-low'
            }`}
          >
            <UploadCloud className="w-8 h-8 text-secondary" aria-hidden="true" />
            <p className="text-[15px] font-semibold text-on-surface">
              Drag and drop DPR volumes, BOQ sheets, or KML alignments here
            </p>
            <p className="text-[13px] text-on-surface-variant">
              Files are categorized and parsed for server-side extraction.
            </p>

            <input
              ref={fileInputRef}
              type="file"
              multiple
              onChange={(e) => {
                handleFiles(e.target.files);
                e.target.value = '';
              }}
              className="hidden"
            />

            <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
              <button
                type="button"
                disabled={uploading}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer disabled:opacity-60"
              >
                <FolderOpen className="w-4 h-4" aria-hidden="true" />
                <span>{uploading ? 'Uploading...' : 'Select Files'}</span>
              </button>
              <select
                aria-label="Document category"
                value={selectedCategory}
                onChange={(e) => setSelectedCategory(e.target.value)}
                className="text-[13px] bg-surface border border-outline-variant rounded-sm px-3 py-2 text-on-surface focus:border-secondary focus:outline-none"
              >
                <option>Auto-detect Category</option>
                <option>Main DPR Report (PDF)</option>
                <option>BOQ & Cost Abstract (XLSX)</option>
                <option>GIS Alignment (KML / KMZ)</option>
                <option>Presentation / Briefing (PPTX)</option>
                <option>Land Acquisition 3A Gazette (PDF)</option>
              </select>
            </div>
          </div>
        </section>

        {/* Required Package Checklist & Job Controls (5 cols) */}
        <section className="lg:col-span-5 bg-surface border border-outline-variant rounded p-4 flex flex-col justify-between gap-4">
          <div className="flex flex-col gap-3">
            <header className="flex items-center justify-between border-b border-outline-variant pb-2">
              <h2 className="text-[18px] font-semibold text-on-surface">Required Package Checklist</h2>
              {missingCount > 0 ? (
                <span className="px-2 py-0.5 rounded-sm bg-warning-container text-on-warning-container text-[11px] font-semibold tabular-nums">
                  {missingCount} Missing
                </span>
              ) : (
                <span className="px-2 py-0.5 rounded-sm bg-success-container text-on-success-container text-[11px] font-semibold">
                  Complete
                </span>
              )}
            </header>

            <ul className="flex flex-col gap-2">
              {[
                { label: 'Main DPR Volume & Alignment Report (PDF)', present: hasMainDpr },
                { label: 'Bill of Quantities Schedule (XLSX)', present: hasBoq },
                { label: 'Proposed Road Alignment (KML/KMZ)', present: hasKml },
                { label: 'Land Acquisition Schedule / 3A Gazette (PDF)', present: has3A, canAttachSample: true },
              ].map((item) => (
                <li key={item.label} className="flex items-center justify-between gap-2 text-[13px]">
                  <span className="inline-flex items-center gap-2 text-on-surface">
                    {item.present ? (
                      <CheckCircle2 className="w-4 h-4 text-success shrink-0" aria-hidden="true" />
                    ) : (
                      <AlertCircle className="w-4 h-4 text-warning shrink-0" aria-hidden="true" />
                    )}
                    <span>{item.label}</span>
                  </span>
                  {item.present ? (
                    <span className="font-mono text-[12px] text-success shrink-0">Uploaded</span>
                  ) : item.canAttachSample ? (
                    <button
                      type="button"
                      onClick={handleUpload3ASample}
                      className="font-mono text-[12px] text-secondary hover:underline shrink-0 cursor-pointer"
                    >
                      + Attach 3A Sample
                    </button>
                  ) : (
                    <span className="font-mono text-[12px] text-warning shrink-0">Missing</span>
                  )}
                </li>
              ))}
            </ul>
          </div>

          <div className="p-3 rounded-sm bg-surface-container-low border border-outline-variant flex flex-col gap-2.5">
            {project.latestJob ? (
              <>
                <div className="flex items-center justify-between">
                  <button
                    type="button"
                    onClick={() => onNavigate('processing-monitor')}
                    className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-primary hover:underline cursor-pointer"
                  >
                    <Activity className="w-4 h-4 text-secondary" aria-hidden="true" />
                    <span>Active Job: {project.latestJob.id}</span>
                  </button>
                  <span className="px-2 py-0.5 rounded-sm bg-secondary-container text-on-secondary-container text-[11px] font-semibold tabular-nums">
                    {project.latestJob.status} • Stage {project.latestJob.currentStage}/{project.latestJob.totalStages}
                  </span>
                </div>
                <p className="text-[13px] text-on-surface-variant">{project.latestJob.summaryText}</p>
              </>
            ) : (
              <p className="text-[13px] text-on-surface-variant">
                No validation pipeline has run yet for this corridor. Upload DPR documents and trigger validation below.
              </p>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={runningPipeline}
                onClick={handleRunPipeline}
                className="flex-1 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer transition-colors disabled:opacity-60"
              >
                <Play className="w-4 h-4" aria-hidden="true" />
                <span>{runningPipeline ? 'Starting Pipeline...' : 'Run Validation Pipeline'}</span>
              </button>
              {project.latestJob && (
                <button
                  type="button"
                  onClick={() => onNavigate('processing-monitor')}
                  className="px-3 py-2 rounded-sm bg-surface text-primary border border-outline-variant hover:bg-surface-container text-[12px] font-semibold whitespace-nowrap cursor-pointer"
                >
                  Open Monitor
                </button>
              )}
            </div>
          </div>
        </section>
      </div>

      {/* Uploaded Document Inventory Table or Empty Project State */}
      <section className="bg-surface border border-outline-variant rounded overflow-hidden">
        <header className="p-4 border-b border-outline-variant flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-col gap-0.5">
            <h2 className="text-[18px] font-semibold text-on-surface">
              Ingested DPR Documents ({project.documents.length})
            </h2>
            <p className="text-[13px] text-muted">
              Extraction status, parse warnings, and authorized file actions.
            </p>
          </div>
        </header>

        {project.documents.length === 0 ? (
          <div className="p-8 flex flex-col items-center justify-center text-center gap-3">
            <FolderOpen className="w-8 h-8 text-secondary" aria-hidden="true" />
            <h3 className="text-[16px] font-semibold text-on-surface">Empty Project State</h3>
            <p className="text-[13px] text-on-surface-variant max-w-md">
              No DPR documents have been uploaded to this corridor yet. Upload PDF, XLSX, or KML files to begin validation.
            </p>
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
            >
              Upload DPR Documents
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-container-low border-b border-outline-variant">
                <tr>
                  <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Filename</th>
                  <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Category</th>
                  <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase text-right">Size</th>
                  <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Upload Status</th>
                  <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Extraction Status</th>
                  <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Processing Warnings</th>
                  <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {project.documents.map((doc) => {
                  const isWarn = doc.extractionStatus === 'OCR Running' || doc.extractionStatus === 'Parse Warning';
                  return (
                    <tr key={doc.id} className="hover:bg-surface-container-low">
                      <td className={`px-4 ${cellPad} font-mono text-[12px] text-primary`}>{doc.filename}</td>
                      <td className={`px-3 ${cellPad} text-[13px] text-on-surface`}>{doc.category}</td>
                      <td className={`px-3 ${cellPad} text-[13px] text-on-surface tabular-nums text-right`}>
                        {doc.sizeLabel}
                      </td>
                      <td className={`px-3 ${cellPad}`}>
                        <span className="px-2 py-0.5 rounded-sm bg-success-container text-on-success-container text-[11px] font-semibold">
                          {doc.uploadStatus}
                        </span>
                      </td>
                      <td className={`px-3 ${cellPad}`}>
                        <span
                          className={`px-2 py-0.5 rounded-sm text-[11px] font-semibold ${
                            isWarn
                              ? 'bg-warning-container text-on-warning-container'
                              : 'bg-success-container text-on-success-container'
                          }`}
                        >
                          {doc.extractionDetail}
                        </span>
                      </td>
                      <td
                        className={`px-3 ${cellPad} text-[13px] ${
                          doc.warnings !== 'None' ? 'text-warning' : 'text-muted'
                        }`}
                      >
                        {doc.warnings}
                      </td>
                      <td className={`px-4 ${cellPad} text-right whitespace-nowrap`}>
                        <div className="inline-flex items-center gap-3">
                          {doc.category === 'GIS Alignment' ? (
                            <button
                              type="button"
                              onClick={() => onNavigate('validation-gis')}
                              className="text-[12px] font-semibold text-secondary hover:underline cursor-pointer"
                            >
                              View Map
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setInspectedDoc(doc)}
                              className="text-[12px] font-semibold text-secondary hover:underline cursor-pointer"
                            >
                              Inspect
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleDeleteDoc(doc.id)}
                            className="text-[12px] font-semibold text-error hover:underline cursor-pointer"
                          >
                            Remove
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Document Extraction Preview Modal */}
      {inspectedDoc && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Inspect ${inspectedDoc.filename}`}
          className="fixed inset-0 z-50 bg-on-surface/50 flex items-center justify-center p-4"
        >
          <div className="bg-surface border border-outline-variant rounded max-w-2xl w-full p-6 flex flex-col gap-4">
            <div className="flex items-start justify-between gap-4 border-b border-outline-variant pb-3">
              <div>
                <span className="font-mono text-[12px] text-secondary">{inspectedDoc.category}</span>
                <h3 className="text-[18px] font-semibold text-on-surface">{inspectedDoc.filename}</h3>
              </div>
              <button
                type="button"
                onClick={() => setInspectedDoc(null)}
                aria-label="Close modal"
                className="p-1 text-muted hover:text-on-surface cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-4 rounded-sm bg-surface-container-low border border-outline-variant flex flex-col gap-2">
              <span className="text-[11px] font-semibold text-muted uppercase">
                Extracted Source Excerpt & Locators
              </span>
              <p className="text-[13px] text-on-surface whitespace-pre-line leading-relaxed">
                {inspectedDoc.extractedExcerpt}
              </p>
            </div>
            <div className="flex items-center justify-between text-[12px] text-muted">
              <span>Status: {inspectedDoc.extractionDetail}</span>
              <span>Warnings: {inspectedDoc.warnings}</span>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setInspectedDoc(null)}
                className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
              >
                Close Inspector
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

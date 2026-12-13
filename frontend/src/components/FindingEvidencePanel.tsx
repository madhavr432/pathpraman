import React, { useEffect, useState } from 'react';
import { ExternalLink, FileText, Image as ImageIcon, Loader2, Table2 } from 'lucide-react';
import type { Api, FindingContextResponse, SheetPreview } from '../api';
import { humanizeEnum } from '../utils/formatters';
import { AuthBlobImage } from './AuthBlobImage';

interface FindingEvidencePanelProps {
  api: Api;
  runId: string;
  findingId: string;
}

export const SheetMiniTable: React.FC<{ preview: SheetPreview }> = ({ preview }) => (
  <div className="space-y-1.5">
    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-primary">
      <span className="font-semibold">
        {preview.file_name} • Sheet &ldquo;{preview.sheet_name}&rdquo;
        {preview.target_cell ? ` • Cell ${preview.target_cell}` : ''}
      </span>
      {preview.formula && (
        <code className="px-2 py-0.5 rounded bg-warning-container/40 border border-warning/30 text-[11px] font-mono">
          Formula: {preview.formula}
        </code>
      )}
    </div>
    <div className="overflow-x-auto border border-outline-variant rounded bg-white">
      <table className="w-full text-[11px] border-collapse">
        <thead>
          <tr className="bg-surface-container-low text-primary">
            <th className="border border-outline-variant px-2 py-1 text-left font-mono w-10">Row</th>
            {preview.columns.map((col) => (
              <th key={col} className="border border-outline-variant px-2 py-1 text-left font-mono">
                {col}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {preview.rows.map((r) => (
            <tr key={r.row_number}>
              <td className="border border-outline-variant px-2 py-1 font-mono bg-surface-container-low text-on-surface-variant">
                {r.row_number}
              </td>
              {r.cells.map((cell) => (
                <td
                  key={cell.coord}
                  title={cell.formula ? `${cell.coord}: ${cell.formula}` : cell.coord}
                  className={`border border-outline-variant px-2 py-1 font-mono max-w-[160px] truncate ${
                    cell.is_target
                      ? 'bg-error-container text-error font-bold ring-1 ring-inset ring-error'
                      : ''
                  }`}
                >
                  {cell.value || <span className="text-outline-variant">—</span>}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  </div>
);

export const FindingEvidencePanel: React.FC<FindingEvidencePanelProps> = ({
  api,
  runId,
  findingId,
}) => {
  const [ctx, setCtx] = useState<FindingContextResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErr('');
    api
      .findingContext(runId, findingId)
      .then((res) => {
        if (!cancelled) setCtx(res);
      })
      .catch((e) => {
        if (!cancelled) setErr(e instanceof Error ? e.message : 'Unable to load source evidence.');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [api, runId, findingId]);

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-[12px] text-on-surface-variant p-3 border border-outline-variant rounded bg-background">
        <Loader2 className="w-4 h-4 animate-spin text-secondary" aria-hidden="true" />
        <span>Loading source page image / table / paragraph...</span>
      </div>
    );
  }

  if (err || !ctx) {
    return (
      <div className="text-[12px] text-error p-2.5 border border-error/30 rounded bg-error-container/30">
        {err || 'Source evidence unavailable.'}
      </div>
    );
  }

  if (!ctx.sources.length) {
    return (
      <div className="text-[12px] text-on-surface-variant p-2.5 border border-outline-variant rounded bg-background">
        No inline page, table, or image source linked to this finding.
      </div>
    );
  }

  return (
    <div className="space-y-3 border border-outline-variant rounded p-3 bg-surface-container-low">
      {ctx.sources.map((src, idx) => (
        <div key={idx} className="bg-white border border-outline-variant rounded p-3 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant pb-1.5">
            <div className="flex items-center gap-2 text-[12px] font-semibold text-primary">
              {src.sheet_preview ? (
                <Table2 className="w-4 h-4 text-secondary shrink-0" aria-hidden="true" />
              ) : src.image_url ? (
                <ImageIcon className="w-4 h-4 text-secondary shrink-0" aria-hidden="true" />
              ) : (
                <FileText className="w-4 h-4 text-secondary shrink-0" aria-hidden="true" />
              )}
              <span>{src.location_label}</span>
            </div>
            <div className="flex items-center gap-2 text-[11px]">
              <span className="px-1.5 py-0.5 rounded bg-surface-container-low border border-outline-variant font-medium">
                {humanizeEnum(src.source_label)}
              </span>
              {src.extraction_status && (
                <span className="px-1.5 py-0.5 rounded bg-surface-container-low border border-outline-variant font-medium">
                  {humanizeEnum(src.extraction_status)}
                </span>
              )}
            </div>
          </div>

          {src.extracted_value != null && src.extracted_value !== '' && (
            <div className="text-[12px] text-primary">
              Extracted Value: <strong className="bg-warning-container/40 px-1.5 py-0.5 rounded">{src.extracted_value}</strong>
            </div>
          )}

          {src.text_excerpt && (
            <blockquote className="text-[12px] leading-relaxed text-on-surface-variant bg-background border-l-4 border-secondary px-3 py-2 rounded-r">
              {src.text_excerpt}
            </blockquote>
          )}

          {src.sheet_preview && <SheetMiniTable preview={src.sheet_preview} />}

          {src.image_url && (
            <AuthBlobImage
              api={api}
              src={src.image_url}
              alt={`Evidence from ${src.location_label}`}
            />
          )}

          {src.pdf_url && (
            <div>
              <button
                type="button"
                onClick={() => void api.openPdfInNewTab(src.pdf_url!, src.page_number)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-sm border border-outline-variant bg-surface-container-low text-primary text-[12px] font-semibold hover:bg-surface-container-high cursor-pointer"
              >
                <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                <span>
                  Open Full DPR PDF{src.page_number ? ` (Page ${src.page_number})` : ''}
                </span>
              </button>
            </div>
          )}
        </div>
      ))}
    </div>
  );
};

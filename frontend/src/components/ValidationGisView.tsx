import React from 'react';
import { Sparkles, Ruler, ZoomIn, ZoomOut, RotateCcw, MapPin } from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { AiAnalysisResponse, DprProject, GisMarker } from '../shared/types';

interface ValidationGisViewProps {
  project: DprProject;
  compactTables: boolean;
  onNavigate: (route: AppRoute) => void;
  onSelectObservation: (obsId: string) => void;
}

export const ValidationGisView: React.FC<ValidationGisViewProps> = ({
  project,
  compactTables,
  onNavigate,
  onSelectObservation,
}) => {
  const [layers, setLayers] = React.useState({
    proposed: true,
    reference: true,
    chainage: true,
    deviations: true,
    structures: true,
    row: false,
  });

  const [zoom, setZoom] = React.useState(1);
  const [measureMode, setMeasureMode] = React.useState(false);
  const [measurePoints, setMeasurePoints] = React.useState<Array<{ x: number; y: number }>>([]);
  const [selectedMarker, setSelectedMarker] = React.useState<GisMarker | null>(
    project.gis.markers.find((m) => m.type === 'deviation') || project.gis.markers[0] || null
  );
  const [hoveredElevIdx, setHoveredElevIdx] = React.useState<number | null>(null);

  // Gemini AI Engineering Query State
  const [aiQuery, setAiQuery] = React.useState('');
  const [aiLoading, setAiLoading] = React.useState(false);
  const [aiError, setAiError] = React.useState<string | null>(null);
  const [aiResult, setAiResult] = React.useState<AiAnalysisResponse | null>(null);

  React.useEffect(() => {
    setSelectedMarker(
      project.gis.markers.find((m) => m.type === 'deviation') || project.gis.markers[0] || null
    );
    setMeasurePoints([]);
    setAiResult(null);
    setAiError(null);
  }, [project.id, project.gis.markers]);

  const handleSvgClick = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!measureMode) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * 900;
    const y = ((e.clientY - rect.top) / rect.height) * 290;
    setMeasurePoints((prev) => (prev.length >= 2 ? [{ x, y }] : [...prev, { x, y }]));
  };

  const measuredDistanceKm = React.useMemo(() => {
    if (measurePoints.length < 2) return null;
    const dx = measurePoints[1].x - measurePoints[0].x;
    const dy = measurePoints[1].y - measurePoints[0].y;
    const pxDist = Math.sqrt(dx * dx + dy * dy);
    const scaleKmPerPx = project.declaredLengthKm / 820;
    return pxDist * scaleKmPerPx;
  }, [measurePoints, project.declaredLengthKm]);

  const handleRunAiQuery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!aiQuery.trim()) return;
    setAiLoading(true);
    setAiError(null);
    try {
      const res = await fetch(`/api/projects/${project.id}/ai/analyze`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: aiQuery }),
      });
      const data = await res.json();
      if (!res.ok) {
        setAiError(data.error || 'AI analysis failed.');
      } else {
        setAiResult(data as AiAnalysisResponse);
      }
    } catch {
      setAiError('Unable to reach AI analysis endpoint.');
    } finally {
      setAiLoading(false);
    }
  };

  const cellPad = compactTables ? 'py-2.5' : 'py-3.5';

  const elevPointsStr = project.gis.elevationProfile.map((p) => `${p.x},${p.y}`).join(' ');
  const elevAreaPath =
    project.gis.elevationProfile.length > 0
      ? `M${project.gis.elevationProfile.map((p) => `${p.x} ${p.y}`).join(' L')} L900 72 L0 72 Z`
      : '';
  const elevLinePath =
    project.gis.elevationProfile.length > 0
      ? `M${project.gis.elevationProfile.map((p) => `${p.x} ${p.y}`).join(' L')}`
      : '';

  const structureCount = project.gis.markers.filter((m) => m.type === 'structure').length || 14;

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6">
      {/* GIS Workspace + Layer Controls + Elevation Profile */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        {/* Layer Controls (3 cols) */}
        <aside className="lg:col-span-3 bg-surface border border-outline-variant rounded p-4 flex flex-col justify-between gap-4">
          <div className="flex flex-col gap-3">
            <header className="border-b border-outline-variant pb-2 flex items-center justify-between">
              <h1 className="text-[18px] font-semibold text-on-surface">GIS Layers</h1>
              <span className="font-mono text-[12px] text-muted">{project.gis.epsg}</span>
            </header>

            <div className="flex flex-col gap-2">
              <label className="flex items-center justify-between gap-2 text-[13px] cursor-pointer">
                <span className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={layers.proposed}
                    onChange={(e) => setLayers((l) => ({ ...l, proposed: e.target.checked }))}
                    className="rounded-sm border-outline text-primary"
                  />
                  Proposed Alignment (KML)
                </span>
                <span className="w-3 h-1 bg-secondary inline-block" />
              </label>

              <label className="flex items-center justify-between gap-2 text-[13px] cursor-pointer">
                <span className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={layers.reference}
                    onChange={(e) => setLayers((l) => ({ ...l, reference: e.target.checked }))}
                    className="rounded-sm border-outline text-primary"
                  />
                  Reference Alignment
                </span>
                <span className="w-3 h-1 bg-muted inline-block" />
              </label>

              <label className="flex items-center justify-between gap-2 text-[13px] cursor-pointer">
                <span className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={layers.chainage}
                    onChange={(e) => setLayers((l) => ({ ...l, chainage: e.target.checked }))}
                    className="rounded-sm border-outline text-primary"
                  />
                  Chainage Markers (5 km)
                </span>
                <span className="w-2 h-2 rounded-full bg-primary inline-block" />
              </label>

              <label className="flex items-center justify-between gap-2 text-[13px] cursor-pointer">
                <span className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={layers.deviations}
                    onChange={(e) => setLayers((l) => ({ ...l, deviations: e.target.checked }))}
                    className="rounded-sm border-outline text-primary"
                  />
                  Flagged Deviations
                </span>
                <span className="w-2 h-2 rounded-full bg-error inline-block" />
              </label>

              <label className="flex items-center justify-between gap-2 text-[13px] cursor-pointer">
                <span className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={layers.structures}
                    onChange={(e) => setLayers((l) => ({ ...l, structures: e.target.checked }))}
                    className="rounded-sm border-outline text-primary"
                  />
                  Existing Structures ({structureCount})
                </span>
                <span className="w-2 h-2 rounded-sm bg-warning inline-block" />
              </label>

              <label className="flex items-center justify-between gap-2 text-[13px] cursor-pointer">
                <span className="inline-flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={layers.row}
                    onChange={(e) => setLayers((l) => ({ ...l, row: e.target.checked }))}
                    className="rounded-sm border-outline text-primary"
                  />
                  Land Acquisition ROW
                </span>
                <span className="w-3 h-2 bg-success-container border border-success inline-block" />
              </label>
            </div>
          </div>

          {selectedMarker ? (
            <div className="p-3 rounded-sm bg-error-container border border-error/20 flex flex-col gap-1">
              <span className="text-[11px] font-semibold text-on-error-container">
                Selected Marker • {selectedMarker.observationId || selectedMarker.label}
              </span>
              <span className="font-mono text-[12px] text-error">{selectedMarker.chainage}</span>
              <p className="text-[13px] text-on-error-container">
                {selectedMarker.detail || 'Chainage survey control vertex along corridor.'}
              </p>
              {selectedMarker.observationId && (
                <button
                  type="button"
                  onClick={() => {
                    onSelectObservation(selectedMarker.observationId!);
                    onNavigate('observations');
                  }}
                  className="text-left text-[12px] font-semibold text-primary hover:underline pt-1 cursor-pointer"
                >
                  Open Linked Evidence →
                </button>
              )}
            </div>
          ) : (
            <div className="p-3 rounded-sm bg-surface-container-low border border-outline-variant text-[13px] text-muted">
              Upload a KML/KMZ alignment file in Intake to inspect corridor deviations.
            </div>
          )}
        </aside>

        {/* Interactive Map & Elevation Profile (9 cols) */}
        <div className="lg:col-span-9 flex flex-col gap-4">
          <div className="bg-surface border border-outline-variant rounded overflow-hidden flex flex-col">
            <div className="px-4 py-2.5 border-b border-outline-variant bg-surface-container-low flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-[13px] font-semibold text-on-surface">
                  Corridor Map — {project.nhNumber} ({project.code})
                </span>
                {measureMode && (
                  <span className="font-mono text-[11px] text-secondary">
                    {measuredDistanceKm !== null
                      ? `Measured: ${measuredDistanceKm.toFixed(2)} km (${Math.round(measuredDistanceKm * 1000)} m)`
                      : 'Click two points on map to measure'}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  aria-label="Zoom in"
                  onClick={() => setZoom((z) => Math.min(1.8, Number((z + 0.2).toFixed(1))))}
                  className="p-1.5 rounded-sm bg-surface border border-outline-variant text-on-surface hover:bg-surface-container cursor-pointer"
                >
                  <ZoomIn className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  aria-label="Zoom out"
                  onClick={() => setZoom((z) => Math.max(0.8, Number((z - 0.2).toFixed(1))))}
                  className="p-1.5 rounded-sm bg-surface border border-outline-variant text-on-surface hover:bg-surface-container cursor-pointer"
                >
                  <ZoomOut className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  aria-label="Reset zoom"
                  onClick={() => {
                    setZoom(1);
                    setMeasurePoints([]);
                  }}
                  className="p-1.5 rounded-sm bg-surface border border-outline-variant text-on-surface hover:bg-surface-container cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMeasureMode((m) => !m);
                    setMeasurePoints([]);
                  }}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-sm border text-[12px] font-semibold cursor-pointer ${
                    measureMode
                      ? 'bg-primary text-on-primary border-primary'
                      : 'bg-surface border-outline-variant text-primary hover:bg-surface-container'
                  }`}
                >
                  <Ruler className="w-3.5 h-3.5" />
                  <span>Measure Distance</span>
                </button>
              </div>
            </div>

            {/* Vector GIS Canvas */}
            <div className="relative bg-surface-container-low h-[290px] w-full overflow-hidden">
              {!project.gis.proposedPathD ? (
                <div className="h-full flex flex-col items-center justify-center text-center gap-2 p-6">
                  <MapPin className="w-7 h-7 text-muted" aria-hidden="true" />
                  <p className="text-[14px] font-semibold text-on-surface">
                    No KML Alignment Geometry Loaded
                  </p>
                  <p className="text-[13px] text-on-surface-variant max-w-md">
                    Upload a KML/KMZ corridor alignment in Document Intake to render vector alignments and elevation checks.
                  </p>
                </div>
              ) : (
                <svg
                  viewBox="0 0 900 290"
                  onClick={handleSvgClick}
                  style={{ transform: `scale(${zoom})`, transformOrigin: 'center center' }}
                  className={`w-full h-full transition-transform duration-150 ${measureMode ? 'cursor-crosshair' : ''}`}
                  aria-label="Interactive highway alignment GIS map"
                >
                  {/* Topographic Grid */}
                  <path
                    d="M0 70 H900 M0 140 H900 M0 210 H900 M150 0 V290 M300 0 V290 M450 0 V290 M600 0 V290 M750 0 V290"
                    stroke="#D9E2EB"
                    strokeWidth="1"
                  />

                  {/* Land Acquisition ROW */}
                  {layers.row && project.gis.rowPolygonPoints && (
                    <polygon
                      points={project.gis.rowPolygonPoints}
                      fill="#ECFDF5"
                      fillOpacity="0.85"
                      stroke="#267A55"
                      strokeWidth="1"
                      strokeDasharray="3 3"
                    />
                  )}

                  {/* Reference Alignment */}
                  {layers.reference && project.gis.referencePathD && (
                    <path
                      d={project.gis.referencePathD}
                      fill="none"
                      stroke="#64748B"
                      strokeWidth="2"
                      strokeDasharray="6 4"
                    />
                  )}

                  {/* Proposed Alignment */}
                  {layers.proposed && (
                    <path d={project.gis.proposedPathD} fill="none" stroke="#246CA7" strokeWidth="3.5" />
                  )}

                  {/* Elevation Hover Sync Indicator */}
                  {hoveredElevIdx !== null && project.gis.elevationProfile[hoveredElevIdx] && (
                    <line
                      x1={project.gis.elevationProfile[hoveredElevIdx].x}
                      y1="0"
                      x2={project.gis.elevationProfile[hoveredElevIdx].x}
                      y2="290"
                      stroke="#246CA7"
                      strokeWidth="1"
                      strokeDasharray="3 3"
                    />
                  )}

                  {/* Markers */}
                  {project.gis.markers.map((mk) => {
                    if (mk.type === 'chainage' && !layers.chainage) return null;
                    if (mk.type === 'deviation' && !layers.deviations) return null;
                    if (mk.type === 'structure' && !layers.structures) return null;

                    const isSelected = selectedMarker?.id === mk.id;

                    if (mk.type === 'structure') {
                      return (
                        <g
                          key={mk.id}
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedMarker(mk);
                          }}
                          className="cursor-pointer"
                        >
                          <rect
                            x={mk.x - 4}
                            y={mk.y - 4}
                            width="8"
                            height="8"
                            fill="#B45309"
                            stroke={isSelected ? '#0F172A' : '#FFFFFF'}
                            strokeWidth="1.5"
                          />
                          <text x={mk.x - 14} y={mk.y - 10} fill="#78350F" fontSize="10" fontFamily="Spline Sans Mono">
                            {mk.label}
                          </text>
                        </g>
                      );
                    }

                    if (mk.type === 'deviation') {
                      return (
                        <g
                          key={mk.id}
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedMarker(mk);
                          }}
                          className="cursor-pointer"
                        >
                          <circle
                            cx={mk.x}
                            cy={mk.y}
                            r={isSelected ? 10 : 8}
                            fill="#B91C1C"
                            stroke="#FFFFFF"
                            strokeWidth="2"
                          />
                          <text
                            x={mk.x - 36}
                            y={mk.y + 24}
                            fill="#B91C1C"
                            fontSize="11"
                            fontWeight="600"
                            fontFamily="Spline Sans Mono"
                          >
                            {mk.label}
                          </text>
                        </g>
                      );
                    }

                    return (
                      <g
                        key={mk.id}
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelectedMarker(mk);
                        }}
                        className="cursor-pointer"
                      >
                        <circle
                          cx={mk.x}
                          cy={mk.y}
                          r={isSelected ? 7 : 5}
                          fill="#102D49"
                          stroke="#FFFFFF"
                          strokeWidth="1.5"
                        />
                        <text x={mk.x - 18} y={mk.y + 20} fill="#0F172A" fontSize="11" fontFamily="Spline Sans Mono">
                          {mk.label}
                        </text>
                      </g>
                    );
                  })}

                  {/* Distance Measurement Overlay */}
                  {measurePoints.length > 0 && (
                    <g>
                      {measurePoints.map((pt, i) => (
                        <circle key={i} cx={pt.x} cy={pt.y} r="5" fill="#102D49" stroke="#FFFFFF" strokeWidth="1.5" />
                      ))}
                      {measurePoints.length === 2 && (
                        <line
                          x1={measurePoints[0].x}
                          y1={measurePoints[0].y}
                          x2={measurePoints[1].x}
                          y2={measurePoints[1].y}
                          stroke="#102D49"
                          strokeWidth="2"
                          strokeDasharray="4 4"
                        />
                      )}
                    </g>
                  )}
                </svg>
              )}

              <div className="absolute bottom-2 right-2 bg-surface/95 border border-outline-variant px-2 py-1 rounded-sm">
                <span className="text-[12px] text-on-surface-variant">{project.gis.basemapAttribution}</span>
              </div>
            </div>

            {/* Synchronized Elevation Profile */}
            <div className="p-3 border-t border-outline-variant bg-surface flex flex-col gap-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] font-semibold text-on-surface">
                  Synchronized Terrain Elevation Profile (m MSL)
                </span>
                <div className="flex items-center gap-3 font-mono text-[12px] text-on-surface-variant tabular-nums">
                  {hoveredElevIdx !== null && project.gis.elevationProfile[hoveredElevIdx] && (
                    <span className="text-primary font-semibold">
                      {project.gis.elevationProfile[hoveredElevIdx].chainage} ·{' '}
                      {project.gis.elevationProfile[hoveredElevIdx].elevationM}m · Grade{' '}
                      {project.gis.elevationProfile[hoveredElevIdx].gradientPct}%
                    </span>
                  )}
                  <span>
                    Max Gradient: {project.gis.maxGradientPct.toFixed(1)}% (IRC Limit: {project.gis.ircLimitPct.toFixed(1)}%)
                  </span>
                </div>
              </div>

              {project.gis.elevationProfile.length > 0 ? (
                <svg viewBox="0 0 900 72" className="w-full h-[72px]" aria-label="Terrain elevation profile">
                  <path d={elevAreaPath} fill="#EAF1FF" />
                  <polyline points={elevPointsStr} fill="none" stroke="#246CA7" strokeWidth="2" />
                  {elevLinePath && (
                    <path d={elevLinePath} fill="none" stroke="transparent" strokeWidth="10" />
                  )}
                  {project.gis.elevationProfile.map((pt, idx) => (
                    <g
                      key={pt.chainage}
                      onMouseEnter={() => setHoveredElevIdx(idx)}
                      onMouseLeave={() => setHoveredElevIdx(null)}
                      className="cursor-pointer"
                    >
                      <circle
                        cx={pt.x}
                        cy={pt.y}
                        r={pt.flagged || hoveredElevIdx === idx ? 5 : 3}
                        fill={pt.flagged ? '#B91C1C' : '#246CA7'}
                      />
                    </g>
                  ))}
                </svg>
              ) : (
                <div className="h-[54px] flex items-center justify-center text-[12px] text-muted bg-surface-container-low rounded-sm">
                  Elevation Z-coordinates unavailable — gradient checks marked Insufficient Data.
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Engineering Validation Matrix */}
      <section className="bg-surface border border-outline-variant rounded overflow-hidden">
        <header className="p-4 border-b border-outline-variant flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-col gap-0.5">
            <h2 className="text-[18px] font-semibold text-on-surface">Engineering Validation Matrix</h2>
            <p className="text-[13px] text-muted">
              Explicitly separates Passed, Failed, Insufficient Data, Not Evaluated, and Not Implemented states.
            </p>
          </div>
        </header>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-container-low border-b border-outline-variant">
              <tr>
                <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Check Name</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase text-right">Declared</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase text-right">Calculated</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Unit / Diff</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Rule Ref</th>
                <th className="px-3 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Evaluation State</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Review Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant">
              {project.validationChecks.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-[13px] text-muted">
                    No validation checks evaluated yet. Run the validation pipeline in Document Intake.
                  </td>
                </tr>
              ) : (
                project.validationChecks.map((chk) => {
                  const badgeCls =
                    chk.state === 'Passed'
                      ? 'bg-success-container text-on-success-container'
                      : chk.state === 'Failed'
                      ? 'bg-error-container text-on-error-container'
                      : chk.state === 'Insufficient Data'
                      ? 'bg-warning-container text-on-warning-container'
                      : 'bg-surface-container text-on-surface-variant';

                  return (
                    <tr key={chk.id} className="hover:bg-surface-container-low">
                      <td className={`px-4 ${cellPad}`}>
                        <div className="flex flex-col">
                          <span className="text-[14px] font-semibold text-on-surface">{chk.checkName}</span>
                          <span className="text-[12px] text-muted">{chk.description}</span>
                        </div>
                      </td>
                      <td className={`px-3 ${cellPad} font-mono text-[12px] text-right tabular-nums`}>
                        {chk.declaredValue}
                      </td>
                      <td className={`px-3 ${cellPad} font-mono text-[12px] text-right tabular-nums`}>
                        {chk.calculatedValue}
                      </td>
                      <td
                        className={`px-3 ${cellPad} font-mono text-[12px] tabular-nums ${
                          chk.isErrorDiff ? 'text-error' : 'text-on-surface'
                        }`}
                      >
                        {chk.unitDiff}
                      </td>
                      <td className={`px-3 ${cellPad} font-mono text-[12px] text-primary`}>{chk.ruleRef}</td>
                      <td className={`px-3 ${cellPad}`}>
                        <span className={`px-2 py-0.5 rounded-sm text-[11px] font-semibold ${badgeCls}`}>
                          {chk.state}
                        </span>
                      </td>
                      <td
                        className={`px-4 ${cellPad} text-[13px] ${
                          chk.reviewStatus === 'Pending Human Review'
                            ? 'font-semibold text-warning'
                            : chk.reviewStatus === 'Verified'
                            ? 'text-on-surface'
                            : 'text-muted'
                        }`}
                      >
                        {chk.reviewStatus}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Gemini AI Semantic DPR Clause & Engineering Query Panel */}
      <section className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant pb-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-secondary" aria-hidden="true" />
            <h2 className="text-[16px] font-semibold text-on-surface">
              Semantic DPR Clause Search & Engineering Verification
            </h2>
          </div>
          <span className="text-[12px] text-muted">
            Retrieves document locators & candidate findings (Pending Human Review)
          </span>
        </div>

        <form onSubmit={handleRunAiQuery} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={aiQuery}
            onChange={(e) => setAiQuery(e.target.value)}
            placeholder="Ask across DPR volumes, e.g., Verify culvert counts and ruling gradient compliance near CH 142+500"
            className="flex-1 min-w-[260px] px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[13px] text-on-surface focus:border-secondary focus:outline-none"
          />
          <button
            type="submit"
            disabled={aiLoading}
            className="px-4 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold whitespace-nowrap cursor-pointer disabled:opacity-60"
          >
            {aiLoading ? 'Analyzing DPR...' : 'Query DPR Evidence'}
          </button>
        </form>

        <div className="flex flex-wrap gap-2">
          {[
            'Summarize all critical discrepancies across Vol I, BOQ, and KML',
            'Why is Land Acquisition ROW marked Insufficient Data?',
            'Check culvert count and cost impact across documents',
          ].map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => setAiQuery(preset)}
              className="px-2.5 py-1 rounded-sm bg-surface-container-low border border-outline-variant hover:border-secondary text-[12px] text-on-surface-variant cursor-pointer"
            >
              {preset}
            </button>
          ))}
        </div>

        {aiError && (
          <div className="p-3 rounded-sm bg-error-container border border-error/25 text-[13px] text-on-error-container">
            {aiError}
          </div>
        )}

        {aiResult && (
          <div className="p-4 rounded-sm bg-surface-container-low border border-outline-variant flex flex-col gap-3">
            <p className="text-[13px] text-on-surface leading-relaxed">{aiResult.answer}</p>

            {aiResult.citations.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {aiResult.citations.map((c, idx) => (
                  <div key={idx} className="p-2.5 rounded-sm bg-surface border border-outline-variant flex flex-col gap-0.5">
                    <span className="font-mono text-[11px] font-semibold text-primary">
                      {c.document} • {c.locator}
                    </span>
                    <span className="text-[12px] text-on-surface-variant">{c.excerpt}</span>
                  </div>
                ))}
              </div>
            )}

            {aiResult.candidateFindings.length > 0 && (
              <div className="flex flex-col gap-1.5">
                <span className="text-[11px] font-semibold text-muted uppercase">
                  Candidate Findings (Pending Human Review)
                </span>
                {aiResult.candidateFindings.map((f, idx) => (
                  <div key={idx} className="p-2.5 rounded-sm bg-warning-container border border-warning/25 text-[12px] text-on-warning-container">
                    <span className="font-semibold">[{f.severity}] {f.title}: </span>
                    <span>{f.rationale}</span>
                  </div>
                ))}
              </div>
            )}

            <span className="text-[11px] text-muted">{aiResult.disclaimer}</span>
          </div>
        )}
      </section>
    </div>
  );
};

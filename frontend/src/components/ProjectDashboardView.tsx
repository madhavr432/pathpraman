import React from 'react';
import {
  Plus,
  Search,
  FolderOpen,
  Map as MapIcon,
  ClipboardCheck,
  FileCheck2,
  AlertTriangle,
  CheckCircle2,
  FileText,
} from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { DprProject } from '../shared/types';

interface ProjectDashboardViewProps {
  projects: DprProject[];
  activeProjectId: string;
  compactTables: boolean;
  onSelectProject: (projectId: string, targetRoute?: AppRoute) => void;
  onNavigate: (route: AppRoute) => void;
}

export const ProjectDashboardView: React.FC<ProjectDashboardViewProps> = ({
  projects,
  activeProjectId,
  compactTables,
  onSelectProject,
  onNavigate,
}) => {
  const [searchQuery, setSearchQuery] = React.useState('');
  const [regionFilter, setRegionFilter] = React.useState('All Regions');

  const regions = React.useMemo(
    () => ['All Regions', ...Array.from(new Set(projects.map((p) => p.stateRegion)))],
    [projects]
  );

  const filteredProjects = React.useMemo(() => {
    return projects.filter((p) => {
      const q = searchQuery.trim().toLowerCase();
      const matchesQuery =
        !q ||
        p.title.toLowerCase().includes(q) ||
        p.code.toLowerCase().includes(q) ||
        p.nhNumber.toLowerCase().includes(q) ||
        p.consultant.toLowerCase().includes(q);
      const matchesRegion = regionFilter === 'All Regions' || p.stateRegion === regionFilter;
      return matchesQuery && matchesRegion;
    });
  }, [projects, searchQuery, regionFilter]);

  const totalDocs = projects.reduce((sum, p) => sum + p.documents.length, 0);
  const totalPendingObs = projects.reduce(
    (sum, p) => sum + p.observations.filter((o) => o.reviewStatus === 'Pending Human Review').length,
    0
  );
  const totalConfirmed = projects.reduce(
    (sum, p) => sum + p.observations.filter((o) => o.reviewStatus === 'Confirmed Discrepancy').length,
    0
  );

  const cellPad = compactTables ? 'py-2.5' : 'py-3.5';

  return (
    <div className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6">
      {/* Header */}
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="text-[22px] font-semibold text-on-surface">Highway DPR Portfolio Dashboard</h1>
          <p className="text-[14px] text-on-surface-variant">
            Select a highway corridor package to review ingested volumes, GIS alignment checks, and pending engineer observations.
          </p>
        </div>
        <button
          type="button"
          onClick={() => onNavigate('create-project')}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold whitespace-nowrap cursor-pointer transition-colors"
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
          <span>Create New DPR Project</span>
        </button>
      </section>

      {/* KPI Strip */}
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-1">
          <span className="text-[11px] font-semibold text-muted uppercase">Registered DPR Projects</span>
          <span className="text-[24px] font-bold text-primary tabular-nums">{projects.length}</span>
          <span className="text-[12px] text-on-surface-variant">Active NH corridors</span>
        </div>
        <div className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-1">
          <span className="text-[11px] font-semibold text-muted uppercase">Ingested Artifacts</span>
          <span className="text-[24px] font-bold text-on-surface tabular-nums">{totalDocs}</span>
          <span className="text-[12px] text-on-surface-variant">PDF, XLSX, PPTX, KML</span>
        </div>
        <div className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-1">
          <span className="text-[11px] font-semibold text-muted uppercase">Pending Human Review</span>
          <span className="text-[24px] font-bold text-warning tabular-nums">{totalPendingObs}</span>
          <span className="text-[12px] text-on-surface-variant">Candidate observations</span>
        </div>
        <div className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-1">
          <span className="text-[11px] font-semibold text-muted uppercase">Confirmed Discrepancies</span>
          <span className="text-[24px] font-bold text-error tabular-nums">{totalConfirmed}</span>
          <span className="text-[12px] text-on-surface-variant">Signed off by reviewers</span>
        </div>
      </section>

      {/* Portfolio Table */}
      <section className="bg-surface border border-outline-variant rounded overflow-hidden">
        <div className="p-4 border-b border-outline-variant bg-surface-container-low flex flex-wrap items-center justify-between gap-3">
          <div className="relative flex-1 min-w-[240px] max-w-md">
            <Search className="w-4 h-4 text-muted absolute left-3 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by project code, NH number, corridor, or consultant..."
              className="w-full pl-9 pr-3 py-1.5 rounded-sm bg-surface border border-outline-variant text-[13px] text-on-surface focus:border-secondary focus:outline-none"
            />
          </div>
          <select
            aria-label="Filter by regional office"
            value={regionFilter}
            onChange={(e) => setRegionFilter(e.target.value)}
            className="text-[13px] bg-surface border border-outline-variant rounded-sm px-3 py-1.5 text-on-surface"
          >
            {regions.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead className="bg-surface-container-low border-b border-outline-variant">
              <tr>
                <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Reference</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Corridor & Consultant</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Chainage & Length</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase text-right">Civil Cost</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase">Validation State</th>
                <th className="px-4 py-3 text-[11px] font-semibold text-on-surface-variant uppercase text-right">Workbench Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant">
              {filteredProjects.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-[13px] text-muted">
                    No DPR projects match the current filter criteria.
                  </td>
                </tr>
              ) : (
                filteredProjects.map((project) => {
                  const isActive = project.id === activeProjectId;
                  const failedChecks = project.validationChecks.filter((c) => c.state === 'Failed').length;
                  const pendingObs = project.observations.filter((o) => o.reviewStatus === 'Pending Human Review').length;

                  return (
                    <tr
                      key={project.id}
                      className={isActive ? 'bg-primary-container/50' : 'hover:bg-surface-container-low'}
                    >
                      <td className={`px-4 ${cellPad} align-top`}>
                        <div className="flex flex-col gap-1">
                          <span className="font-mono text-[12px] font-semibold text-primary">{project.code}</span>
                          <span className="text-[11px] text-muted">{project.stateRegion}</span>
                        </div>
                      </td>
                      <td className={`px-4 ${cellPad} align-top`}>
                        <div className="flex flex-col gap-0.5">
                          <button
                            type="button"
                            onClick={() => onSelectProject(project.id, 'intake')}
                            className="text-left text-[14px] font-semibold text-on-surface hover:text-secondary cursor-pointer"
                          >
                            {project.title}
                          </button>
                          <span className="text-[12px] text-on-surface-variant">
                            {project.consultant} · {project.laneConfig}
                          </span>
                        </div>
                      </td>
                      <td className={`px-4 ${cellPad} align-top`}>
                        <div className="flex flex-col">
                          <span className="font-mono text-[12px] text-on-surface tabular-nums">
                            {project.startChainage} – {project.endChainage}
                          </span>
                          <span className="text-[12px] text-muted tabular-nums">
                            {project.declaredLengthKm.toFixed(2)} km · {project.documents.length} files
                          </span>
                        </div>
                      </td>
                      <td className={`px-4 ${cellPad} font-mono text-[12px] text-right tabular-nums align-top`}>
                        ₹ {project.declaredCostCr.toFixed(2)} Cr
                      </td>
                      <td className={`px-4 ${cellPad} align-top`}>
                        {project.documents.length === 0 ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-sm bg-surface-container text-on-surface-variant text-[11px] font-semibold">
                            <FolderOpen className="w-3 h-3" />
                            Empty Package
                          </span>
                        ) : failedChecks > 0 || pendingObs > 0 ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-sm bg-warning-container text-on-warning-container text-[11px] font-semibold tabular-nums">
                            <AlertTriangle className="w-3 h-3" />
                            {failedChecks} Failed · {pendingObs} Pending
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-sm bg-success-container text-on-success-container text-[11px] font-semibold">
                            <CheckCircle2 className="w-3 h-3" />
                            Checks Nominal
                          </span>
                        )}
                      </td>
                      <td className={`px-4 ${cellPad} text-right align-top`}>
                        <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => onSelectProject(project.id, 'intake')}
                            title="Document Intake"
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-sm bg-surface border border-outline-variant hover:bg-surface-container-low text-[12px] font-semibold text-primary cursor-pointer"
                          >
                            <FileText className="w-3.5 h-3.5" />
                            <span>Intake</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => onSelectProject(project.id, 'validation-gis')}
                            title="GIS & Validation"
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-sm bg-surface border border-outline-variant hover:bg-surface-container-low text-[12px] font-semibold text-secondary cursor-pointer"
                          >
                            <MapIcon className="w-3.5 h-3.5" />
                            <span>GIS</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => onSelectProject(project.id, 'observations')}
                            title="Observations"
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-sm bg-surface border border-outline-variant hover:bg-surface-container-low text-[12px] font-semibold text-on-surface cursor-pointer"
                          >
                            <ClipboardCheck className="w-3.5 h-3.5" />
                            <span>Obs ({project.observations.length})</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => onSelectProject(project.id, 'reports')}
                            title="Audit Reports"
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[12px] font-semibold cursor-pointer"
                          >
                            <FileCheck2 className="w-3.5 h-3.5" />
                            <span>Report</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};

import React from 'react';
import { ArrowLeft, FolderPlus } from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { DprProject } from '../shared/types';

interface CreateProjectViewProps {
  onNavigate: (route: AppRoute) => void;
  onProjectCreated: (project: DprProject) => void;
}

export const CreateProjectView: React.FC<CreateProjectViewProps> = ({
  onNavigate,
  onProjectCreated,
}) => {
  const [title, setTitle] = React.useState('');
  const [nhNumber, setNhNumber] = React.useState('');
  const [code, setCode] = React.useState('');
  const [stateRegion, setStateRegion] = React.useState('Maharashtra — RO Nagpur');
  const [consultant, setConsultant] = React.useState('');
  const [startChainage, setStartChainage] = React.useState('CH 118+000');
  const [endChainage, setEndChainage] = React.useState('CH 174+500');
  const [declaredLengthKm, setDeclaredLengthKm] = React.useState('56.50');
  const [terrainClass, setTerrainClass] = React.useState('Plain & Rolling (IRC:SP:84)');
  const [laneConfig, setLaneConfig] = React.useState('4-Lane Divided Carriageway');
  const [declaredCostCr, setDeclaredCostCr] = React.useState('1482.40');
  const [submitting, setSubmitting] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    if (!title.trim() || !nhNumber.trim() || !code.trim()) {
      setErrorMsg('Please provide Project Title, National Highway Number, and Package Reference Code.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await fetch('/api/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title,
          nhNumber,
          code,
          stateRegion,
          consultant,
          startChainage,
          endChainage,
          declaredLengthKm: Number(declaredLengthKm),
          terrainClass,
          laneConfig,
          declaredCostCr: Number(declaredCostCr),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErrorMsg(data.error || 'Failed to create DPR project.');
      } else {
        onProjectCreated(data.project);
      }
    } catch {
      setErrorMsg('Server error while creating project.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col flex-1">
      <nav aria-label="Breadcrumb" className="bg-surface border-b border-outline-variant text-on-surface">
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex items-center justify-between gap-4">
          <button
            type="button"
            onClick={() => onNavigate('dashboard')}
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-secondary hover:underline cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            <span>Back to Project Dashboard</span>
          </button>
          <span className="font-mono text-[12px] text-on-surface-variant">C02 • Create DPR Project</span>
        </div>
      </nav>

      <div className="max-w-4xl w-full mx-auto px-6 py-6 flex flex-col gap-6">
        <section className="flex flex-col gap-1">
          <h1 className="text-[22px] font-semibold text-on-surface">Create New Highway DPR Project</h1>
          <p className="text-[14px] text-on-surface-variant">
            Register corridor metadata and baseline chainage bounds before uploading DPR volumes and GIS alignments.
          </p>
        </section>

        <form onSubmit={handleSubmit} className="bg-surface border border-outline-variant rounded p-6 flex flex-col gap-6">
          {errorMsg && (
            <div className="p-3 rounded-sm bg-error-container border border-error/25 text-[13px] text-on-error-container">
              {errorMsg}
            </div>
          )}

          {/* Section 1 */}
          <fieldset className="flex flex-col gap-3">
            <legend className="text-[18px] font-semibold text-on-surface border-b border-outline-variant pb-2 w-full">
              Corridor & Package Identification
            </legend>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="flex flex-col gap-1 sm:col-span-2">
                <label htmlFor="project-title" className="text-[13px] font-semibold text-on-surface">
                  Project / Package Title
                </label>
                <input
                  id="project-title"
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g., NH-44 Nagpur–Adilabad 4-Laning (Package II)"
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="nh-number" className="text-[13px] font-semibold text-on-surface">
                  National Highway Number
                </label>
                <input
                  id="nh-number"
                  type="text"
                  required
                  value={nhNumber}
                  onChange={(e) => setNhNumber(e.target.value)}
                  placeholder="e.g., NH-44"
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="project-code" className="text-[13px] font-semibold text-on-surface">
                  Package / Reference Code
                </label>
                <input
                  id="project-code"
                  type="text"
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="e.g., PRJ-NH44-2026-09"
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant font-mono text-[13px] text-on-surface focus:border-secondary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="state-region" className="text-[13px] font-semibold text-on-surface">
                  State / Regional Office
                </label>
                <select
                  id="state-region"
                  value={stateRegion}
                  onChange={(e) => setStateRegion(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                >
                  <option>Maharashtra — RO Nagpur</option>
                  <option>Gujarat — RO Gandhinagar</option>
                  <option>Uttar Pradesh — RO Varanasi</option>
                  <option>Telangana — RO Hyderabad</option>
                </select>
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="dpr-consultant" className="text-[13px] font-semibold text-on-surface">
                  DPR Consultant Organization
                </label>
                <input
                  id="dpr-consultant"
                  type="text"
                  value={consultant}
                  onChange={(e) => setConsultant(e.target.value)}
                  placeholder="e.g., Highway Infra Consultants Pvt. Ltd."
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                />
              </div>
            </div>
          </fieldset>

          {/* Section 2 */}
          <fieldset className="flex flex-col gap-3">
            <legend className="text-[18px] font-semibold text-on-surface border-b border-outline-variant pb-2 w-full">
              Declared Engineering Baseline
            </legend>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="flex flex-col gap-1">
                <label htmlFor="ch-start" className="text-[13px] font-semibold text-on-surface">
                  Start Chainage
                </label>
                <input
                  id="ch-start"
                  type="text"
                  value={startChainage}
                  onChange={(e) => setStartChainage(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant font-mono text-[13px] text-on-surface focus:border-secondary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="ch-end" className="text-[13px] font-semibold text-on-surface">
                  End Chainage
                </label>
                <input
                  id="ch-end"
                  type="text"
                  value={endChainage}
                  onChange={(e) => setEndChainage(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant font-mono text-[13px] text-on-surface focus:border-secondary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="declared-length" className="text-[13px] font-semibold text-on-surface">
                  Declared Length (km)
                </label>
                <input
                  id="declared-length"
                  type="number"
                  step="0.01"
                  value={declaredLengthKm}
                  onChange={(e) => setDeclaredLengthKm(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface tabular-nums focus:border-secondary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="terrain-class" className="text-[13px] font-semibold text-on-surface">
                  Terrain Classification
                </label>
                <select
                  id="terrain-class"
                  value={terrainClass}
                  onChange={(e) => setTerrainClass(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                >
                  <option>Plain & Rolling (IRC:SP:84)</option>
                  <option>Mountainous / Steep (IRC:SP:48)</option>
                  <option>Urban / Peri-Urban Bypass</option>
                </select>
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="lane-config" className="text-[13px] font-semibold text-on-surface">
                  Lane Configuration
                </label>
                <select
                  id="lane-config"
                  value={laneConfig}
                  onChange={(e) => setLaneConfig(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                >
                  <option>4-Lane Divided Carriageway</option>
                  <option>6-Lane Divided Carriageway</option>
                  <option>2-Lane with Paved Shoulders</option>
                </select>
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="estimated-cost" className="text-[13px] font-semibold text-on-surface">
                  Declared Civil Cost (₹ Cr)
                </label>
                <input
                  id="estimated-cost"
                  type="number"
                  step="0.01"
                  value={declaredCostCr}
                  onChange={(e) => setDeclaredCostCr(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface tabular-nums focus:border-secondary focus:outline-none"
                />
              </div>
            </div>
          </fieldset>

          <div className="pt-3 border-t border-outline-variant flex flex-wrap items-center justify-end gap-3">
            <button
              type="button"
              onClick={() => onNavigate('dashboard')}
              className="px-4 py-2 rounded-sm bg-surface text-primary border border-outline-variant hover:bg-surface-container-low text-[13px] font-semibold cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 px-5 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer transition-colors disabled:opacity-60"
            >
              <FolderPlus className="w-4 h-4" aria-hidden="true" />
              <span>{submitting ? 'Creating...' : 'Create Project & Proceed to Upload'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

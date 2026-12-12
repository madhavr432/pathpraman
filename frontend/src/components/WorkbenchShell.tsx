import React from 'react';
import {
  Info,
  Route as RoadIcon,
  BadgeCheck,
  Plus,
  LayoutDashboard,
  Upload,
  Map,
  ClipboardCheck,
  FileCheck2,
  LogOut,
} from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { DprProject, UserProfile } from '../shared/types';

interface WorkbenchShellProps {
  user: UserProfile;
  projects: DprProject[];
  activeProject: DprProject;
  currentRoute: AppRoute;
  onSelectProject: (projectId: string) => void;
  onNavigate: (route: AppRoute) => void;
  onSignOut: () => void;
  contextHint?: string;
  children: React.ReactNode;
}

export const WorkbenchShell: React.FC<WorkbenchShellProps> = ({
  user,
  projects,
  activeProject,
  currentRoute,
  onSelectProject,
  onNavigate,
  onSignOut,
  contextHint,
  children,
}) => {
  const observationCount = activeProject.observations.length;

  const tabs: Array<{
    route: AppRoute;
    activeRoutes: AppRoute[];
    label: string;
    icon: React.ReactNode;
    count?: number;
  }> = [
    {
      route: 'dashboard',
      activeRoutes: ['dashboard', 'create-project'],
      label: 'Project Dashboard',
      icon: <LayoutDashboard className="w-4 h-4 shrink-0" aria-hidden="true" />,
    },
    {
      route: 'intake',
      activeRoutes: ['intake', 'processing-monitor'],
      label: '1. Project & Document Intake',
      icon: <Upload className="w-4 h-4 shrink-0" aria-hidden="true" />,
    },
    {
      route: 'validation-gis',
      activeRoutes: ['validation-gis'],
      label: '2. Technical Validation & GIS',
      icon: <Map className="w-4 h-4 shrink-0" aria-hidden="true" />,
    },
    {
      route: 'observations',
      activeRoutes: ['observations', 'cross-doc'],
      label: '3. Observations & Evidence',
      icon: <ClipboardCheck className="w-4 h-4 shrink-0" aria-hidden="true" />,
      count: observationCount,
    },
    {
      route: 'reports',
      activeRoutes: ['reports'],
      label: '4. Reports & Audit History',
      icon: <FileCheck2 className="w-4 h-4 shrink-0" aria-hidden="true" />,
    },
  ];

  const showWorkbenchTabs =
    currentRoute !== 'create-project' &&
    currentRoute !== 'profile' &&
    currentRoute !== 'system-states' &&
    currentRoute !== 'cross-doc';

  return (
    <div className="min-h-screen flex flex-col bg-background text-on-surface antialiased">
      {/* Institutional Prototype Notice Bar */}
      <div className="bg-primary-navy-soft text-on-primary-navy-soft border-b border-primary">
        <div className="max-w-[1440px] mx-auto px-6 py-1.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Info className="w-3.5 h-3.5 text-warning-container shrink-0" aria-hidden="true" />
            <span className="text-[11px] font-semibold tracking-[0.3px]">
              Hackathon Prototype — Not an Official NHAI Service.
            </span>
          </div>
          <div className="flex items-center gap-4">
            <span className="text-[13px] text-primary-container">NHAI Innovation Hackathon 8.0</span>
            <button
              type="button"
              onClick={() => onNavigate('landing')}
              className="text-[12px] text-primary-container hover:text-on-primary underline cursor-pointer"
            >
              Public Portal
            </button>
          </div>
        </div>
      </div>

      {/* Primary Institutional Header */}
      <header className="bg-primary text-on-primary border-b border-primary-navy-soft">
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex flex-wrap items-center justify-between gap-4">
          <button
            type="button"
            onClick={() => onNavigate('dashboard')}
            className="flex items-center gap-3 text-left cursor-pointer"
          >
            <div className="w-9 h-9 rounded-sm bg-secondary flex items-center justify-center border border-on-primary/20 shrink-0">
              <RoadIcon className="w-5 h-5 text-on-secondary" aria-hidden="true" />
            </div>
            <div className="flex flex-col">
              <span className="font-headline text-[18px] font-semibold tracking-tight text-on-primary">
                PATHPRAMAN
              </span>
              <span className="text-[13px] text-primary-container">
                Intelligent Highway DPR Review and Validation System
              </span>
            </div>
          </button>

          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => onNavigate('profile')}
              className="hidden sm:flex items-center gap-2 px-3 py-1 rounded-sm bg-primary-navy-soft border border-on-primary/15 hover:border-on-primary/35 text-left transition-colors cursor-pointer"
            >
              <BadgeCheck className="w-4 h-4 text-primary-container shrink-0" aria-hidden="true" />
              <div className="flex flex-col">
                <span className="text-[11px] font-semibold text-on-primary leading-tight">
                  {user.shortName}
                </span>
                <span className="text-[12px] text-primary-container leading-tight">{user.role}</span>
              </div>
            </button>

            <button
              type="button"
              onClick={() => onNavigate('create-project')}
              className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-sm bg-secondary text-on-secondary hover:bg-primary-navy-soft border border-on-primary/20 text-[13px] font-semibold whitespace-nowrap shrink-0 transition-colors cursor-pointer"
            >
              <Plus className="w-4 h-4 shrink-0" aria-hidden="true" />
              <span>New DPR Project</span>
            </button>

            <button
              type="button"
              onClick={onSignOut}
              aria-label="Sign out"
              title="Sign out"
              className="p-2 rounded-sm bg-primary-navy-soft text-primary-container hover:text-on-primary border border-on-primary/15 cursor-pointer"
            >
              <LogOut className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Four-Tab Workbench Navigation */}
        {showWorkbenchTabs && (
          <nav aria-label="Workbench navigation" className="bg-surface border-b border-outline-variant text-on-surface">
            <div className="max-w-[1440px] mx-auto px-6">
              <div role="tablist" aria-label="Primary sections" className="flex items-center gap-6 overflow-x-auto">
                {tabs.map((tab) => {
                  const isActive = tab.activeRoutes.includes(currentRoute);
                  return (
                    <button
                      key={tab.route}
                      type="button"
                      role="tab"
                      aria-selected={isActive}
                      onClick={() => onNavigate(tab.route)}
                      className={`inline-flex items-center gap-2 py-3 border-b-2 text-[13px] font-semibold whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
                        isActive
                          ? 'border-secondary text-primary'
                          : 'border-transparent text-muted hover:text-on-surface'
                      }`}
                    >
                      {tab.icon}
                      <span>{tab.label}</span>
                      {typeof tab.count === 'number' && (
                        <span className="inline-flex items-center justify-center px-1.5 py-0.5 rounded-sm bg-primary-container text-on-primary-container text-[11px] font-semibold tabular-nums">
                          {tab.count}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          </nav>
        )}
      </header>

      {/* Active Project Context Strip */}
      {showWorkbenchTabs && currentRoute !== 'dashboard' && (
        <div className="bg-primary-container border-b border-outline-variant">
          <div className="max-w-[1440px] mx-auto px-6 py-2 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <select
                aria-label="Active DPR Project"
                value={activeProject.id}
                onChange={(e) => onSelectProject(e.target.value)}
                className="font-mono text-[12px] text-primary bg-surface px-2.5 py-1 rounded-sm border border-outline-variant focus:border-secondary focus:outline-none cursor-pointer"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.code}
                  </option>
                ))}
              </select>
              <span className="font-title text-[15px] font-semibold text-on-primary-container">
                {activeProject.title}
              </span>
              <span className="font-mono text-[12px] text-on-surface-variant tabular-nums">
                {activeProject.startChainage} – {activeProject.endChainage} ({activeProject.declaredLengthKm.toFixed(2)} km)
              </span>
            </div>
            <div className="flex items-center gap-3">
              {contextHint ? (
                <span className="text-[13px] text-on-primary-container">{contextHint}</span>
              ) : (
                <span className="px-2 py-0.5 rounded-sm bg-surface text-on-surface-variant border border-outline-variant text-[11px] font-semibold">
                  {activeProject.isDemoDataset ? 'Demo Dataset' : 'Registered Project'}
                </span>
              )}
            </div>
          </div>
        </div>
      )}

      <main className="flex-1 flex flex-col">{children}</main>

      <footer className="bg-surface border-t border-outline-variant mt-auto">
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex flex-wrap items-center justify-between gap-4">
          <span className="text-[13px] text-muted">
            PATHPRAMAN • Hackathon Prototype — Not an Official NHAI Service.
          </span>
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => onNavigate('system-states')}
              className="text-[13px] text-secondary hover:underline cursor-pointer"
            >
              System States Reference
            </button>
            <button
              type="button"
              onClick={() => onNavigate('profile')}
              className="text-[13px] text-secondary hover:underline cursor-pointer"
            >
              Profile & Settings
            </button>
            <span className="text-[13px] text-muted">
              Automated findings require human engineering sign-off.
            </span>
          </div>
        </div>
      </footer>
    </div>
  );
};

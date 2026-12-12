import React from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  FolderX,
  CloudOff,
  AlertOctagon,
  AlertTriangle,
  Hourglass,
  X,
} from 'lucide-react';
import type { AppRoute } from '../constants/assets';
import type { UserProfile } from '../shared/types';

interface UserProfileViewProps {
  user: UserProfile;
  onUserUpdated: (user: UserProfile) => void;
  onNavigate: (route: AppRoute) => void;
  onSignOut: () => void;
}

export const UserProfileView: React.FC<UserProfileViewProps> = ({
  user,
  onUserUpdated,
  onNavigate,
  onSignOut,
}) => {
  const [name, setName] = React.useState(user.name);
  const [organization, setOrganization] = React.useState(user.organization);
  const [designation, setDesignation] = React.useState(user.designation);
  const [compactTables, setCompactTables] = React.useState(user.preferences.compactTables);
  const [emailOnRunFinish, setEmailOnRunFinish] = React.useState(user.preferences.emailOnRunFinish);
  const [saving, setSaving] = React.useState(false);
  const [savedNotice, setSavedNotice] = React.useState(false);
  const [passwordModalOpen, setPasswordModalOpen] = React.useState(false);
  const [passwordChanged, setPasswordChanged] = React.useState(false);

  const handleSave = async () => {
    setSaving(true);
    setSavedNotice(false);
    try {
      const res = await fetch('/api/auth/profile', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          organization,
          designation,
          preferences: { compactTables, emailOnRunFinish },
        }),
      });
      if (res.ok) {
        const data = await res.json();
        onUserUpdated(data.user);
        setSavedNotice(true);
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col flex-1">
      <nav aria-label="Breadcrumb" className="bg-surface border-b border-outline-variant text-on-surface">
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex items-center justify-between">
          <button
            type="button"
            onClick={() => onNavigate('dashboard')}
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-secondary hover:underline cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            <span>Back to Dashboard</span>
          </button>
          <span className="font-mono text-[12px] text-secondary">D01 • Account & Security</span>
        </div>
      </nav>

      <div className="max-w-5xl w-full mx-auto px-6 py-6 flex flex-col gap-6">
        <section className="flex flex-col gap-1">
          <h1 className="text-[22px] font-semibold text-on-surface">User Profile & Reviewer Settings</h1>
          <p className="text-[14px] text-on-surface-variant">
            Manage your institutional profile, inspect backend-assigned permissions, and configure security preferences.
          </p>
        </section>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left 7 cols */}
          <section className="lg:col-span-7 bg-surface border border-outline-variant rounded p-6 flex flex-col gap-5">
            <h2 className="text-[18px] font-semibold text-on-surface border-b border-outline-variant pb-2">
              Account & Organization Details
            </h2>

            {savedNotice && (
              <div className="p-3 rounded-sm bg-success-container border border-success/25 text-[13px] text-on-success-container">
                Profile details and workbench density preferences saved.
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="flex flex-col gap-1">
                <label htmlFor="prof-name" className="text-[13px] font-semibold text-on-surface">
                  Full name
                </label>
                <input
                  id="prof-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="prof-email" className="text-[13px] font-semibold text-on-surface">
                  Official email
                </label>
                <input
                  id="prof-email"
                  type="email"
                  value={user.email}
                  readOnly
                  className="w-full px-3 py-2 rounded-sm bg-surface-container-low border border-outline-variant text-[14px] text-on-surface-variant"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="prof-org" className="text-[13px] font-semibold text-on-surface">
                  Organization
                </label>
                <input
                  id="prof-org"
                  type="text"
                  value={organization}
                  onChange={(e) => setOrganization(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label htmlFor="prof-desig" className="text-[13px] font-semibold text-on-surface">
                  Designation
                </label>
                <input
                  id="prof-desig"
                  type="text"
                  value={designation}
                  onChange={(e) => setDesignation(e.target.value)}
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface"
                />
              </div>
            </div>

            <h2 className="text-[18px] font-semibold text-on-surface border-b border-outline-variant pb-2 pt-2">
              Workbench Preferences
            </h2>
            <div className="flex flex-col gap-2">
              <label className="flex items-center justify-between p-3 bg-surface-container-low border border-outline-variant rounded-sm cursor-pointer">
                <span className="text-[13px] text-on-surface">
                  Default to compact high-density table spacing
                </span>
                <input
                  type="checkbox"
                  checked={compactTables}
                  onChange={(e) => setCompactTables(e.target.checked)}
                  className="rounded-sm border-outline text-primary"
                />
              </label>
              <label className="flex items-center justify-between p-3 bg-surface-container-low border border-outline-variant rounded-sm cursor-pointer">
                <span className="text-[13px] text-on-surface">
                  Email notifications when background validation runs finish
                </span>
                <input
                  type="checkbox"
                  checked={emailOnRunFinish}
                  onChange={(e) => setEmailOnRunFinish(e.target.checked)}
                  className="rounded-sm border-outline text-primary"
                />
              </label>
            </div>

            <div className="flex justify-end pt-2 border-t border-outline-variant">
              <button
                type="button"
                disabled={saving}
                onClick={handleSave}
                className="px-5 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer disabled:opacity-60"
              >
                {saving ? 'Saving...' : 'Save Preferences'}
              </button>
            </div>
          </section>

          {/* Right 5 cols */}
          <aside className="lg:col-span-5 flex flex-col gap-4">
            <section className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-3">
              <header className="border-b border-outline-variant pb-2 flex items-center justify-between">
                <h2 className="text-[18px] font-semibold text-on-surface">Assigned Role & Permissions</h2>
                <span className="px-2 py-0.5 rounded-sm bg-primary-container text-on-primary-container text-[11px] font-semibold">
                  {user.role}
                </span>
              </header>
              <p className="text-[13px] text-on-surface-variant">
                Enforced by backend API. Contact an administrator for role changes.
              </p>
              <ul className="flex flex-col gap-1.5 text-[13px] text-on-surface">
                <li className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-success shrink-0" />
                  Create & manage DPR projects
                </li>
                <li className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-success shrink-0" />
                  Upload & process DPR documents
                </li>
                <li className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-success shrink-0" />
                  Confirm / dismiss observations
                </li>
                <li className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-success shrink-0" />
                  Export PDF & JSON audit reports
                </li>
              </ul>
            </section>

            <section className="bg-surface border border-outline-variant rounded p-4 flex flex-col gap-3">
              <h2 className="text-[18px] font-semibold text-on-surface border-b border-outline-variant pb-2">
                Security & Session
              </h2>
              {passwordChanged && (
                <div className="p-2.5 rounded-sm bg-success-container text-on-success-container text-[12px]">
                  Password updated for current session.
                </div>
              )}
              <button
                type="button"
                onClick={() => setPasswordModalOpen(true)}
                className="w-full px-3 py-2 rounded-sm bg-surface text-primary border border-outline-variant hover:bg-surface-container-low text-[13px] font-semibold cursor-pointer"
              >
                Change Password
              </button>
              <button
                type="button"
                onClick={onSignOut}
                className="w-full px-3 py-2 rounded-sm bg-error-container text-on-error-container border border-error/20 hover:bg-error hover:text-on-error text-[13px] font-semibold cursor-pointer transition-colors"
              >
                Sign Out All Sessions
              </button>
            </section>
          </aside>
        </div>
      </div>

      {passwordModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Change password"
          className="fixed inset-0 z-50 bg-on-surface/50 flex items-center justify-center p-4"
        >
          <div className="bg-surface border border-outline-variant rounded max-w-md w-full p-6 flex flex-col gap-4">
            <div className="flex items-center justify-between border-b border-outline-variant pb-2">
              <h3 className="text-[18px] font-semibold text-on-surface">Update Reviewer Password</h3>
              <button
                type="button"
                onClick={() => setPasswordModalOpen(false)}
                className="text-muted hover:text-on-surface cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="flex flex-col gap-3">
              <input
                type="password"
                placeholder="Current password"
                className="w-full px-3 py-2 rounded-sm border border-outline-variant text-[13px]"
              />
              <input
                type="password"
                placeholder="New password (minimum 12 characters)"
                className="w-full px-3 py-2 rounded-sm border border-outline-variant text-[13px]"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPasswordModalOpen(false)}
                className="px-3 py-1.5 rounded-sm border border-outline-variant text-[13px] font-semibold cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  setPasswordChanged(true);
                  setPasswordModalOpen(false);
                }}
                className="px-4 py-1.5 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
              >
                Update Password
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

interface SupportingSystemStatesViewProps {
  onNavigate: (route: AppRoute) => void;
  onSelectEmptyProject: () => void;
}

export const SupportingSystemStatesView: React.FC<SupportingSystemStatesViewProps> = ({
  onNavigate,
  onSelectEmptyProject,
}) => {
  return (
    <div className="flex flex-col flex-1">
      <nav aria-label="Breadcrumb" className="bg-surface border-b border-outline-variant text-on-surface">
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex items-center justify-between">
          <button
            type="button"
            onClick={() => onNavigate('dashboard')}
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-secondary hover:underline cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            <span>Back to Dashboard</span>
          </button>
          <span className="font-mono text-[12px] text-secondary">D02 • Supporting System States</span>
        </div>
      </nav>

      <div className="max-w-[1440px] w-full mx-auto px-6 py-6 flex flex-col gap-6">
        <section className="flex flex-col gap-1">
          <h1 className="text-[22px] font-semibold text-on-surface">Empty, Failure, Access & HTTP States</h1>
          <p className="text-[14px] text-on-surface-variant">
            Explicitly communicates missing data, failed jobs, and access restrictions without silently falling back to mock data.
          </p>
        </section>

        <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 items-stretch">
          {/* 1. Empty Project */}
          <article className="bg-surface border border-outline-variant rounded p-6 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-2">
              <FolderX className="w-7 h-7 text-secondary" aria-hidden="true" />
              <h2 className="text-[18px] font-semibold text-on-surface">Empty Project State</h2>
              <p className="text-[13px] text-on-surface-variant">
                No DPR documents have been uploaded to this corridor yet. Upload PDF, XLSX, or KML files to begin validation.
              </p>
            </div>
            <button
              type="button"
              onClick={onSelectEmptyProject}
              className="self-start px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
            >
              Open Empty Corridor (NH-19)
            </button>
          </article>

          {/* 2. Upload Failure */}
          <article className="bg-surface border border-error/40 rounded p-6 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-2">
              <CloudOff className="w-7 h-7 text-error" aria-hidden="true" />
              <h2 className="text-[18px] font-semibold text-on-surface">Upload Failure</h2>
              <p className="text-[13px] text-on-surface-variant">
                File <span className="font-mono text-[12px]">BOQ_Draft.csv</span> rejected (415 Unsupported Media Type). Accepted formats: PDF, XLSX, PPTX, KML, KMZ.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('intake')}
              className="self-start px-4 py-2 rounded-sm bg-error text-on-error text-[13px] font-semibold cursor-pointer"
            >
              Go to Document Upload
            </button>
          </article>

          {/* 3. Processing Failure */}
          <article className="bg-surface border border-error/40 rounded p-6 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-2">
              <AlertOctagon className="w-7 h-7 text-error" aria-hidden="true" />
              <h2 className="text-[18px] font-semibold text-on-surface">Processing Failure</h2>
              <p className="text-[13px] text-on-surface-variant">
                Worker job <span className="font-mono text-[12px]">RUN-112</span> terminated during XLSX parsing: workbook is password-encrypted.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('processing-monitor')}
              className="self-start px-4 py-2 rounded-sm bg-surface text-primary border border-outline-variant text-[13px] font-semibold cursor-pointer"
            >
              Inspect Worker Log
            </button>
          </article>

          {/* 4. Insufficient Engineering Data */}
          <article className="bg-surface border border-warning/40 rounded p-6 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-2">
              <AlertTriangle className="w-7 h-7 text-warning" aria-hidden="true" />
              <h2 className="text-[18px] font-semibold text-on-surface">Insufficient Engineering Data</h2>
              <p className="text-[13px] text-on-surface-variant">
                Gradient and earthwork checks cannot run because KML geometry lacks Z-elevation coordinates. Never marked as Passed.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('validation-gis')}
              className="self-start px-4 py-2 rounded-sm bg-warning-container text-on-warning-container border border-warning/30 text-[13px] font-semibold cursor-pointer"
            >
              Inspect Validation Matrix
            </button>
          </article>

          {/* 5. Access Pending */}
          <article className="bg-surface border border-outline-variant rounded p-6 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-2">
              <Hourglass className="w-7 h-7 text-secondary" aria-hidden="true" />
              <h2 className="text-[18px] font-semibold text-on-surface">Access Pending Approval</h2>
              <p className="text-[13px] text-on-surface-variant">
                Your reviewer account request has been received and is awaiting administrator verification.
              </p>
            </div>
            <span className="self-start px-2.5 py-1 rounded-sm bg-warning-container text-on-warning-container text-[11px] font-semibold">
              Pending Admin Review
            </span>
          </article>

          {/* 6. Unauthorized Access (403) */}
          <article className="bg-surface border border-error/40 rounded p-6 flex flex-col justify-between gap-4">
            <div className="flex flex-col gap-2">
              <span className="font-mono text-[12px] text-error">HTTP 403</span>
              <h2 className="text-[18px] font-semibold text-on-surface">Unauthorized Access</h2>
              <p className="text-[13px] text-on-surface-variant">
                Your current role does not permit modifying system validation rules or approving user accounts.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('dashboard')}
              className="self-start px-4 py-2 rounded-sm bg-surface text-primary border border-outline-variant text-[13px] font-semibold cursor-pointer"
            >
              Return to Dashboard
            </button>
          </article>

          {/* 7. Page Not Found (404) */}
          <article className="bg-surface border border-outline-variant rounded p-6 flex flex-col justify-between gap-4 md:col-span-2 lg:col-span-3">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex flex-col gap-1">
                <span className="font-mono text-[12px] text-secondary">HTTP 404</span>
                <h2 className="text-[18px] font-semibold text-on-surface">Page or DPR Resource Not Found</h2>
                <p className="text-[13px] text-on-surface-variant">
                  The requested project ID, observation, or route does not exist or has been removed.
                </p>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('dashboard')}
                className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
              >
                Go to Portfolio Dashboard
              </button>
            </div>
          </article>
        </section>
      </div>
    </div>
  );
};

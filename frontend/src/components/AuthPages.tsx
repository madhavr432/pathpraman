import React from 'react';
import {
  Route as RoadIcon,
  Info,
  ArrowLeft,
  Eye,
  EyeOff,
  Lock,
  ShieldAlert,
  UserPlus,
  CheckCircle2,
  Hourglass,
} from 'lucide-react';
import { AUTH_CORRIDOR_IMAGE, type AppRoute } from '../constants/assets';
import type { UserProfile } from '../shared/types';

interface SignInPageProps {
  onNavigate: (route: AppRoute) => void;
  onLoginSuccess: (user: UserProfile) => void;
}

export const SignInPage: React.FC<SignInPageProps> = ({ onNavigate, onLoginSuccess }) => {
  const [identifier, setIdentifier] = React.useState('r.deshmukh@highway-review.org');
  const [password, setPassword] = React.useState('');
  const [showPassword, setShowPassword] = React.useState(false);
  const [remember, setRemember] = React.useState(true);
  const [loading, setLoading] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState('');
  const [forgotNotice, setForgotNotice] = React.useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    if (!identifier.trim() || !password.trim()) {
      setErrorMsg('Please enter both your reviewer email and password.');
      return;
    }
    setLoading(true);
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ identifier, remember }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErrorMsg(data.error || 'Authentication failed.');
      } else {
        onLoginSuccess(data.user);
      }
    } catch {
      setErrorMsg('Unable to reach authentication server.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-12 bg-background text-on-surface">
      {/* Left Section */}
      <aside className="lg:col-span-6 bg-primary text-on-primary relative overflow-hidden flex flex-col justify-between p-6 lg:p-12 min-h-[320px]">
        <img
          src={AUTH_CORRIDOR_IMAGE}
          alt="Aerial view of a divided national highway corridor and bridge structure"
          referrerPolicy="no-referrer"
          className="absolute inset-0 w-full h-full object-cover opacity-30"
        />
        <div className="absolute inset-0 bg-primary/80" />

        <svg
          className="absolute inset-0 w-full h-full opacity-15 pointer-events-none"
          viewBox="0 0 600 800"
          fill="none"
          aria-hidden="true"
        >
          <path d="M80 720 C 160 560, 280 420, 520 120" stroke="#FFFFFF" strokeWidth="2" strokeDasharray="6 6" />
          <circle cx="195" cy="520" r="5" fill="#FFFFFF" />
          <circle cx="350" cy="330" r="5" fill="#FFFFFF" />
        </svg>

        <div className="relative flex items-center justify-between gap-4">
          <button
            type="button"
            onClick={() => onNavigate('landing')}
            className="flex items-center gap-3 text-left cursor-pointer"
          >
            <div className="w-10 h-10 rounded-sm bg-secondary flex items-center justify-center border border-on-primary/20">
              <RoadIcon className="w-5 h-5 text-on-secondary" aria-hidden="true" />
            </div>
            <div className="flex flex-col">
              <span className="font-headline text-[18px] font-semibold text-on-primary tracking-tight">PATHPRAMAN</span>
              <span className="text-[13px] text-primary-container">NHAI Innovation Hackathon 8.0</span>
            </div>
          </button>
        </div>

        <div className="relative flex flex-col gap-4 my-6 max-w-lg">
          <h1 className="font-display text-[26px] md:text-[32px] font-bold text-on-primary text-balance">
            Evidence-Driven Highway DPR Review
          </h1>
          <p className="text-[14px] text-primary-container">
            Sign in to access project document packages, cross-document consistency checks, GIS alignment layers, and traceable engineering audit reports.
          </p>
          <div className="grid grid-cols-2 gap-4 pt-4 border-t border-on-primary/20">
            <div className="flex flex-col gap-0.5">
              <span className="text-[11px] font-semibold text-primary-container uppercase">Access Control</span>
              <span className="text-[13px] text-on-primary">Backend Role-Based</span>
            </div>
            <div className="flex flex-col gap-0.5">
              <span className="text-[11px] font-semibold text-primary-container uppercase">Audit Model</span>
              <span className="text-[13px] text-on-primary">Human Sign-Off Required</span>
            </div>
          </div>
        </div>

        <div className="relative flex items-center gap-2 pt-3 border-t border-on-primary/15">
          <Info className="w-4 h-4 text-warning-container shrink-0" aria-hidden="true" />
          <span className="text-[11px] font-semibold text-primary-container">
            Hackathon Prototype — Not an Official NHAI Service.
          </span>
        </div>
      </aside>

      {/* Right Section */}
      <main className="lg:col-span-6 flex flex-col justify-between p-6 lg:p-12 bg-background">
        <div className="flex items-center justify-between">
          <button
            type="button"
            onClick={() => onNavigate('landing')}
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-secondary hover:underline cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            <span>Back to Public Home</span>
          </button>
          <span className="font-mono text-[12px] text-on-surface-variant">/login</span>
        </div>

        <div className="w-full max-w-md mx-auto my-auto py-6">
          <section className="bg-surface border border-outline-variant rounded p-6 flex flex-col gap-5">
            <header className="flex flex-col gap-1 border-b border-outline-variant pb-3">
              <h2 className="text-[22px] font-semibold text-on-surface">Welcome back</h2>
              <p className="text-[13px] text-on-surface-variant">
                Sign in with your authorized reviewer or administrator credentials.
              </p>
            </header>

            {errorMsg && (
              <div className="p-3 rounded-sm bg-error-container border border-error/25 text-[13px] text-on-error-container">
                {errorMsg}
              </div>
            )}

            {forgotNotice && (
              <div className="p-3 rounded-sm bg-primary-container border border-primary/20 text-[13px] text-on-primary-container">
                Password reset requests are routed to your Regional Office Administrator. For hackathon evaluation, the pre-filled Lead Reviewer credentials are ready to use.
              </div>
            )}

            <form onSubmit={handleSubmit} className="flex flex-col gap-4">
              <div className="flex flex-col gap-1">
                <label htmlFor="identifier" className="text-[13px] font-semibold text-on-surface">
                  Email or username
                </label>
                <input
                  id="identifier"
                  type="text"
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="reviewer@organization.org"
                  className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface placeholder:text-muted focus:border-secondary focus:outline-none"
                />
              </div>

              <div className="flex flex-col gap-1">
                <div className="flex items-center justify-between">
                  <label htmlFor="password" className="text-[13px] font-semibold text-on-surface">
                    Password
                  </label>
                  <button
                    type="button"
                    onClick={() => setForgotNotice((v) => !v)}
                    className="text-[12px] font-semibold text-secondary hover:underline cursor-pointer"
                  >
                    Forgot password?
                  </button>
                </div>
                <div className="relative">
                  <input
                    id="password"
                    type={showPassword ? 'text' : 'password'}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full pl-3 pr-10 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface placeholder:text-muted focus:border-secondary focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-on-surface cursor-pointer"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between">
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={remember}
                    onChange={(e) => setRemember(e.target.checked)}
                    className="rounded-sm border-outline text-primary"
                  />
                  <span className="text-[13px] text-on-surface-variant">Remember this session</span>
                </label>
                <span className="font-mono text-[11px] text-muted">Demo account ready</span>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold transition-colors cursor-pointer disabled:opacity-60"
              >
                <Lock className="w-4 h-4" aria-hidden="true" />
                <span>{loading ? 'Signing In...' : 'Secure Sign In'}</span>
              </button>
            </form>

            <footer className="pt-3 border-t border-outline-variant flex flex-wrap items-center justify-between gap-2">
              <span className="text-[13px] text-on-surface-variant">Need an engineering reviewer account?</span>
              <button
                type="button"
                onClick={() => onNavigate('register')}
                className="text-[13px] font-semibold text-secondary hover:underline cursor-pointer"
              >
                Request Access
              </button>
            </footer>
          </section>
        </div>

        <footer className="flex flex-wrap items-center justify-between gap-2 text-on-surface-variant text-[13px]">
          <span>Role permissions are enforced by the backend API.</span>
          <span>PATHPRAMAN • NHAI Hackathon 8.0</span>
        </footer>
      </main>
    </div>
  );
};

export const RequestAccessPage: React.FC<{ onNavigate: (route: AppRoute) => void }> = ({ onNavigate }) => {
  const [step, setStep] = React.useState<1 | 2 | 3 | 4>(1);
  const [fullName, setFullName] = React.useState('');
  const [email, setEmail] = React.useState('');
  const [phone, setPhone] = React.useState('');
  const [organization, setOrganization] = React.useState('');
  const [designation, setDesignation] = React.useState('');
  const [department, setDepartment] = React.useState('');
  const [requestedRole, setRequestedRole] = React.useState('highway_engineer');
  const [password, setPassword] = React.useState('');
  const [confirmPassword, setConfirmPassword] = React.useState('');
  const [acceptedTerms, setAcceptedTerms] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState('');
  const [submitted, setSubmitted] = React.useState(false);
  const [submitting, setSubmitting] = React.useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    if (!fullName.trim() || !email.trim()) {
      setErrorMsg('Please complete Personal Info (Full name and Official email).');
      setStep(1);
      return;
    }
    if (password && password !== confirmPassword) {
      setErrorMsg('Passwords do not match.');
      setStep(3);
      return;
    }
    if (!acceptedTerms) {
      setErrorMsg('Please accept the PATHPRAMAN Privacy Policy and Terms of Use.');
      setStep(3);
      return;
    }
    setSubmitting(true);
    try {
      const res = await fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: fullName,
          email,
          phone,
          organization,
          designation,
          department,
          requestedRole,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setErrorMsg(data.error || 'Submission failed.');
      } else {
        setSubmitted(true);
        setStep(4);
      }
    } catch {
      setErrorMsg('Unable to submit access request.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-12 bg-background text-on-surface">
      {/* Left Context */}
      <aside className="lg:col-span-5 bg-primary text-on-primary relative overflow-hidden flex flex-col justify-between p-6 lg:p-12 min-h-[320px]">
        <img
          src={AUTH_CORRIDOR_IMAGE}
          alt="Aerial view of a divided national highway corridor and bridge structure"
          referrerPolicy="no-referrer"
          className="absolute inset-0 w-full h-full object-cover opacity-25"
        />
        <div className="absolute inset-0 bg-primary/85" />

        <div className="relative flex items-center gap-3">
          <div className="w-10 h-10 rounded-sm bg-secondary flex items-center justify-center border border-on-primary/20">
            <RoadIcon className="w-5 h-5 text-on-secondary" aria-hidden="true" />
          </div>
          <div className="flex flex-col">
            <span className="font-headline text-[18px] font-semibold text-on-primary tracking-tight">PATHPRAMAN</span>
            <span className="text-[13px] text-primary-container">NHAI Innovation Hackathon 8.0</span>
          </div>
        </div>

        <div className="relative flex flex-col gap-4 my-6 max-w-md">
          <span className="font-mono text-[12px] text-primary-container uppercase">Account Onboarding</span>
          <h1 className="font-display text-[26px] md:text-[32px] font-bold text-on-primary text-balance">
            Request Reviewer Access
          </h1>
          <p className="text-[14px] text-primary-container">
            Submit your engineering credentials and organizational role. Privileged reviewer and administrator permissions require backend administrator approval before activation.
          </p>

          <div className="p-3.5 rounded-sm bg-primary-navy-soft border border-on-primary/20 flex items-start gap-2.5">
            <ShieldAlert className="w-4 h-4 text-primary-container shrink-0 mt-0.5" aria-hidden="true" />
            <p className="text-[13px] text-primary-container">
              Users cannot self-assign privileged roles. Requested roles are verified against the institutional directory.
            </p>
          </div>
        </div>

        <div className="relative flex items-center gap-2 pt-3 border-t border-on-primary/15">
          <Info className="w-4 h-4 text-warning-container shrink-0" aria-hidden="true" />
          <span className="text-[11px] font-semibold text-primary-container">
            Hackathon Prototype — Not an Official NHAI Service.
          </span>
        </div>
      </aside>

      {/* Right Multi-Step Registration */}
      <main className="lg:col-span-7 flex flex-col justify-between p-6 lg:p-12 bg-background">
        <div className="flex items-center justify-between">
          <button
            type="button"
            onClick={() => onNavigate('login')}
            className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-secondary hover:underline cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            <span>Back to Sign In</span>
          </button>
          <span className="font-mono text-[12px] text-on-surface-variant">/register</span>
        </div>

        <div className="w-full max-w-2xl mx-auto my-auto py-6">
          <section className="bg-surface border border-outline-variant rounded p-6 flex flex-col gap-5">
            <div className="grid grid-cols-4 gap-2 border-b border-outline-variant pb-3">
              {[
                { id: 1 as const, label: '1. Personal Info' },
                { id: 2 as const, label: '2. Professional' },
                { id: 3 as const, label: '3. Security' },
                { id: 4 as const, label: '4. Verification' },
              ].map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setStep(s.id)}
                  className={`text-left pb-1 border-b-2 text-[11px] font-semibold cursor-pointer ${
                    step === s.id ? 'border-secondary text-primary' : 'border-transparent text-on-surface-variant'
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>

            {errorMsg && (
              <div className="p-3 rounded-sm bg-error-container border border-error/25 text-[13px] text-on-error-container">
                {errorMsg}
              </div>
            )}

            {submitted ? (
              <div className="py-6 flex flex-col gap-4">
                <div className="flex items-center gap-3">
                  <Hourglass className="w-7 h-7 text-secondary" aria-hidden="true" />
                  <div>
                    <h2 className="text-[18px] font-semibold text-on-surface">Access Pending Approval</h2>
                    <p className="text-[13px] text-on-surface-variant">
                      Request for <span className="font-mono text-primary">{email}</span> has been queued for administrator review.
                    </p>
                  </div>
                </div>
                <div className="p-3.5 rounded-sm bg-warning-container border border-warning/20 flex items-center justify-between">
                  <span className="text-[13px] text-on-warning-container">
                    Status: Pending Admin Review ({requestedRole})
                  </span>
                  <CheckCircle2 className="w-4 h-4 text-warning" aria-hidden="true" />
                </div>
                <div className="flex items-center gap-3 pt-2">
                  <button
                    type="button"
                    onClick={() => onNavigate('login')}
                    className="px-4 py-2 rounded-sm bg-primary text-on-primary text-[13px] font-semibold cursor-pointer"
                  >
                    Return to Sign In
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSubmitted(false);
                      setStep(1);
                    }}
                    className="px-4 py-2 rounded-sm bg-surface text-primary border border-outline-variant text-[13px] font-semibold cursor-pointer"
                  >
                    Submit Another Request
                  </button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="flex flex-col gap-5">
                {/* Step 1 */}
                <div className="flex flex-col gap-3">
                  <div>
                    <h2 className="text-[18px] font-semibold text-on-surface">Personal Information</h2>
                    <p className="text-[13px] text-on-surface-variant">
                      Provide your official name and institutional email address.
                    </p>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="flex flex-col gap-1 sm:col-span-2">
                      <label htmlFor="full-name" className="text-[13px] font-semibold text-on-surface">
                        Full name
                      </label>
                      <input
                        id="full-name"
                        type="text"
                        required
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="e.g., Rajeshwar Deshmukh"
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <label htmlFor="email" className="text-[13px] font-semibold text-on-surface">
                        Official email address
                      </label>
                      <input
                        id="email"
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="r.deshmukh@highway-consult.org"
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <label htmlFor="phone" className="text-[13px] font-semibold text-on-surface">
                        Phone number (optional)
                      </label>
                      <input
                        id="phone"
                        type="tel"
                        value={phone}
                        onChange={(e) => setPhone(e.target.value)}
                        placeholder="+91 98XXX XXXXX"
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      />
                    </div>
                  </div>
                </div>

                {/* Step 2 */}
                <div className="flex flex-col gap-3 pt-4 border-t border-outline-variant">
                  <div>
                    <h2 className="text-[18px] font-semibold text-on-surface">Professional & Role Details</h2>
                    <p className="text-[13px] text-on-surface-variant">
                      Requested roles are subject to administrator verification.
                    </p>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="flex flex-col gap-1">
                      <label htmlFor="organization" className="text-[13px] font-semibold text-on-surface">
                        Organization
                      </label>
                      <input
                        id="organization"
                        type="text"
                        value={organization}
                        onChange={(e) => setOrganization(e.target.value)}
                        placeholder="e.g., Central Highway Design Unit"
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <label htmlFor="designation" className="text-[13px] font-semibold text-on-surface">
                        Designation
                      </label>
                      <input
                        id="designation"
                        type="text"
                        value={designation}
                        onChange={(e) => setDesignation(e.target.value)}
                        placeholder="e.g., Senior Highway Engineer"
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <label htmlFor="department" className="text-[13px] font-semibold text-on-surface">
                        Department / Division
                      </label>
                      <input
                        id="department"
                        type="text"
                        value={department}
                        onChange={(e) => setDepartment(e.target.value)}
                        placeholder="e.g., Alignment & GIS Cell"
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <label htmlFor="requested-role" className="text-[13px] font-semibold text-on-surface">
                        Requested account role
                      </label>
                      <select
                        id="requested-role"
                        value={requestedRole}
                        onChange={(e) => setRequestedRole(e.target.value)}
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      >
                        <option value="highway_engineer">Highway Engineer</option>
                        <option value="dpr_consultant">DPR Consultant</option>
                        <option value="technical_reviewer">Technical Reviewer</option>
                        <option value="project_officer">Project Officer</option>
                      </select>
                    </div>
                  </div>
                </div>

                {/* Step 3 */}
                <div className="flex flex-col gap-3 pt-4 border-t border-outline-variant">
                  <h2 className="text-[18px] font-semibold text-on-surface">Account Security</h2>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="flex flex-col gap-1">
                      <label htmlFor="reg-password" className="text-[13px] font-semibold text-on-surface">
                        Password
                      </label>
                      <input
                        id="reg-password"
                        type="password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="Minimum 12 characters"
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <label htmlFor="reg-confirm" className="text-[13px] font-semibold text-on-surface">
                        Confirm password
                      </label>
                      <input
                        id="reg-confirm"
                        type="password"
                        value={confirmPassword}
                        onChange={(e) => setConfirmPassword(e.target.value)}
                        placeholder="Re-enter password"
                        className="w-full px-3 py-2 rounded-sm bg-surface border border-outline-variant text-[14px] text-on-surface focus:border-secondary focus:outline-none"
                      />
                    </div>
                  </div>
                  <label className="inline-flex items-start gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={acceptedTerms}
                      onChange={(e) => setAcceptedTerms(e.target.checked)}
                      className="mt-0.5 rounded-sm border-outline text-primary"
                    />
                    <span className="text-[13px] text-on-surface-variant">
                      I accept the PATHPRAMAN Privacy Policy and Terms of Use, and acknowledge this is a hackathon prototype.
                    </span>
                  </label>
                </div>

                <div className="pt-3 border-t border-outline-variant flex flex-wrap items-center justify-between gap-3">
                  <span className="text-[13px] text-on-surface-variant">Approval status will be sent via email.</span>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold cursor-pointer transition-colors disabled:opacity-60"
                  >
                    <UserPlus className="w-4 h-4" aria-hidden="true" />
                    <span>{submitting ? 'Submitting...' : 'Submit Access Request'}</span>
                  </button>
                </div>
              </form>
            )}
          </section>
        </div>

        <footer className="flex flex-wrap items-center justify-between gap-2 text-on-surface-variant text-[13px]">
          <span>Backend administrator approval required for reviewer privileges.</span>
          <span>PATHPRAMAN • NHAI Hackathon 8.0</span>
        </footer>
      </main>
    </div>
  );
};

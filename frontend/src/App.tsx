import React, { useState } from 'react';
import type { AppRoute } from './constants/assets';
import { AUTH_CORRIDOR_IMAGE } from './constants/assets';
import { PublicShell } from './components/PublicShell';
import {
  PublicLandingPage,
  AboutPage,
  CapabilitiesPage,
  HowItWorksPage,
  TechnologyPage,
} from './components/PublicPages';
import { Api, type AuthUser } from './api';
import { DprReviewWorkbench } from './components/DprReviewWorkbench';
import { FloatingChatbot } from './components/FloatingChatbot';

const btn = 'px-3 py-2 rounded bg-primary text-white text-sm font-semibold disabled:opacity-50';
const field = 'border border-outline-variant rounded p-2 bg-white text-sm w-full';

export default function App() {
  const [route, setRoute] = useState<AppRoute>('landing');
  const [pendingRoute, setPendingRoute] = useState<AppRoute | null>(null);
  const [api, setApi] = useState<Api | null>(null);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authMode, setAuthMode] = useState<'signin' | 'signup'>('signin');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const act = async (fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Request failed');
    } finally {
      setBusy(false);
    }
  };

  const nav = (r: AppRoute) => {
    if (r === 'workbench' && !api) {
      setPendingRoute('workbench');
      setRoute('login');
      window.scrollTo(0, 0);
      return;
    }
    setRoute(r);
    window.scrollTo(0, 0);
  };

  async function submitAuth(e: React.FormEvent) {
    e.preventDefault();
    await act(async () => {
      const client = new Api('');
      const res =
        authMode === 'signup'
          ? await client.signup(email.trim(), password, fullName.trim())
          : await client.login(email.trim(), password);
      const a = new Api(res.access_token);
      await a.health();
      setApi(a);
      setUser(res.user);
      setPassword('');
      const target = pendingRoute || 'landing';
      setPendingRoute(null);
      nav(target);
    });
  }

  function handleSignOut() {
    setApi(null);
    setUser(null);
    setPendingRoute(null);
    setPassword('');
    setError('');
    nav('landing');
  }

  if (api && route === 'workbench') {
    return (
      <DprReviewWorkbench
        api={api}
        user={user}
        onBackToHome={() => nav('landing')}
        onSignOut={handleSignOut}
      />
    );
  }

  if (route === 'login' && !api) {
    return (
      <main className="min-h-screen grid lg:grid-cols-2">
        <section className="bg-primary text-white p-10 relative overflow-hidden">
          <img
            src={AUTH_CORRIDOR_IMAGE}
            alt="Highway corridor"
            className="absolute inset-0 w-full h-full object-cover opacity-30"
          />
          <div className="relative">
            <button className="underline cursor-pointer" onClick={() => nav('landing')}>
              Return to public portal
            </button>
            <h1 className="text-4xl font-bold mt-20">PATHPRAMAN</h1>
            <p className="mt-3">Intelligent highway DPR review.</p>
          </div>
        </section>
        <section className="p-10 flex items-center justify-center">
          <div className="w-full max-w-md space-y-5">
            <div className="flex border-b border-outline-variant">
              <button
                type="button"
                className={`flex-1 pb-2.5 text-sm font-semibold cursor-pointer border-b-2 ${
                  authMode === 'signin'
                    ? 'border-primary text-primary'
                    : 'border-transparent text-muted'
                }`}
                onClick={() => {
                  setAuthMode('signin');
                  setError('');
                }}
              >
                Sign In
              </button>
              <button
                type="button"
                className={`flex-1 pb-2.5 text-sm font-semibold cursor-pointer border-b-2 ${
                  authMode === 'signup'
                    ? 'border-primary text-primary'
                    : 'border-transparent text-muted'
                }`}
                onClick={() => {
                  setAuthMode('signup');
                  setError('');
                }}
              >
                Sign Up
              </button>
            </div>
            <h2 className="text-2xl font-bold">
              {authMode === 'signin' ? 'Sign in to your account' : 'Create an account'}
            </h2>
            <form className="space-y-4" onSubmit={submitAuth}>
              {authMode === 'signup' && (
                <label className="block text-sm font-medium">
                  Full name
                  <input
                    className={field + ' mt-1'}
                    type="text"
                    required
                    placeholder="Rajesh Sharma"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                  />
                </label>
              )}
              <label className="block text-sm font-medium">
                Email ID
                <input
                  className={field + ' mt-1'}
                  type="email"
                  required
                  autoComplete="email"
                  placeholder="engineer@nhai.org"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </label>
              <label className="block text-sm font-medium">
                Password
                <input
                  className={field + ' mt-1'}
                  type="password"
                  required
                  minLength={authMode === 'signup' ? 8 : 1}
                  autoComplete={authMode === 'signup' ? 'new-password' : 'current-password'}
                  placeholder={
                    authMode === 'signup' ? 'Minimum 8 characters' : 'Enter your password'
                  }
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </label>
              <button type="submit" className={btn + ' w-full cursor-pointer'} disabled={busy}>
                {busy ? 'Please wait...' : authMode === 'signin' ? 'Sign In' : 'Sign Up'}
              </button>
            </form>
            <p className="text-sm text-muted">
              {authMode === 'signin' ? "Don't have an account? " : 'Already have an account? '}
              <button
                type="button"
                className="underline text-secondary font-semibold cursor-pointer"
                onClick={() => {
                  setAuthMode(authMode === 'signin' ? 'signup' : 'signin');
                  setError('');
                }}
              >
                {authMode === 'signin' ? 'Sign Up' : 'Sign In'}
              </button>
            </p>
            {error && (
              <p role="alert" className="text-error text-sm">
                {error}
              </p>
            )}
          </div>
        </section>
      </main>
    );
  }

  return (
    <>
      <PublicShell
        currentRoute={route}
        onNavigate={nav}
        signedInName={user ? user.full_name?.trim() || user.email.split('@')[0] : null}
        onSignOut={handleSignOut}
      >
        {route === 'about' ? (
          <AboutPage onNavigate={nav} />
        ) : route === 'capabilities' ? (
          <CapabilitiesPage onNavigate={nav} />
        ) : route === 'how-it-works' ? (
          <HowItWorksPage onNavigate={nav} />
        ) : route === 'technology' ? (
          <TechnologyPage onNavigate={nav} />
        ) : (
          <PublicLandingPage onNavigate={nav} />
        )}
      </PublicShell>
      <FloatingChatbot api={api || new Api('')} runId={null} />
    </>
  );
}

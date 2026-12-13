import React from 'react';
import { Route as RoadIcon, Lock, Menu, X } from 'lucide-react';
import type { AppRoute } from '../constants/assets';

interface PublicShellProps {
  currentRoute: AppRoute;
  onNavigate: (route: AppRoute) => void;
  signedInName?: string | null;
  onSignOut?: () => void;
  children: React.ReactNode;
}

export const PublicShell: React.FC<PublicShellProps> = ({
  currentRoute,
  onNavigate,
  signedInName,
  onSignOut,
  children,
}) => {
  const [mobileMenuOpen, setMobileMenuOpen] = React.useState(false);

  const navItems: Array<{ label: string; route: AppRoute }> = [
    { label: 'Home', route: 'landing' },
    { label: 'Previous Reviews', route: 'previous-reviews' },
    { label: 'IRC & MoRTH Rules', route: 'rules' },
    { label: 'About', route: 'about' },
    { label: 'Capabilities', route: 'capabilities' },
    { label: 'How It Works', route: 'how-it-works' },
    { label: 'Technology', route: 'technology' },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-background text-on-surface antialiased">
      {/* Public Navigation Bar (3-Zone Top Bar Contract) */}
      <header className="bg-surface border-b border-outline-variant sticky top-0 z-30">
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex items-center justify-between gap-8">
          <button
            type="button"
            onClick={() => onNavigate('landing')}
            className="flex items-center gap-2.5 text-left whitespace-nowrap shrink-0 cursor-pointer"
          >
            <span className="w-8 h-8 rounded-sm bg-primary flex items-center justify-center shrink-0">
              <RoadIcon className="w-4 h-4 text-on-primary" aria-hidden="true" />
            </span>
            <span className="font-headline text-[18px] font-bold text-primary tracking-tight">
              PATHPRAMAN
            </span>
          </button>

          <nav aria-label="Primary public navigation" className="hidden lg:flex items-center gap-6">
            {navItems.map((item) => {
              const active = currentRoute === item.route;
              return (
                <button
                  key={item.route}
                  type="button"
                  onClick={() => onNavigate(item.route)}
                  aria-current={active ? 'page' : undefined}
                  className={`inline-flex items-center gap-1 text-[13px] font-semibold whitespace-nowrap shrink-0 pb-0.5 border-b-2 transition-colors cursor-pointer ${
                    active
                      ? 'text-primary border-secondary'
                      : 'text-on-surface-variant border-transparent hover:text-primary'
                  }`}
                >
                  <span>{item.label}</span>
                  {item.route === 'previous-reviews' && !signedInName && (
                    <Lock className="w-3 h-3 text-on-surface-variant" aria-hidden="true" />
                  )}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-2.5 shrink-0">
            {signedInName ? (
              <>
                <span className="hidden sm:inline-flex items-center px-3 py-1.5 rounded-sm bg-surface-container-low border border-outline-variant text-[12px] font-medium text-primary">
                  {signedInName}
                </span>
                <button
                  type="button"
                  onClick={onSignOut}
                  className="hidden sm:inline-flex items-center justify-center px-4 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold whitespace-nowrap shrink-0 transition-colors cursor-pointer"
                >
                  Sign Out
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => onNavigate('login')}
                className="hidden sm:inline-flex items-center justify-center px-4 py-2 rounded-sm bg-primary text-on-primary hover:bg-primary-navy-soft text-[13px] font-semibold whitespace-nowrap shrink-0 transition-colors cursor-pointer"
              >
                Sign In
              </button>
            )}
            <button
              type="button"
              aria-label="Toggle navigation menu"
              onClick={() => setMobileMenuOpen((v) => !v)}
              className="lg:hidden p-2 rounded-sm border border-outline-variant text-primary cursor-pointer"
            >
              {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <div className="lg:hidden border-t border-outline-variant bg-surface px-6 py-3 flex flex-col gap-2">
            {navItems.map((item) => (
              <button
                key={item.route}
                type="button"
                onClick={() => {
                  onNavigate(item.route);
                  setMobileMenuOpen(false);
                }}
                className={`text-left py-1.5 text-[14px] font-semibold cursor-pointer ${
                  currentRoute === item.route ? 'text-primary' : 'text-on-surface-variant'
                }`}
              >
                {item.label}
              </button>
            ))}
            {signedInName ? (
              <button
                type="button"
                onClick={() => {
                  onSignOut?.();
                  setMobileMenuOpen(false);
                }}
                className="text-left py-1.5 text-[14px] font-semibold text-secondary cursor-pointer sm:hidden"
              >
                Sign Out ({signedInName})
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  onNavigate('login');
                  setMobileMenuOpen(false);
                }}
                className="text-left py-1.5 text-[14px] font-semibold text-secondary cursor-pointer sm:hidden"
              >
                Sign In
              </button>
            )}
          </div>
        )}
      </header>

      <main className="flex-1 flex flex-col">{children}</main>

      {/* Institutional Footer */}
      <footer id="contact" className="bg-primary text-on-primary mt-auto">
        <div className="max-w-[1440px] mx-auto px-6 py-6 grid grid-cols-1 md:grid-cols-4 gap-6 border-b border-primary-navy-soft">
          <div className="md:col-span-2 flex flex-col gap-2">
            <span className="font-headline text-[18px] font-semibold text-on-primary">PATHPRAMAN</span>
            <p className="text-[13px] text-primary-container max-w-md">
              Intelligent Highway DPR Review and Validation System developed for NHAI Innovation Hackathon 8.0.
            </p>
          </div>
          <div className="flex flex-col gap-1.5">
            <span className="text-[11px] font-semibold tracking-[0.3px] text-primary-container uppercase mb-1">
              Platform
            </span>
            <button type="button" onClick={() => onNavigate('about')} className="text-left text-[13px] text-on-primary hover:underline cursor-pointer">
              About PATHPRAMAN
            </button>
            <button type="button" onClick={() => onNavigate('capabilities')} className="text-left text-[13px] text-on-primary hover:underline cursor-pointer">
              Capabilities
            </button>
            <button type="button" onClick={() => onNavigate('how-it-works')} className="text-left text-[13px] text-on-primary hover:underline cursor-pointer">
              How It Works
            </button>
            <button type="button" onClick={() => onNavigate('technology')} className="text-left text-[13px] text-on-primary hover:underline cursor-pointer">
              Architecture
            </button>
          </div>
          <div className="flex flex-col gap-1.5">
            <span className="text-[11px] font-semibold tracking-[0.3px] text-primary-container uppercase mb-1">
              Access & Governance
            </span>
            <button type="button" onClick={() => onNavigate('login')} className="text-left text-[13px] text-on-primary hover:underline cursor-pointer">
              Reviewer Sign In
            </button>
            <button type="button" onClick={() => onNavigate('system-states')} className="text-left text-[13px] text-on-primary hover:underline cursor-pointer">
              System Boundary States
            </button>
          </div>
        </div>
        <div className="max-w-[1440px] mx-auto px-6 py-3 flex flex-wrap items-center justify-between gap-4">
          <span className="text-[13px] text-primary-container">
            Hackathon Prototype — Not an Official NHAI Service.
          </span>
          <span className="text-[13px] text-primary-container">NHAI Innovation Hackathon 8.0</span>
        </div>
      </footer>
    </div>
  );
};

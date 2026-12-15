import { useState, type ReactNode } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import {
  Activity,
  CheckSquare,
  ChevronDown,
  Compass,
  Home,
  Link2,
  LogOut,
  Shield,
  TrendingUp,
  User,
} from "lucide-react";
import type { StudentProfile } from "../types";
import { SafetyLink } from "./SafetyLink";

interface LayoutProps {
  student: StudentProfile | null;
  liveNotice: string;
  onLogout?: () => void;
  onOpenTour?: () => void;
  children: ReactNode;
}

const NAV_ITEMS = [
  { to: "/", label: "Home", icon: Home },
  { to: "/academic-health", label: "Academic Health", icon: Activity },
  { to: "/action-plan", label: "Action Plan", icon: CheckSquare },
  { to: "/progress", label: "My Progress", icon: TrendingUp },
];

export function Layout({ student, liveNotice, onLogout, onOpenTour, children }: LayoutProps) {
  const [accountOpen, setAccountOpen] = useState(false);
  const navigate = useNavigate();

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-paper text-ink">
      <aside
        aria-label="Primary navigation"
        className="hidden md:flex md:w-64 md:flex-col md:fixed md:inset-y-0 bg-surface border-r border-line justify-between no-print"
      >
        <div className="p-6">
          <div className="flex items-center gap-2.5 mb-8">
            <div className="w-8 h-8 rounded-lg bg-deep flex items-center justify-center">
              <span className="w-3 h-3 rounded-full bg-lumenGreen block" />
            </div>
            <div>
              <div className="font-heading text-lg font-bold tracking-tight text-deep leading-none">
                LUMEN
              </div>
              <div className="text-[11px] text-[#4A606D] mt-0.5">Personal progress and support</div>
            </div>
          </div>

          <nav className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition ${
                      isActive
                        ? "bg-deep text-white"
                        : "text-ink hover:bg-paper"
                    }`
                  }
                >
                  <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        <div className="p-4 border-t border-line space-y-2.5 relative">
          <SafetyLink />
          <button
            type="button"
            onClick={() => setAccountOpen((prev) => !prev)}
            aria-expanded={accountOpen}
            className="w-full flex items-center justify-between gap-2 px-3 py-2.5 rounded-lg border border-line bg-paper hover:bg-white text-left"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-7 h-7 rounded-full bg-deep text-white flex items-center justify-center shrink-0">
                <User className="w-3.5 h-3.5" aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <div className="text-xs font-semibold text-deep truncate">
                  {student ? student.name : "Student Account"}
                </div>
                <div className="text-[11px] text-[#4A606D] truncate">
                  {student ? student.email : "Account"}
                </div>
              </div>
            </div>
            <ChevronDown className="w-4 h-4 text-[#4A606D] shrink-0" aria-hidden="true" />
          </button>

          {accountOpen && (
            <div className="mt-2 rounded-lg border border-line bg-surface p-1.5 space-y-1">
              <button
                type="button"
                onClick={() => {
                  setAccountOpen(false);
                  navigate("/integrations");
                }}
                className="w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium text-ink hover:bg-paper"
              >
                <Link2 className="w-4 h-4 text-infoTone" aria-hidden="true" />
                <span>Integrations & Data Sources</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setAccountOpen(false);
                  navigate("/privacy");
                }}
                className="w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium text-ink hover:bg-paper"
              >
                <Shield className="w-4 h-4 text-lumenGreen" aria-hidden="true" />
                <span>Privacy Centre</span>
              </button>
              {onOpenTour && (
                <button
                  type="button"
                  onClick={() => {
                    setAccountOpen(false);
                    onOpenTour();
                  }}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium text-ink hover:bg-paper"
                >
                  <Compass className="w-4 h-4 text-infoTone" aria-hidden="true" />
                  <span>Take a quick tour</span>
                </button>
              )}
              {onLogout && (
                <button
                  type="button"
                  onClick={() => {
                    setAccountOpen(false);
                    onLogout();
                  }}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-xs font-medium text-ink hover:bg-paper border-t border-line mt-1 pt-2"
                >
                  <LogOut className="w-4 h-4 text-[#4A606D]" aria-hidden="true" />
                  <span>Sign out</span>
                </button>
              )}
            </div>
          )}
        </div>
      </aside>

      <header className="md:hidden bg-surface border-b border-line px-4 py-3 flex items-center justify-between gap-2 no-print">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-lg bg-deep flex items-center justify-center">
            <span className="w-2.5 h-2.5 rounded-full bg-lumenGreen block" />
          </div>
          <span className="font-heading text-base font-bold text-deep">LUMEN</span>
        </div>
        <div className="flex items-center gap-2">
          <SafetyLink compact />
          <NavLink
            to="/privacy"
            className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-line text-[11px] font-medium text-ink bg-paper"
          >
            <Shield className="w-3 h-3" aria-hidden="true" />
            <span>Privacy</span>
          </NavLink>
          <NavLink
            to="/integrations"
            className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-line text-[11px] font-medium text-ink bg-paper"
          >
            <Link2 className="w-3 h-3" aria-hidden="true" />
            <span>Sources</span>
          </NavLink>
        </div>
      </header>

      <main className="flex-1 min-w-0 md:pl-64 pb-20 md:pb-12">
        <div className="max-w-5xl mx-auto px-4 sm:px-8 py-6 sm:py-8">
          <div className="sr-only" aria-live="polite" role="status">
            {liveNotice}
          </div>
          {liveNotice && (
            <div className="mb-4 rounded-lg border border-[#BDD7F0] bg-[#EBF3FA] px-4 py-2 text-xs text-deep flex items-center justify-between">
              <span>{liveNotice}</span>
            </div>
          )}
          {children}
        </div>
      </main>

      <nav
        aria-label="Mobile navigation"
        className="md:hidden fixed bottom-0 inset-x-0 bg-surface border-t border-line grid grid-cols-4 z-30 no-print"
      >
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center py-2 text-[11px] font-medium ${
                  isActive ? "text-deep font-semibold" : "text-[#4A606D]"
                }`
              }
            >
              <Icon className="w-4 h-4 mb-0.5" aria-hidden="true" />
              <span>{item.label.split(" ")[0]}</span>
            </NavLink>
          );
        })}
      </nav>
    </div>
  );
}

import React from "react";
import { Menu, Activity, LogOut, FlaskConical } from "lucide-react";
import { HealthStatus } from "../../lib/api";
import { NavSection } from "../../types/navigation";
import { useAuth } from "../../context/AuthContext";

interface HeaderProps {
  currentSection: NavSection;
  onOpenMobileMenu: () => void;
  health: HealthStatus | null;
  healthError: boolean;
  isAILabOpen?: boolean;
  onOpenAILab?: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  currentSection,
  onOpenMobileMenu,
  health,
  healthError,
  isAILabOpen = false,
  onOpenAILab,
}) => {
  const { user, logout } = useAuth();
  const headerTitle = isAILabOpen ? "AI Model Lab" : currentSection.label;
  const headerSubtitle = isAILabOpen
    ? "Model status, evaluation benchmarks, anomaly & forecast testing"
    : currentSection.subtitle;

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur-xs">
      <div className="flex items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onOpenMobileMenu}
            className="shrink-0 rounded-lg border border-slate-200 p-2 text-navy-900 hover:bg-slate-100 lg:hidden"
            aria-label="Open navigation menu"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div className="min-w-0">
            <h1 className="truncate text-lg font-bold tracking-tight text-navy-900 sm:text-xl">
              {headerTitle}
            </h1>
            <p className="truncate text-xs text-slate-500 sm:text-sm">
              {headerSubtitle}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2.5 sm:gap-3">
          {onOpenAILab && (
            <button
              type="button"
              onClick={onOpenAILab}
              className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border px-3 py-1.5 text-xs font-semibold transition-colors ${
                isAILabOpen
                  ? "border-navy-900 bg-navy-900 text-white"
                  : "border-slate-200 bg-white text-navy-900 hover:bg-slate-50"
              }`}
            >
              <FlaskConical className="h-3.5 w-3.5 shrink-0" />
              <span>AI Model Lab</span>
            </button>
          )}
          <div
            className={`hidden shrink-0 items-center gap-2 whitespace-nowrap rounded-full border px-3 py-1.5 text-xs font-medium md:inline-flex ${
              health
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : healthError
                  ? "border-amber-200 bg-amber-50 text-amber-800"
                  : "border-slate-200 bg-slate-50 text-slate-600"
            }`}
          >
            <Activity className="h-3.5 w-3.5 shrink-0" />
            {health ? (
              <span>
                API Online · DB{" "}
                {health.database_connected ? "Connected" : "Offline"}
              </span>
            ) : healthError ? (
              <span>API Offline</span>
            ) : (
              <span>Checking API...</span>
            )}
          </div>

          {user && (
            <div className="flex shrink-0 items-center gap-2.5">
              <div className="hidden text-right sm:block">
                <p className="whitespace-nowrap text-xs font-semibold text-navy-900">
                  {user.full_name}
                </p>
                <p className="whitespace-nowrap text-[11px] text-slate-500">{user.email}</p>
              </div>
              <button
                type="button"
                onClick={() => void logout()}
                className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-navy-900 transition-colors hover:bg-navy-50"
                aria-label="Sign out"
              >
                <LogOut className="h-3.5 w-3.5 shrink-0" />
                <span>Logout</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};

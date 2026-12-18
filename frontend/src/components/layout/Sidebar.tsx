import React from "react";
import {
  LayoutDashboard,
  Upload,
  TrendingUp,
  FileText,
  QrCode,
  CalendarClock,
  ShieldCheck,
  X,
} from "lucide-react";
import { NAV_SECTIONS, NavSectionId } from "../../types/navigation";

interface SidebarProps {
  activeSection: NavSectionId;
  onSelectSection: (section: NavSectionId) => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  isAILabOpen?: boolean;
}

const SECTION_ICONS: Record<NavSectionId, React.ReactNode> = {
  overview: <LayoutDashboard className="h-5 w-5" />,
  "upload-statement": <Upload className="h-5 w-5" />,
  "spending-insights": <TrendingUp className="h-5 w-5" />,
  "monthly-report": <FileText className="h-5 w-5" />,
  qr: <QrCode className="h-5 w-5" />,
  "auto-scheduling": <CalendarClock className="h-5 w-5" />,
};

export const Sidebar: React.FC<SidebarProps> = ({
  activeSection,
  onSelectSection,
  mobileOpen,
  onCloseMobile,
  isAILabOpen = false,
}) => {
  const handleSelect = (id: NavSectionId) => {
    onSelectSection(id);
    onCloseMobile();
  };

  const navContent = (
    <div className="flex h-full flex-col bg-navy-900 text-white">
      <div className="flex items-center justify-between border-b border-navy-700/70 px-6 py-5">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white text-navy-900 font-bold shadow-sm">
            MB
          </div>
          <div>
            <p className="text-base font-semibold tracking-tight text-white">
              MonthlyBankQR
            </p>
            <p className="text-xs text-slate-300">Personal Finance AI</p>
          </div>
        </div>
        <button
          type="button"
          onClick={onCloseMobile}
          className="rounded-lg p-1.5 text-slate-300 hover:bg-navy-800 hover:text-white lg:hidden"
          aria-label="Close navigation menu"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 space-y-1.5 px-3 py-5" aria-label="Main navigation">
        {NAV_SECTIONS.map((section) => {
          const isActive = !isAILabOpen && activeSection === section.id;
          return (
            <button
              key={section.id}
              type="button"
              onClick={() => handleSelect(section.id)}
              aria-current={isActive ? "page" : undefined}
              className={`flex w-full items-center gap-3 rounded-xl px-4 py-3 text-left text-sm font-medium transition-colors ${
                isActive
                  ? "bg-white text-navy-900 shadow-sm"
                  : "text-slate-200 hover:bg-navy-800 hover:text-white"
              }`}
            >
              <span className={isActive ? "text-navy-800" : "text-slate-300"}>
                {SECTION_ICONS[section.id]}
              </span>
              <span>{section.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="border-t border-navy-700/70 p-4">
        <div className="rounded-xl bg-navy-800/90 p-3.5 text-xs text-slate-200">
          <div className="flex items-center gap-2 font-semibold text-white">
            <ShieldCheck className="h-4 w-4 text-emerald-400" />
            <span>Zero-Credential Policy</span>
          </div>
          <p className="mt-1.5 leading-relaxed text-slate-300">
            No UPI PINs or banking passwords are ever collected or stored.
          </p>
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 lg:flex lg:flex-col">{navContent}</aside>

      {/* Mobile navigation drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation"
        >
          <div
            className="fixed inset-0 bg-navy-950/60 backdrop-blur-xs"
            onClick={onCloseMobile}
          />
          <div className="relative z-10 w-72 max-w-[85vw] shadow-2xl">
            {navContent}
          </div>
        </div>
      )}
    </>
  );
};

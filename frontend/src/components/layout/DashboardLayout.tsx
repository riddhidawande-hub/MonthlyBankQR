import React, { useEffect, useState } from "react";
import { fetchHealthStatus, HealthStatus } from "../../lib/api";
import { NAV_SECTIONS, NavSectionId } from "../../types/navigation";
import { Header } from "./Header";
import { Sidebar } from "./Sidebar";

interface DashboardLayoutProps {
  activeSection: NavSectionId;
  onSelectSection: (section: NavSectionId) => void;
  isAILabOpen?: boolean;
  onOpenAILab?: () => void;
  children: React.ReactNode;
}

export const DashboardLayout: React.FC<DashboardLayoutProps> = ({
  activeSection,
  onSelectSection,
  isAILabOpen = false,
  onOpenAILab,
  children,
}) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthError, setHealthError] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetchHealthStatus()
      .then((data) => {
        if (!cancelled) {
          setHealth(data);
          setHealthError(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setHealth(null);
          setHealthError(true);
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!mobileOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileOpen]);

  const currentSection =
    NAV_SECTIONS.find((item) => item.id === activeSection) ?? NAV_SECTIONS[0];

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <Sidebar
        activeSection={activeSection}
        onSelectSection={onSelectSection}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
        isAILabOpen={isAILabOpen}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <Header
          currentSection={currentSection}
          onOpenMobileMenu={() => setMobileOpen(true)}
          health={health}
          healthError={healthError}
          isAILabOpen={isAILabOpen}
          onOpenAILab={onOpenAILab}
        />

        <main className="flex-1 p-4 sm:p-6 lg:p-8">
          <div className="mx-auto max-w-7xl">{children}</div>
        </main>
      </div>
    </div>
  );
};

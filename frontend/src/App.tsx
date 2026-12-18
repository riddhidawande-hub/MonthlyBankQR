import React, { useState } from "react";
import { Loader2 } from "lucide-react";
import { DashboardLayout } from "./components/layout/DashboardLayout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { AIModelLabPage } from "./pages/AIModelLabPage";
import { AutoSchedulingPage } from "./pages/AutoSchedulingPage";
import { LoginPage } from "./pages/LoginPage";
import { MonthlyReportPage } from "./pages/MonthlyReportPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PublicVerifyPage } from "./pages/PublicVerifyPage";
import { QRPage } from "./pages/QRPage";
import { RegisterPage } from "./pages/RegisterPage";
import { SpendingInsightsPage } from "./pages/SpendingInsightsPage";
import { UploadStatementPage } from "./pages/UploadStatementPage";
import { NavSectionId } from "./types/navigation";

const SECTION_COMPONENTS: Record<NavSectionId, React.ReactNode> = {
  overview: <OverviewPage />,
  "upload-statement": <UploadStatementPage />,
  "spending-insights": <SpendingInsightsPage />,
  "monthly-report": <MonthlyReportPage />,
  qr: <QRPage />,
  "auto-scheduling": <AutoSchedulingPage />,
};

const ProtectedAppShell: React.FC = () => {
  const { user, isInitializing } = useAuth();
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [activeSection, setActiveSection] = useState<NavSectionId>("overview");
  const [showAILab, setShowAILab] = useState<boolean>(
    () => window.location.pathname === "/ai-lab"
  );

  if (isInitializing) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-navy-950 text-white">
        <div className="flex items-center gap-3 text-sm font-medium">
          <Loader2 className="h-5 w-5 animate-spin" />
          <span>Verifying session...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return authMode === "login" ? (
      <LoginPage onSwitchToRegister={() => setAuthMode("register")} />
    ) : (
      <RegisterPage onSwitchToLogin={() => setAuthMode("login")} />
    );
  }

  return (
    <DashboardLayout
      activeSection={activeSection}
      onSelectSection={(sec) => {
        setShowAILab(false);
        setActiveSection(sec);
      }}
      isAILabOpen={showAILab}
      onOpenAILab={() => setShowAILab((prev) => !prev)}
    >
      {showAILab ? (
        <AIModelLabPage onBackToDashboard={() => setShowAILab(false)} />
      ) : (
        SECTION_COMPONENTS[activeSection]
      )}
    </DashboardLayout>
  );
};

export function App() {
  const path = window.location.pathname;
  if (path.startsWith("/verify/")) {
    const verifyToken = decodeURIComponent(path.slice("/verify/".length));
    if (verifyToken) {
      return <PublicVerifyPage token={verifyToken} />;
    }
  }

  return (
    <AuthProvider>
      <ProtectedAppShell />
    </AuthProvider>
  );
}

export default App;

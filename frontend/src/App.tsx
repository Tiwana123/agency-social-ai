import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./hooks/useAuth";
import { AppLayout } from "./layouts/AppLayout";
import { BrandLayout } from "./layouts/BrandLayout";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { InboxPage } from "./pages/InboxPage";
import { EscalationsPage } from "./pages/EscalationsPage";
import { BrandsPage } from "./pages/BrandsPage";
import { ReportsPage } from "./pages/ReportsPage";
import { ActivityPage } from "./pages/ActivityPage";
import { SettingsPage } from "./pages/SettingsPage";
import { BrandOverviewPage } from "./pages/brand/BrandOverviewPage";
import { SocialAccountsPage } from "./pages/brand/SocialAccountsPage";
import { PersonalityPage } from "./pages/brand/PersonalityPage";
import { KnowledgePage } from "./pages/brand/KnowledgePage";
import { BrandAutomationPage } from "./pages/brand/BrandAutomationPage";
import { BrandConversationsPage } from "./pages/brand/BrandConversationsPage";
import { BrandHistoryPage } from "./pages/brand/BrandHistoryPage";
import { BrandSettingsPage } from "./pages/brand/BrandSettingsPage";
import { SimulationLabPage } from "./pages/SimulationLabPage";
import { WorkflowPage } from "./pages/WorkflowPage";

function Protected({ children }: { children: React.ReactNode }) {
  const { admin, loading } = useAuth();
  if (loading) {
    return (
      <div className="login-page">
        <p>Loading workspace…</p>
      </div>
    );
  }
  if (!admin) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/"
        element={
          <Protected>
            <AppLayout />
          </Protected>
        }
      >
        <Route index element={<OverviewPage />} />
        <Route path="inbox" element={<InboxPage />} />
        <Route path="escalations" element={<EscalationsPage />} />
        <Route path="brands" element={<BrandsPage />} />
        <Route path="reports" element={<ReportsPage />} />
        <Route path="activity" element={<ActivityPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="simulation-lab" element={<SimulationLabPage />} />
        <Route path="workflow" element={<WorkflowPage />} />
        <Route path="brands/:brandId" element={<BrandLayout />}>
          <Route index element={<BrandOverviewPage />} />
          <Route path="social-accounts" element={<SocialAccountsPage />} />
          <Route path="personality" element={<PersonalityPage />} />
          <Route path="knowledge" element={<KnowledgePage />} />
          <Route path="automation" element={<BrandAutomationPage />} />
          <Route path="conversations" element={<BrandConversationsPage />} />
          <Route path="history" element={<BrandHistoryPage />} />
          <Route path="settings" element={<BrandSettingsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

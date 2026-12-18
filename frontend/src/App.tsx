import { Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/layout/AppLayout";
import { DatasetProvider } from "./context/DatasetContext";
import CampaignAnalyticsPage from "./pages/CampaignAnalyticsPage";
import CampaignDetailPage from "./pages/CampaignDetailPage";
import EvaluationPage from "./pages/EvaluationPage";
import InsightsPage from "./pages/InsightsPage";
import KnowledgeBasePage from "./pages/KnowledgeBasePage";
import NotFoundPage from "./pages/NotFoundPage";
import OverviewPage from "./pages/OverviewPage";
import ReportsPage from "./pages/ReportsPage";

export default function App() {
  return (
    <DatasetProvider>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<OverviewPage />} />
          <Route path="campaigns" element={<CampaignAnalyticsPage />} />
          <Route path="campaigns/:campaignId" element={<CampaignDetailPage />} />
          <Route path="insights" element={<InsightsPage />} />
          <Route path="knowledge" element={<KnowledgeBasePage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="evaluation" element={<EvaluationPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </DatasetProvider>
  );
}

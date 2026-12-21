import { lazy } from "react";
import { Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/layout/AppLayout";
import { useLang } from "./i18n/core";
import { DatasetProvider } from "./context/DatasetContext";
import CampaignAnalyticsPage from "./pages/CampaignAnalyticsPage";
import CampaignDetailPage from "./pages/CampaignDetailPage";
import EvaluationPage from "./pages/EvaluationPage";
import InsightsPage from "./pages/InsightsPage";
import KnowledgeBasePage from "./pages/KnowledgeBasePage";
import NotFoundPage from "./pages/NotFoundPage";
import OverviewPage from "./pages/OverviewPage";
import ReportsPage from "./pages/ReportsPage";

const OptimizePage = lazy(() => import("./pages/v2/OptimizePage"));
const WorkspacePage = lazy(() => import("./pages/v2/WorkspacePage"));
const LearningPage = lazy(() => import("./pages/v2/LearningPage"));
const DspPage = lazy(() => import("./pages/v2/DspPage"));
const BusinessPage = lazy(() => import("./pages/v2/BusinessPage"));
const BenchmarkPage = lazy(() => import("./pages/v2/BenchmarkPage"));

export default function App() {
  const lang = useLang();   // a new key redraws every page in the chosen language
  return (
    <DatasetProvider key={lang}>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<OverviewPage />} />
          <Route path="campaigns" element={<CampaignAnalyticsPage />} />
          <Route path="campaigns/:campaignId" element={<CampaignDetailPage />} />
          <Route path="insights" element={<InsightsPage />} />
          <Route path="knowledge" element={<KnowledgeBasePage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="evaluation" element={<EvaluationPage />} />
          <Route path="optimize" element={<OptimizePage />} />
          <Route path="optimize/:id" element={<WorkspacePage />} />
          <Route path="learning" element={<LearningPage />} />
          <Route path="dsp" element={<DspPage />} />
          <Route path="business" element={<BusinessPage />} />
          <Route path="benchmark" element={<BenchmarkPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </DatasetProvider>
  );
}

import { Suspense } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { Skeleton } from "../ui/Skeleton";
import { DemoBanner } from "./DemoBanner";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";

export function AppLayout() {
  const { pathname } = useLocation();
  return (
    <div className="min-h-screen">
      <Sidebar />
      <div className="pl-60">
        <Topbar />
        <DemoBanner />
        <main className="mx-auto max-w-7xl px-8 py-8">
          <ErrorBoundary resetKey={pathname}><Suspense fallback={<Skeleton className="h-64" />}><Outlet /></Suspense></ErrorBoundary>
        </main>
      </div>
    </div>
  );
}

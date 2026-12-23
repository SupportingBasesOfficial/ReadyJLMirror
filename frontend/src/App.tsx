import { BrowserRouter, Routes, Route } from "react-router-dom";
import { Shell } from "@/components/Shell";
import { PlatformAdminShell } from "@/components/PlatformAdminShell";
import { StatusPublicPage } from "@/pages/StatusPublicPage";
import { TVModePage } from "@/pages/TVModePage";
import { useSession } from "@/hooks/useSession";
import { FullPageSpinner } from "@/components/ui/spinner";
import { ErrorBoundary } from "@/components/ErrorBoundary";

function AppRouter() {
  const { data: session, isLoading } = useSession();

  if (isLoading) return <FullPageSpinner />;

  // Platform admins têm workspace completamente separado,
  // exceto quando uma impersonation está ativa — aí exibem o Shell
  // normal do tenant impersonado (com banner de aviso).
  if (session?.is_platform_admin && !session.impersonation) {
    return (
      <ErrorBoundary>
        <PlatformAdminShell />
      </ErrorBoundary>
    );
  }

  return (
    <Routes>
      <Route path="/status/:slug" element={
        <ErrorBoundary compact>
          <StatusPublicPage />
        </ErrorBoundary>
      } />
      <Route path="/tv" element={
        <ErrorBoundary compact>
          <TVModePage />
        </ErrorBoundary>
      } />
      <Route path="/*" element={<Shell />} />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRouter />
    </BrowserRouter>
  );
}

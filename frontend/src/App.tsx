import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { getStudentToken } from "./api";
import { ErrorStateCard } from "./components/ErrorStateCard";
import { Layout } from "./components/Layout";
import { PresenterConsole } from "./components/PresenterConsole";
import { AcademicHealthPage } from "./pages/AcademicHealthPage";
import { ActionPlanPage } from "./pages/ActionPlanPage";
import { HomePage } from "./pages/HomePage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { PrivacyCentrePage } from "./pages/PrivacyCentrePage";
import { ProgressPage } from "./pages/ProgressPage";
import { PublicCapsulePage } from "./pages/PublicCapsulePage";
import { SupportNowPage } from "./pages/SupportNowPage";
import type { StudentProfile } from "./types";

function StudentShell() {
  const [student, setStudent] = useState<StudentProfile | null>(null);
  const [activeToken, setActiveToken] = useState(() => getStudentToken());
  const [refreshSignal, setRefreshSignal] = useState(0);
  const [liveNotice, setLiveNotice] = useState("");
  const [liveSyncBanner, setLiveSyncBanner] = useState("");
  const [presenterOpen, setPresenterOpen] = useState(false);

  const bumpRefresh = useCallback(() => {
    setRefreshSignal((n) => n + 1);
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "d") {
        e.preventDefault();
        setPresenterOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    const es = new EventSource(`/v1/stream?token=${encodeURIComponent(activeToken)}`);

    es.addEventListener("finding_updated", () => {
      setLiveNotice("Updated signals received from your connected source.");
      bumpRefresh();
    });

    es.addEventListener("action_updated", () => {
      bumpRefresh();
    });

    es.addEventListener("request_updated", () => {
      setLiveNotice("Support request update received.");
      bumpRefresh();
    });

    es.addEventListener("sync_progress", (ev: MessageEvent) => {
      try {
        const parsed = JSON.parse(ev.data) as {
          status?: string;
          fetched?: number;
          accepted?: number;
          duplicates?: number;
          rejected?: number;
        };
        if (parsed.status === "completed") {
          setLiveSyncBanner(
            `Live sync completed: ${parsed.fetched ?? 0} fetched, ${parsed.accepted ?? 0} accepted, ${parsed.duplicates ?? 0} duplicates, ${parsed.rejected ?? 0} rejected.`
          );
          bumpRefresh();
        }
      } catch {
        return;
      }
    });

    return () => {
      es.close();
    };
  }, [activeToken, bumpRefresh]);

  useEffect(() => {
    if (!liveNotice) return;
    const timer = window.setTimeout(() => setLiveNotice(""), 5000);
    return () => window.clearTimeout(timer);
  }, [liveNotice]);

  return (
    <>
      <Layout student={student} liveNotice={liveNotice}>
        <Routes>
          <Route
            path="/"
            element={<HomePage refreshSignal={refreshSignal} onDataLoaded={setStudent} />}
          />
          <Route
            path="/academic-health"
            element={<AcademicHealthPage refreshSignal={refreshSignal} />}
          />
          <Route
            path="/action-plan"
            element={<ActionPlanPage refreshSignal={refreshSignal} />}
          />
          <Route
            path="/progress"
            element={<ProgressPage refreshSignal={refreshSignal} />}
          />
          <Route
            path="/integrations"
            element={
              <IntegrationsPage
                refreshSignal={refreshSignal}
                liveSyncBanner={liveSyncBanner}
              />
            }
          />
          <Route path="/privacy" element={<PrivacyCentrePage refreshSignal={refreshSignal} />} />
          <Route path="/support-now" element={<SupportNowPage />} />
          <Route
            path="*"
            element={
              <ErrorStateCard
                title="Page not found in LUMEN"
                message="Use the navigation menu to return to Home or check your connected sources."
                actionTo="/"
                actionLabel="Go to Home"
              />
            }
          />
        </Routes>
      </Layout>
      <PresenterConsole
        open={presenterOpen}
        onClose={() => setPresenterOpen(false)}
        onPersonaChanged={() => {
          setActiveToken(getStudentToken());
          setLiveNotice("");
          setLiveSyncBanner("");
          bumpRefresh();
        }}
      />
    </>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/capsule/:token" element={<PublicCapsulePage />} />
        <Route path="/*" element={<StudentShell />} />
      </Routes>
    </BrowserRouter>
  );
}
export default App;

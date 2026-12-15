import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, Route, Routes, useLocation } from "react-router-dom";
import { api, getStudentToken, setCsrfToken } from "./api";
import { ErrorStateCard } from "./components/ErrorStateCard";
import { FirstRunTour } from "./components/FirstRunTour";
import { Layout } from "./components/Layout";
import { PresenterConsole } from "./components/PresenterConsole";
import { PageSkeleton } from "./components/Skeletons";
import { StudentLogin } from "./components/StudentLogin";
import { AcademicHealthPage } from "./pages/AcademicHealthPage";
import { ActionPlanPage } from "./pages/ActionPlanPage";
import { HomePage } from "./pages/HomePage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { PrivacyCentrePage } from "./pages/PrivacyCentrePage";
import { ProgressPage } from "./pages/ProgressPage";
import { PublicCapsulePage } from "./pages/PublicCapsulePage";
import { SupportNowPage } from "./pages/SupportNowPage";
import type { StudentProfile, UiConfigPayload } from "./types";

function StudentShell() {
  const location = useLocation();
  const [student, setStudent] = useState<StudentProfile | null>(null);
  const [uiCfg, setUiCfg] = useState<UiConfigPayload | null>(null);
  const [tourOpen, setTourOpen] = useState(false);
  const [authStatus, setAuthStatus] = useState<"checking" | "authenticated" | "unauthenticated">("checking");
  const [activeToken, setActiveToken] = useState(() => getStudentToken());
  const [refreshSignal, setRefreshSignal] = useState(0);
  const [liveNotice, setLiveNotice] = useState("");
  const [liveSyncBanner, setLiveSyncBanner] = useState("");
  const [presenterOpen, setPresenterOpen] = useState(false);

  const bumpRefresh = useCallback(() => {
    setRefreshSignal((n) => n + 1);
  }, []);

  const checkSession = useCallback(async () => {
    try {
      const sess = await api.getSession();
      if (!sess.authenticated || !sess.student) {
        setStudent(null);
        setAuthStatus("unauthenticated");
        return;
      }
      const cfg = await api.getUiConfig().catch(() => null);
      setStudent(sess.student);
      if (cfg) {
        setUiCfg(cfg);
      }
      if (sess.csrf_token) {
        setCsrfToken(sess.csrf_token);
      }
      setAuthStatus("authenticated");
      if (typeof window !== "undefined" && window.localStorage.getItem("lumen_tour_dismissed") !== "1") {
        setTourOpen(true);
      }
    } catch {
      setStudent(null);
      setAuthStatus("unauthenticated");
    }
  }, []);

  useEffect(() => {
    checkSession();
  }, [checkSession, activeToken]);

  const handleCloseTour = () => {
    setTourOpen(false);
    if (typeof window !== "undefined") {
      window.localStorage.setItem("lumen_tour_dismissed", "1");
    }
  };

  const handleLogout = async () => {
    await api.logout();
    setStudent(null);
    setActiveToken("");
    setAuthStatus("unauthenticated");
  };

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
    if (authStatus !== "authenticated") return;
    const streamUrl = activeToken
      ? `/v1/stream?token=${encodeURIComponent(activeToken)}`
      : "/v1/stream";
    const es = new EventSource(streamUrl, { withCredentials: true });

    es.addEventListener("finding_updated", () => {
      setLiveNotice("Updated coursework records received from your connected source.");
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
  }, [authStatus, activeToken, bumpRefresh]);

  useEffect(() => {
    if (!liveNotice) return;
    const timer = window.setTimeout(() => setLiveNotice(""), 5000);
    return () => window.clearTimeout(timer);
  }, [liveNotice]);

  if (authStatus === "checking") {
    return (
      <div className="max-w-3xl mx-auto p-8">
        <PageSkeleton />
      </div>
    );
  }

  if (authStatus === "unauthenticated") {
    if (location.pathname === "/support-now") {
      return (
        <main className="max-w-3xl mx-auto p-6">
          <SupportNowPage />
        </main>
      );
    }
    return (
      <>
        <StudentLogin
          onLoggedIn={(stu) => {
            setStudent(stu);
            setAuthStatus("authenticated");
            bumpRefresh();
          }}
        />
        <PresenterConsole
          open={presenterOpen}
          onClose={() => setPresenterOpen(false)}
          onPersonaChanged={() => {
            setActiveToken(getStudentToken());
            setAuthStatus("authenticated");
            bumpRefresh();
          }}
        />
      </>
    );
  }

  return (
    <>
      <Layout
        student={student}
        liveNotice={liveNotice}
        onLogout={handleLogout}
        onOpenTour={() => setTourOpen(true)}
      >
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
      {uiCfg && (
        <FirstRunTour
          open={tourOpen}
          steps={uiCfg.tour_steps}
          onClose={handleCloseTour}
        />
      )}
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

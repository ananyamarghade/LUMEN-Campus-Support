import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.check_ui_strings import FORBIDDEN_REGEX, contains_emoji

AXE_JS_PATH = ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
SCREENSHOT_DIR = ROOT / "eval" / "screenshots"
DEMO_PASSWORD = os.environ.get("LUMEN_DEMO_PASSWORD", "lumen-demo-pass-2026")


def wait_port_ready(url: str, timeout_s: float = 45.0) -> None:
    deadline = time.time() + timeout_s
    last_err = ""
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return
            last_err = f"HTTP {r.status_code}"
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.4)
    raise RuntimeError(f"Service at {url} did not become ready within {timeout_s}s: {last_err}")


def dismiss_tour_if_open(page) -> None:
    skip_btn = page.locator("button[aria-label='Skip tour']")
    if skip_btn.count() > 0 and skip_btn.first.is_visible():
        skip_btn.first.click()
        page.wait_for_timeout(150)
    page.evaluate("() => window.localStorage.setItem('lumen_tour_dismissed', '1')")


def login_student(page, base_ui: str, email: str, runtime_errors: list[str] | None = None) -> None:
    page.context.clear_cookies()
    page.goto(base_ui, wait_until="networkidle")
    email_inp = page.locator("#student-email")
    if email_inp.count() == 0:
        signout = page.locator("button:has-text('Sign out')")
        if signout.count() > 0:
            signout.first.click()
            page.wait_for_timeout(200)
    page.locator("#student-email").wait_for(state="visible", timeout=10000)
    page.fill("#student-email", email)
    page.fill("#student-password", DEMO_PASSWORD)
    page.locator("form button[type='submit']").click()
    page.locator("nav").first.wait_for(state="visible", timeout=12000)
    page.wait_for_timeout(250)
    dismiss_tour_if_open(page)
    if runtime_errors is not None:
        runtime_errors.clear()


def login_campus(page, campus_ui: str, email: str) -> None:
    page.context.clear_cookies()
    page.goto(f"{campus_ui}/login", wait_until="networkidle")
    page.fill("#email", email)
    page.fill("#password", DEMO_PASSWORD)
    page.locator("form button[type='submit']").click()
    page.wait_for_load_state("networkidle")


def run_axe_check(page, context_label: str) -> None:
    if not AXE_JS_PATH.exists():
        return
    has_axe = page.evaluate("() => typeof window.axe !== 'undefined'")
    if not has_axe:
        page.evaluate(AXE_JS_PATH.read_text(encoding="utf-8"))
    results = page.evaluate(
        """async () => {
            const res = await window.axe.run(document, {
                runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa'] }
            });
            return res.violations.map(v => ({
                id: v.id,
                impact: v.impact,
                nodes: v.nodes.length,
                help: v.help
            }));
        }"""
    )
    blocking = [v for v in results if v.get("impact") in ("critical", "serious")]
    assert not blocking, f"Axe accessibility violations at {context_label}: {blocking}"


def check_page_health(
    page,
    context_label: str,
    runtime_errors: list[str],
    screenshot_name: str | None = None,
    check_axe: bool = True,
) -> None:
    page.wait_for_timeout(300)
    overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1")
    assert not overflow, f"Horizontal overflow detected at {context_label}"
    body_text = page.evaluate("() => document.body ? document.body.innerText : ''")
    assert len(body_text.strip()) > 20, f"Empty page body at {context_label}"
    match = FORBIDDEN_REGEX.search(body_text)
    assert not match, f"Forbidden UI string '{match.group(0)}' at {context_label}"
    emoji_hits = contains_emoji(body_text)
    assert not emoji_hits, f"Emoji detected at {context_label}: {emoji_hits}"
    safety = page.locator("a", has_text="Need to talk to someone now?")
    assert safety.count() >= 1, f"Missing SafetyLink at {context_label}"
    aria_live = page.locator("[aria-live]")
    assert aria_live.count() >= 1, f"Missing aria-live region at {context_label}"
    if check_axe:
        run_axe_check(page, context_label)
    if screenshot_name:
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SCREENSHOT_DIR / screenshot_name), full_page=False)
    assert not runtime_errors, f"Browser console/page errors at {context_label}: {runtime_errors}"


def verify_chart_tables(page, label: str) -> None:
    toggles = page.locator("button:has-text('Show as table')")
    cnt = toggles.count()
    assert cnt >= 1, f"Expected chart table toggle(s) on {label}"
    toggles.first.click()
    page.locator("table").first.wait_for(state="visible", timeout=5000)
    headers = page.locator("table th").all_inner_texts()
    rows = page.locator("table tbody tr").count()
    assert len(headers) >= 2 and rows >= 1, f"Empty chart table at {label}"
    hide_btn = page.locator("button:has-text('Show chart'), button:has-text('Show bar')").first
    hide_btn.click()


def run_playwright_suite() -> int:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        tmp_path = Path(tmpdir)
        env = os.environ.copy()
        env["CAMPUS_LMS_DB_PATH"] = str(tmp_path / "campus_lms.db")
        env["LUMEN_DATABASE_URL"] = f"sqlite:///{(tmp_path / 'lumen.db').as_posix()}"
        env["LUMEN_WELLBEING_DB_URL"] = f"sqlite:///{(tmp_path / 'wellbeing.db').as_posix()}"
        env["CAMPUS_LMS_URL"] = "http://127.0.0.1:18002"
        env["LUMEN_WEBHOOK_URL"] = "http://127.0.0.1:18010/v1/webhooks/lms"
        env["LUMEN_WEBHOOK_SECRET"] = "pw-test-webhook-secret"
        env["LUMEN_API_URL"] = "http://127.0.0.1:18010"
        env["FRONTEND_URL"] = "http://127.0.0.1:15175"
        env["FRONTEND_PORT"] = "15175"

        campus_log = open(tmp_path / "campus.log", "w", encoding="utf-8")
        backend_log = open(tmp_path / "backend.log", "w", encoding="utf-8")
        vite_log = open(tmp_path / "vite.log", "w", encoding="utf-8")

        campus_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "apps.campus_lms.app:create_campus_lms_app",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                "18002",
            ],
            cwd=str(ROOT),
            env=env,
            stdout=campus_log,
            stderr=subprocess.STDOUT,
        )
        backend_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "backend.app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "18010",
            ],
            cwd=str(ROOT),
            env=env,
            stdout=backend_log,
            stderr=subprocess.STDOUT,
        )
        npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
        vite_proc = subprocess.Popen(
            [
                npm_cmd,
                "--prefix",
                "frontend",
                "run",
                "dev",
                "--",
                "--host",
                "127.0.0.1",
                "--port",
                "15175",
                "--strictPort",
            ],
            cwd=str(ROOT),
            env=env,
            stdout=vite_log,
            stderr=subprocess.STDOUT,
        )

        try:
            wait_port_ready("http://127.0.0.1:18002/health")
            wait_port_ready("http://127.0.0.1:18010/health")
            seed_res = subprocess.run(
                [sys.executable, "scripts/seed_lumen.py"],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=90,
            )
            if seed_res.returncode != 0:
                raise RuntimeError(f"Seeding failed:\n{seed_res.stdout}\n{seed_res.stderr}")
            wait_port_ready("http://127.0.0.1:15175/")

            base_ui = "http://127.0.0.1:15175"
            campus_ui = "http://127.0.0.1:18002"

            with sync_playwright() as p:
                browser = p.chromium.launch()
                try:
                    context = browser.new_context(viewport={"width": 1280, "height": 800})
                    page = context.new_page()
                    runtime_errors: list[str] = []
                    page.on("pageerror", lambda err: runtime_errors.append(f"pageerror: {err}"))
                    page.on(
                        "console",
                        lambda msg: runtime_errors.append(f"console.{msg.type}: {msg.text}")
                        if msg.type == "error"
                        else None,
                    )

                    personas = [
                        ("aanya", "aanya.sharma@campus.edu"),
                        ("rohan", "rohan.verma@campus.edu"),
                        ("meera", "meera.nair@campus.edu"),
                        ("priya", "priya.menon@campus.edu"),
                        ("sneha", "sneha.pillai@campus.edu"),
                        ("arjun", "arjun.rao@campus.edu"),
                        ("rahul", "rahul.khanna@campus.edu"),
                    ]
                    for tag, email in personas:
                        login_student(page, base_ui, email, runtime_errors)
                        for width, height in ((390, 844), (768, 1024), (1280, 800)):
                            page.set_viewport_size({"width": width, "height": height})
                            page.wait_for_timeout(200)
                            check_page_health(
                                page,
                                f"Home/{tag}@{width}",
                                runtime_errors,
                                screenshot_name=f"home_{tag}_{width}.png",
                                check_axe=(width == 1280),
                            )

                    page.set_viewport_size({"width": 1280, "height": 800})
                    login_student(page, base_ui, "rohan.verma@campus.edu", runtime_errors)
                    verify_chart_tables(page, "Home/rohan")
                    for route_slug, route_path in (
                        ("academic-health", "/academic-health"),
                        ("action-plan", "/action-plan"),
                        ("progress", "/progress"),
                        ("privacy", "/privacy"),
                        ("support-now", "/support-now"),
                        ("integrations", "/integrations"),
                    ):
                        for width, height in ((390, 844), (768, 1024), (1280, 800)):
                            page.set_viewport_size({"width": width, "height": height})
                            page.goto(f"{base_ui}{route_path}", wait_until="networkidle")
                            page.locator("h1").first.wait_for(state="visible", timeout=10000)
                            dismiss_tour_if_open(page)
                            check_page_health(
                                page,
                                f"Rohan/{route_slug}@{width}",
                                runtime_errors,
                                screenshot_name=f"{route_slug}_rohan_{width}.png",
                                check_axe=(width == 1280),
                            )
                        if route_slug in ("academic-health", "progress"):
                            verify_chart_tables(page, f"Rohan/{route_slug}")

                    page.set_viewport_size({"width": 1280, "height": 800})
                    login_student(page, base_ui, "sneha.pillai@campus.edu", runtime_errors)
                    page.locator("button[aria-label='Stress rating 4']").click()
                    page.locator("button[aria-label='Feeling connected rating 4']").click()
                    page.locator("button:has-text('Family or money')").click()
                    page.locator("button:has-text('Save check-in')").click()
                    page.locator("text=Saved to your check-in log.").wait_for(state="visible", timeout=10000)

                    options_card = page.locator("section[aria-labelledby='your-options-heading']")
                    options_card.wait_for(state="visible", timeout=10000)
                    assert options_card.locator("text=Academic Flexibility").count() >= 1
                    assert options_card.locator("text=Faculty Mentor").count() >= 1
                    assert options_card.locator("text=Financial Aid").count() >= 1
                    assert options_card.locator("text=Campus Counselling Centre").count() == 0

                    fin_chk = options_card.locator("label", has_text="Financial Aid").locator("input[type='checkbox']").first
                    if fin_chk.is_checked():
                        fin_chk.uncheck()
                    options_card.locator("button:has-text('Request selected desk(s)')").click()
                    options_card.locator("text=with one shared Context Capsule.").wait_for(state="visible", timeout=10000)

                    campus_ctx = browser.new_context(viewport={"width": 1280, "height": 800})
                    campus_page = campus_ctx.new_page()

                    login_campus(campus_page, campus_ui, "financial.desk@campus.edu")
                    assert "Sneha Pillai" not in campus_page.inner_text("body")

                    login_campus(campus_page, campus_ui, "flexibility.desk@campus.edu")
                    sneha_row = campus_page.locator("tr", has_text="Sneha Pillai").first
                    sneha_row.wait_for(state="visible", timeout=10000)
                    sneha_row.locator("a:has-text('Open Case Detail')").click()
                    campus_page.locator("text=Attached Context Capsule").wait_for(state="visible", timeout=10000)
                    sneha_row = campus_page.locator("tr", has_text="Sneha Pillai").first
                    sneha_row.locator("select[name='department']").select_option("Student Affairs")
                    sneha_row.locator("button:has-text('Redirect')").click()
                    try:
                        campus_page.locator("text=Redirected").wait_for(state="visible", timeout=10000)
                    except Exception as exc:
                        raise AssertionError(
                            f"Redirect banner missing at {campus_page.url}; body={campus_page.inner_text('body')[:500]}"
                        ) from exc

                    login_campus(campus_page, campus_ui, "affairs.desk@campus.edu")
                    sneha_aff_row = campus_page.locator("tr", has_text="Sneha Pillai").first
                    sneha_aff_row.wait_for(state="visible", timeout=10000)
                    sneha_aff_row.locator("a:has-text('Open Case Detail')").click()
                    campus_page.locator("text=Attached Context Capsule").wait_for(state="visible", timeout=10000)
                    sneha_aff_row = campus_page.locator("tr", has_text="Sneha Pillai").first
                    sneha_aff_row.locator("select[name='status']").select_option("resolved")
                    sneha_aff_row.locator("button:has-text('Status')").click()
                    campus_page.locator("text=Updated").wait_for(state="visible", timeout=10000)

                    login_campus(campus_page, campus_ui, "services.manager@campus.edu")
                    mgr_text = campus_page.inner_text("body")
                    assert "Not enough requests to show" in mgr_text
                    assert "Sneha Pillai" not in mgr_text

                    page.goto(f"{base_ui}/action-plan", wait_until="networkidle")
                    page.locator("text=Audit Access Log").first.wait_for(state="visible", timeout=10000)
                    ap_body = page.inner_text("body")
                    assert "Academic Flexibility" in ap_body and "Student Affairs" in ap_body, ap_body[:500]
                    assert "Did you get the help you needed?" in ap_body, ap_body[:1200]

                    login_student(page, base_ui, "aanya.sharma@campus.edu", runtime_errors)
                    page.locator("text=Inside your usual range").first.wait_for(state="visible", timeout=10000)
                    login_campus(campus_page, campus_ui, "kavita.rao@campus.edu")
                    campus_page.select_option("#score_student", "stu_aanya")
                    campus_page.select_option("#score_assessment", "CS301-A5")
                    campus_page.fill("#score_value", "66")
                    campus_page.locator("button:has-text('Post Score and Emit Webhook')").click()
                    campus_page.locator("text=Posted score").first.wait_for(state="visible", timeout=10000)
                    page.reload(wait_until="networkidle")
                    page.locator("text=Database Systems").first.wait_for(state="visible", timeout=10000)

                    login_campus(campus_page, campus_ui, "support.officer@campus.edu")
                    assert "Rahul Khanna" in campus_page.inner_text("body")
                    assert "Alternative Explanations Considered" in campus_page.inner_text("body")

                    login_student(page, base_ui, "priya.menon@campus.edu", runtime_errors)
                    page.locator("a:has-text('Need to talk to someone now?')").first.click()
                    page.locator("button:has-text('I need urgent help now')").click()
                    page.locator("text=Urgent request logged").first.wait_for(state="visible", timeout=10000)

                    login_campus(campus_page, campus_ui, "oncall.duty@campus.edu")
                    campus_page.locator("button:has-text('Acknowledge')").first.click()
                    campus_page.locator("text=Acknowledged").first.wait_for(state="visible", timeout=10000)
                    page.reload(wait_until="networkidle")
                    page.locator("text=Acknowledged by").first.wait_for(state="visible", timeout=10000)

                    campus_ctx.close()
                    assert not runtime_errors, f"Unexpected browser runtime errors: {runtime_errors}"
                    print("PLAYWRIGHT_STEP7_ALL_PASSED")
                finally:
                    browser.close()
        finally:
            for proc in (vite_proc, backend_proc, campus_proc):
                try:
                    if os.name == "nt":
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            capture_output=True,
                            timeout=5,
                        )
                    else:
                        proc.terminate()
                        proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            for fh in (campus_log, backend_log, vite_log):
                try:
                    fh.close()
                except Exception:
                    pass
    return 0


if __name__ == "__main__":
    raise SystemExit(run_playwright_suite())

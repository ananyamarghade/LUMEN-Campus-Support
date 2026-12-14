import os
import socket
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


def check_page_health(page, context_label: str, runtime_errors: list[str]) -> None:
    page.wait_for_timeout(350)
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth > window.innerWidth + 1"
    )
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
    assert not runtime_errors, f"Browser console/page errors at {context_label}: {runtime_errors}"


def run_playwright_suite() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        tmp_path = Path(tmpdir)
        env = os.environ.copy()
        env["CAMPUS_LMS_DB_PATH"] = str(tmp_path / "campus_lms.db")
        env["LUMEN_DATABASE_URL"] = f"sqlite:///{(tmp_path / 'lumen.db').as_posix()}"
        env["LUMEN_WELLBEING_DB_URL"] = f"sqlite:///{(tmp_path / 'wellbeing.db').as_posix()}"
        env["CAMPUS_LMS_URL"] = "http://127.0.0.1:18002"
        env["LUMEN_WEBHOOK_URL"] = "http://127.0.0.1:18000/v1/webhooks/lms"
        env["LUMEN_WEBHOOK_SECRET"] = "test-lumen-secret-123"
        env["LUMEN_API_URL"] = "http://127.0.0.1:18000"
        env["FRONTEND_PORT"] = "15173"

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
                "18000",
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
                "15173",
                "--strictPort",
            ],
            cwd=str(ROOT),
            env=env,
            stdout=vite_log,
            stderr=subprocess.STDOUT,
        )

        try:
            wait_port_ready("http://127.0.0.1:18002/health")
            wait_port_ready("http://127.0.0.1:18000/v1/health")
            seed_res = subprocess.run(
                [sys.executable, "scripts/seed_lumen.py"],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if seed_res.returncode != 0:
                raise RuntimeError(f"Seeding failed:\n{seed_res.stdout}\n{seed_res.stderr}")
            wait_port_ready("http://127.0.0.1:15173/")

            base_ui = "http://127.0.0.1:15173"
            campus_ui = "http://127.0.0.1:18002"
            api_base = "http://127.0.0.1:18000"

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
                        "stu_aanya",
                        "stu_rohan",
                        "stu_meera",
                        "stu_priya",
                        "stu_karan",
                        "stu_divya",
                        "stu_neil",
                        "stu_tara",
                        "stu_isha",
                    ]
                    page.goto(base_ui, wait_until="domcontentloaded")
                    for sid in personas:
                        page.evaluate(f"() => localStorage.setItem('lumen_student_token', 'tok_{sid}')")
                        for width, height in [(390, 844), (768, 1024), (1280, 800)]:
                            page.set_viewport_size({"width": width, "height": height})
                            page.reload(wait_until="networkidle")
                            page.locator("h1").first.wait_for(state="visible", timeout=10000)
                            check_page_health(page, f"Home/{sid}@{width}px", runtime_errors)

                    page.set_viewport_size({"width": 1280, "height": 800})
                    page.goto(base_ui, wait_until="networkidle")
                    page.evaluate("() => localStorage.setItem('lumen_student_token', 'tok_stu_priya')")
                    for route_path in ["/academic-health", "/action-plan", "/progress", "/privacy", "/support-now", "/integrations", "/unknown-route"]:
                        page.goto(f"{base_ui}{route_path}", wait_until="networkidle")
                        page.locator("h1").first.wait_for(state="visible", timeout=10000)
                        check_page_health(page, f"Priya{route_path}@1280px", runtime_errors)

                    page.goto(base_ui, wait_until="networkidle")
                    page.evaluate("() => localStorage.setItem('lumen_student_token', 'tok_stu_karan')")
                    page.reload(wait_until="networkidle")
                    page.locator("button[aria-label='Stress rating 2']").wait_for(state="visible", timeout=10000)
                    t_start = time.time()
                    page.locator("button[aria-label='Stress rating 2']").focus()
                    page.keyboard.press("Enter")
                    for _ in range(12):
                        page.keyboard.press("Tab")
                        focused_label = page.evaluate(
                            "() => document.activeElement ? (document.activeElement.getAttribute('aria-label') || document.activeElement.textContent || '') : ''"
                        )
                        if "Feeling connected rating 4" in focused_label:
                            page.keyboard.press("Enter")
                            break
                    page.locator("button", has_text="Save check-in").focus()
                    page.keyboard.press("Enter")
                    page.locator("text=Check-in saved against your personal baseline.").wait_for(
                        state="visible", timeout=10000
                    )
                    elapsed_kb = time.time() - t_start
                    assert elapsed_kb < 60.0, f"Keyboard check-in took {elapsed_kb:.2f}s >= 60s"

                    httpx.post(f"{api_base}/v1/demo/reset", timeout=20.0).raise_for_status()
                    page.goto(base_ui, wait_until="networkidle")
                    page.evaluate("() => localStorage.setItem('lumen_student_token', 'tok_stu_aanya')")
                    page.reload(wait_until="networkidle")
                    page.locator("text=Inside baseline").wait_for(state="visible", timeout=10000)

                    page.goto(f"{base_ui}/integrations", wait_until="networkidle")
                    page.locator("text=Campus LMS (Demo Campus)").first.wait_for(state="visible", timeout=10000)

                    campus_tab = context.new_page()
                    campus_tab.goto(f"{campus_ui}/console", wait_until="networkidle")
                    campus_tab.select_option("#score_student", "stu_aanya")
                    campus_tab.select_option("#score_assessment", "CS301-A5")
                    campus_tab.fill("#score_value", "66")
                    campus_tab.click("button:has-text('Post Score and Emit Webhook')")
                    campus_tab.locator("text=Posted score").wait_for(state="visible", timeout=10000)

                    page.goto(base_ui, wait_until="networkidle")
                    page.locator("text=Database Systems").first.wait_for(state="visible", timeout=10000)
                    page.locator("text=Evidence: ").first.wait_for(state="visible", timeout=10000)

                    page.goto(f"{base_ui}/action-plan", wait_until="networkidle")
                    page.locator("button:has-text('Mark done')").first.click()
                    page.wait_for_timeout(500)

                    campus_tab.goto(f"{campus_ui}/console", wait_until="networkidle")
                    campus_tab.click("button:has-text('Advance Week')")
                    campus_tab.locator("text=Advanced simulated clock to week 9").wait_for(state="visible", timeout=10000)
                    campus_tab.click("button:has-text('Advance Week')")
                    campus_tab.locator("text=Advanced simulated clock to week 10").wait_for(state="visible", timeout=10000)
                    campus_tab.close()

                    page.goto(f"{base_ui}/progress", wait_until="networkidle")
                    page.locator("text=Your trend since you did this").first.wait_for(state="visible", timeout=10000)
                    page.locator("text=Recovering").first.wait_for(state="visible", timeout=10000)

                    httpx.post(f"{api_base}/v1/demo/reset", timeout=20.0).raise_for_status()
                    page.goto(base_ui, wait_until="networkidle")
                    page.keyboard.press("Control+Shift+D")
                    presenter_dialog = page.get_by_role("dialog", name="Presenter Console")
                    presenter_dialog.wait_for(state="visible", timeout=10000)
                    presenter_dialog.locator("button", has_text="Priya Menon").click()
                    presenter_dialog.locator("button[aria-label='Close presenter console']").click()

                    page.locator("h1:has-text('Priya Menon')").wait_for(state="visible", timeout=10000)
                    page.locator("text=MULTIPLE_PERSISTENT").first.wait_for(state="visible", timeout=10000)
                    page.locator("text=Your grades and attendance have stayed steady.").first.wait_for(
                        state="visible", timeout=10000
                    )

                    page.goto(f"{base_ui}/action-plan", wait_until="networkidle")
                    page.locator("text=No reply yet").first.wait_for(state="visible", timeout=10000)
                    page.locator("text=Days open: 9").first.wait_for(state="visible", timeout=10000)
                    wellbeing_chk = page.locator("label", has_text="Wellbeing trend statements only").locator("input[type='checkbox']").first
                    assert not wellbeing_chk.is_checked(), "Wellbeing capsule section must default off"

                    page.locator("button:has-text('Attach confirmed Context Capsule')").first.click()
                    page.locator("text=Context Capsule attached to this request.").wait_for(state="visible", timeout=10000)
                    page.locator("button:has-text('Send follow-up (1 per 48h)')").first.click()
                    page.locator("text=Follow-up sent to the assigned desk.").wait_for(state="visible", timeout=10000)

                    cap_read_1 = httpx.get(
                        f"{api_base}/v1/staff/requests/req_priya_counselling/capsule",
                        headers={"Authorization": "Bearer tok_staff_counselling"},
                        timeout=10.0,
                    )
                    assert cap_read_1.status_code == 200

                    desk_tab = context.new_page()
                    desk_tab.goto(f"{campus_ui}/desk", wait_until="networkidle")
                    priya_row = desk_tab.locator("tr", has_text="req_priya_counselling")
                    priya_row.locator("button:has-text('Handle follow-up')").click()
                    desk_tab.locator("text=Handled follow-up for req_priya_counselling").wait_for(
                        state="visible", timeout=10000
                    )
                    priya_row = desk_tab.locator("tr", has_text="req_priya_counselling")
                    priya_row.locator("select[name='department']").select_option("Student Affairs")
                    priya_row.locator("button:has-text('Redirect')").click()
                    desk_tab.locator("text=Redirected req_priya_counselling to Student Affairs").wait_for(
                        state="visible", timeout=10000
                    )
                    desk_tab.close()

                    cap_read_2 = httpx.get(
                        f"{api_base}/v1/staff/requests/req_priya_counselling/capsule",
                        headers={"Authorization": "Bearer tok_staff_counselling"},
                        timeout=10.0,
                    )
                    assert cap_read_2.status_code == 200

                    page.reload(wait_until="networkidle")
                    page.locator("text=Desk: Counselling").first.wait_for(state="visible", timeout=10000)
                    page.locator("text=Desk: Student Affairs").first.wait_for(state="visible", timeout=10000)

                    cap_link = page.locator("a", has_text="Open /capsule/").first
                    cap_href = cap_link.get_attribute("href")
                    assert cap_href, "Expected public capsule link href"

                    public_tab = context.new_page()
                    public_tab.goto(f"{base_ui}{cap_href}", wait_until="domcontentloaded")
                    public_tab.locator("text=Shared LUMEN Context Capsule").first.wait_for(state="visible", timeout=10000)

                    page.locator("button:has-text('Revoke')").first.click()
                    page.locator("text=Revoked").first.wait_for(state="visible", timeout=10000)

                    public_tab.reload(wait_until="domcontentloaded")
                    public_tab.locator("text=has expired, reached its view limit, or was revoked").first.wait_for(
                        state="visible", timeout=10000
                    )
                    public_tab.close()

                    assert not runtime_errors, f"Unexpected browser runtime errors: {runtime_errors}"
                    print("PLAYWRIGHT_ALL_PASSED")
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

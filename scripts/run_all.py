"""Start the whole platform locally: 5 microservices + the gateway (which also serves the web app)."""
import os
import subprocess
import sys
import time
import urllib.request

from common import ROOT, PATHS, load_env

load_env()
PORT = os.getenv("PORT", "8000")
SERVICES = [("auth", "auth_service.main:app", 8101), ("academic", "academic_service.main:app", 8102), ("schedule", "schedule_service.main:app", 8103),
            ("report", "report_service.main:app", 8104), ("ai", "ai_service.main:app", 8105)]
env = {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, PATHS))}
procs = []


def start(name, target, port, appdir):
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--app-dir", str(appdir), "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"], env=env, cwd=ROOT)
    procs.append((name, p))


def wait(url, name):
    for _ in range(60):
        try:
            urllib.request.urlopen(url, timeout=1)
            return True
        except Exception:
            time.sleep(0.5)
    print(f"  ! {name} did not become healthy")
    return False


try:
    for name, target, port in SERVICES:
        start(name, target, port, ROOT / "services" / name)
    for name, _, port in SERVICES:
        wait(f"http://127.0.0.1:{port}/health", name)
        print(f"  [ok] {name}-service on :{port}")
    start("gateway", "gateway.main:app", PORT, ROOT / "services" / "gateway")
    wait(f"http://127.0.0.1:{PORT}/api/health", "gateway")
    print(f"\nTimetable Platform running at http://localhost:{PORT}  (Ctrl+C to stop)")
    if os.getenv("OPEN_BROWSER", "1") == "1":
        import webbrowser
        webbrowser.open(f"http://localhost:{PORT}")
    while all(p.poll() is None for _, p in procs):
        time.sleep(1)
    print("A service stopped unexpectedly - shutting down.")
except KeyboardInterrupt:
    print("\nStopping...")
finally:
    for _, p in procs:
        p.terminate()
    for _, p in procs:
        try:
            p.wait(5)
        except Exception:
            p.kill()

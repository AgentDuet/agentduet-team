"""Boot the frozen Team daemon on Windows and check its token-protected API."""
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

home = Path(os.environ["AGENTDUET_HOME"])
exe = Path("dist-bin/agentduet-desktop/agentduet-desktop.exe").resolve()
status = subprocess.check_output([exe, "status"], text=True)
assert "edition  : team" in status, status
process = subprocess.Popen([exe, "run", "--headless", "--no-channel"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
try:
    site = None
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError(f"daemon exited {process.returncode}")
        try:
            site = (home / "run/site-url").read_text().strip()
            parsed = urllib.parse.urlsplit(site)
            check = f"{parsed.scheme}://{parsed.netloc}/api/state?{parsed.query}"
            with urllib.request.urlopen(check, timeout=2) as response:
                assert response.status == 200
            break
        except (OSError, urllib.error.URLError, AssertionError):
            time.sleep(.25)
    else:
        raise RuntimeError("daemon never served its local site")
    parsed = urllib.parse.urlsplit(site)
    token = urllib.parse.parse_qs(parsed.query)["t"][0]
    base = f"{parsed.scheme}://{parsed.netloc}"
    with urllib.request.urlopen(base + "/api/panel?t=" + urllib.parse.quote(token), timeout=5) as response:
        panel = json.load(response)
    assert panel["edition"] == "team", panel
    try:
        urllib.request.urlopen(base + "/api/state", timeout=5)
        raise AssertionError("API accepted a request without its token")
    except urllib.error.HTTPError as error:
        assert error.code == 401, error
    running = subprocess.check_output([exe, "status"], text=True)
    assert "daemon   : running, pid " in running, running
    stopped = subprocess.check_output([exe, "stop"], text=True)
    assert "Stopped (pid " in stopped, stopped
    print("frozen Team daemon served the authenticated API and stopped by verified PID")
finally:
    subprocess.run([exe, "stop"], timeout=20, check=False)
    if process.poll() is None:
        process.terminate()
    process.wait(timeout=10)

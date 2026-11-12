"""Prove Team contains no AI/ASR and runs with AI libraries blocked.

The historical filename is retained. Copy the actual source, assert every forbidden module
and data file is already absent, block AI libraries, import every core module, merge and
delete a call, then boot the daemon on port zero and exercise its authenticated routes.

Run: .venv-build/bin/python tests/test_recorder.py
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
PKG = ROOT / "src" / "agentduet_desktop"
sys.path.insert(0, str(ROOT / "src"))
from agentduet_desktop import edition  # noqa: E402  (the list of what to delete)

#: What the team's UI calls (GET unless a body is given). The full list a native shell and
#: the frozen HTML pages reach on the team path; an AI route here would be a bug in the list.
ROUTES = [
    ("/api/state", None), ("/api/panel", None), ("/api/threads", None),
    ("/api/threads?open=%2B12025550101", None),
    ("/api/setup/current", None), ("/api/permissions", None), ("/api/about", None),
    ("/api/ui", None), ("/api/install", None), ("/api/connector/signin", None),
    ("/api/setup/setting", {"field": "name", "value": "Pat"}),
    ("/api/seen", {"who": "+12025550101"}),
    ("/api/name", {"who": "+12025550101", "name": "Sam"}),
    ("/app.css", None), ("/logo.png", None),
]

#: Routes that belong to the AI half. In the team they must not exist at all (404), not
#: merely refuse.
AI_ROUTES = ["/api/chat_history", "/api/models", "/api/proposals", "/api/setup/decider",
             "/api/setup/stt", "/api/people", "/api/canvas/available", "/api/pending",
             "/secretary", "/api/setup/questions"]

passed = failed = 0


def check(label, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {label}")
    else:
        failed += 1
        print(f"  FAIL  {label}")
        if detail:
            print("        " + str(detail).replace("\n", "\n        "))


#: Run first in the child: AI libraries refuse to import, as they are absent from the binary.
BLOCKER = f"""
import importlib.abc, sys
_AI = {list(edition.AI_LIBRARIES)!r}
class _Absent(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if any(name == m or name.startswith(m + ".") for m in _AI):
            raise ModuleNotFoundError(f"No module named {{name!r}} (absent from the team)")
        return None
sys.meta_path.insert(0, _Absent())
"""


def stripped_tree(at: pathlib.Path) -> pathlib.Path:
    dest = at / "agentduet_desktop"
    shutil.copytree(PKG, dest, ignore=shutil.ignore_patterns("__pycache__"))
    assert not [m for m in edition.AI_MODULES if (dest / f"{m}.py").exists()]
    assert not [str(p) for pattern in edition.AI_DATA for p in dest.glob(pattern) if p.is_file()]
    (at / "_absent.py").write_text(BLOCKER)
    return at


def env(tree: pathlib.Path, home: pathlib.Path, **extra) -> dict:
    keep = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "TMPDIR")}
    return {**keep, "PYTHONPATH": str(tree), "HOME": str(home.parent),
            "AGENTDUET_HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1", **extra}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def request(base, token, path, body=None, limit=400):
    url = f"{base}{path}{'&' if '?' in path else '?'}t={token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json",
                                          "X-Token": token, "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()[:limit]
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:limit]


#: Run in the stripped tree: two legs of one call, then the team's merge. No transcript is
#: written and none is waited for.
MERGE_CHECK = """
import _absent, wave
from agentduet_desktop import calls, carry, merge
carry.legs().mkdir(parents=True, exist_ok=True)
stem = "20261003T100000-cR"
calls.record("cR", "+12025550101", "carried", outgoing=True, started=1759456800.0)
for leg, start in (("caller", "100.0"), ("callee", "100.5")):
    w = carry.legs() / f"{stem}-{leg}.wav"
    with wave.open(str(w), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(carry.SAMPLE_RATE)
        f.writeframes(b"\\x01\\x00" * carry.SAMPLE_RATE)
    w.with_suffix(".start").write_text(start)
part = carry.legs() / f"{stem}-callee.wav.part"
part.write_text("")
assert merge.once() == 0, "merged while a leg was still being written"
part.unlink()
assert merge.once() == 1
from agentduet_desktop import audiofile
out = carry.merged_audio(stem)
# AAC on a Mac, WAV elsewhere: the team keeps the small format too (audiofile.py).
assert out.suffix == audiofile.extension(), out
channels, rate, _, frames = audiofile.read(out)
assert channels == 2, channels
assert abs(len(frames) / 4 / rate - 1.5) < 0.05, len(frames) / 4 / rate
text = carry.merged_txt(stem).read_text()
head, body = carry.split_txt(text)
assert head.startswith("Call: +12025550101") and "Direction: outgoing" in head, text
assert "Length: 0:02" in head and f"Recording: {out.name}" in head, text
assert body == "", "a transcript appeared in the team: " + body
assert not list(carry.recordings().glob(".*.part")), "a half-written file was left"
assert carry.transcript_of([out.name], carry.recordings()) == ""
assert merge.once() == 0, "merged twice"
assert not merge.leg_files(stem), "the legs were kept after the merge"
from agentduet_desktop import erase
assert erase.delete_call("cR")["ok"], "the team could not delete a call"
assert not out.exists() and calls.get("cR") is None, "the deleted call is still there"
print("ok")
"""


def boot(tree: pathlib.Path, home: pathlib.Path, log: pathlib.Path) -> None:
    """Start the daemon from `tree` (site only), and check what it serves."""
    port = 0
    pre = "import _absent\n"
    with log.open("w") as f:
        proc = subprocess.Popen(
            [sys.executable, "-c",
             pre + "import sys\nfrom agentduet_desktop import cli\n"
             "sys.exit(cli.main(['run', '--headless', '--no-channel', '--force']))"],
            stdout=f, stderr=subprocess.STDOUT,
            env=env(tree, home, SECRETARY_CHANNEL="0", SECRETARY_WEB_PORT=str(port)))
    try:
        token_file = home / "run" / "web-token"
        deadline = time.time() + 60
        up = False
        while time.time() < deadline and proc.poll() is None:
            try:
                site = home / "run" / "site-url"
                if site.exists():
                    from urllib.parse import urlparse
                    port = urlparse(site.read_text().strip()).port or 0
                with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                    up = token_file.exists()
            except OSError:
                pass
            if up:
                break
            time.sleep(0.3)
        check("daemon binds", up, log.read_text()[-1500:])
        if up:
            check("port zero became an ephemeral port", port > 0 and port != 8899, port)
            token = token_file.read_text().strip()
            base = f"http://127.0.0.1:{port}"
            code, _ = request(base, "wrong-token", "/api/panel")
            check("the API refuses an invalid token", code in (401, 403), code)
            for path, body in ROUTES:
                code, text = request(base, token, path, body)
                check(f"{'POST' if body else 'GET '} {path} → {code}", code < 500,
                      text.decode(errors="replace"))
            code, text = request(base, token, "/api/panel", limit=None)
            panel = json.loads(text or b"{}") if code == 200 else {}
            want = "team"
            check(f"the panel says {want}", panel.get("edition") == want, panel.get("edition"))
            check("the panel carries no AI fields", "model" not in panel and "ai_on" not in panel, sorted(panel))
            # ITS OWN TERMS (legal/team/): served, and naming nothing of the AI — the words
            # the bundle audit looks for in the shell, applied to what the owner agrees to.
            code, text = request(base, token, "/api/terms", limit=None)
            terms = json.loads(text or b"{}") if code == 200 else {}
            shown = terms.get("terms", "") + terms.get("privacy", "")
            title = "AgentDuet Team — Terms of Use"
            check("the terms are Team’s own",
                  title in shown and len(shown) > 3000, shown[:200])
            if True:
                import re as _re
                ai = sorted({m.group(0) for m in _re.finditer(
                    r"\b(AI|transcri\w*|summar\w*|assistant|Gemma|Qwen|Whisper|Strands|decision "
                    r"model|Hugging Face|model)\b", shown, _re.I)})
                check("and name nothing of the AI", not ai, ai)
            for path in AI_ROUTES:
                code, _ = request(base, token, path)
                check(f"no {path} (got {code})", code == 404)
        time.sleep(0.5)
        text = log.read_text()
        bad = [l for l in text.splitlines()
               if "Traceback" in l or "ModuleNotFoundError" in l or "absent from the team" in l]
        check("no traceback in the daemon's log", not bad, "\n".join(bad[:8]) + "\n" + text[-2500:])
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> int:
    work = pathlib.Path(tempfile.mkdtemp(prefix="team-edition-"))
    tree = stripped_tree(work / "tree")
    home = work / "user" / "home"
    home.parent.mkdir(parents=True)

    print("\n-- the edition is the team, and the AI is gone --")
    out = subprocess.run([sys.executable, "-c",
                          "import _absent\nfrom agentduet_desktop import edition\n"
                          "print(edition.name(), edition.ai())"],
                         capture_output=True, text=True, env=env(tree, home))
    check("edition reads team", out.stdout.strip() == "team False", out.stderr[-400:])
    left = [m for m in edition.AI_MODULES if (tree / "agentduet_desktop" / f"{m}.py").exists()]
    check("no AI module in the tree", not left, left)

    print("\n-- a new instance is seeded with the team's own settings --")
    out = subprocess.run([sys.executable, "-c",
                          "import _absent\nfrom agentduet_desktop import owner, paths\n"
                          "print(paths.SETTINGS.read_text())\nprint('CALLS=' + owner.calls())\n"
                          "print('KNOWLEDGE=' + str(paths.KNOWLEDGE.exists()))"],
                         capture_output=True, text=True, env=env(tree, work / "user" / "seed"))
    text = out.stdout
    check("seeded, carrying", "CALLS=carry" in text, (out.stdout + out.stderr)[-600:])
    check("with nothing of an agent, a model or a transcript in it",
          not re.search(r"\b(agent|model|transcri\w*|whisper|assistant|AI)\b", text, re.I),
          text[:800])
    check("and no knowledge folder", "KNOWLEDGE=False" in text, text[-200:])
    out = subprocess.run([sys.executable, "-c", "from agentduet_desktop import edition\n"
                          "print(edition.name())"], capture_output=True, text=True,
                         env=env(tree, home, AGENTDUET_EDITION="full"))
    check("and the environment cannot talk a team build out of it",
          out.stdout.strip() == "team", out.stdout + out.stderr[-300:])

    print("\n-- every core module imports without the AI --")
    core = sorted(p.stem for p in (tree / "agentduet_desktop").glob("*.py")
                  if p.stem not in ("__main__", "_absent"))
    for m in core:
        out = subprocess.run([sys.executable, "-c", f"import _absent\nimport agentduet_desktop.{m}"],
                             capture_output=True, text=True, env=env(tree, home))
        check(f"import {m}", out.returncode == 0, (out.stderr.strip().splitlines() or [""])[-1])

    print("\n-- a call's two legs merge into one file, with no speech engine --")
    out = subprocess.run([sys.executable, "-c", MERGE_CHECK], capture_output=True, text=True,
                         env=env(tree, work / "user" / "merge"))
    check("merged once, both sides aligned, the call's details and no transcript",
          out.stdout.strip() == "ok",
          (out.stdout + out.stderr)[-800:])

    print("\n-- the team daemon boots, and its routes answer --")
    boot(tree, home, work / "team.log")

    print(f"\n  {passed} passed, {failed} failed\n")
    if not failed:
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(f"  (left for a look: {work})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

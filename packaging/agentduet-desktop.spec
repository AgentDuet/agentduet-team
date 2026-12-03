# Team daemon on macOS and Windows: no AI or speech runtimes.
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
sys.path.insert(0, str(Path(SPECPATH).parent / "src"))
from agentduet_desktop import edition

import subprocess as _sp
try:
    _sha = _sp.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                   cwd=str(Path(SPECPATH).parent)).stdout.strip()
    _dirty = bool(_sp.run(["git", "status", "--porcelain"], capture_output=True, text=True,
                          cwd=str(Path(SPECPATH).parent)).stdout.strip())
except Exception:
    _sha, _dirty = "", False
#: A UTC build timestamp, ALWAYS, not only for dirty trees. Two reasons a commit id alone is
#: not enough:
#:
#:  1. It cannot separate two builds of the same dirty tree, which during an alpha is the normal
#:     case — one `+dirty` id can name a dozen different binaries built minutes apart.
#:  2. It has no ORDER. Given two builds, a sha cannot say which is newer, and "is the one I
#:     installed older than the one I am running?" is exactly what the installer must answer.
import datetime as _dt
_built = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
if _sha:
    (Path(SPECPATH).parent / "src" / "agentduet_desktop" / "_build.py").write_text(
        f'COMMIT = "{_sha}{"+dirty" if _dirty else ""}"\n'
        f'BUILT = "{_built}"\n')


datas = collect_data_files("agentduet_desktop", includes=[
    "*.css", "*.png", "fonts/**/*", "templates-team/**/*", "legal/team/**/*"])
datas += collect_data_files("certifi")
a = Analysis([str(Path(SPECPATH).parent / "entry.py")],
    pathex=[str(Path(SPECPATH).parent / "src")],
    binaries=[], datas=datas,
    hiddenimports=[*collect_submodules("agentduet_desktop"), *collect_submodules("aiohttp"),
                   "certifi", *(["webview"] if sys.platform == "darwin" else [])],
    excludes=[*edition.AI_LIBRARIES, *("agentduet_desktop." + m for m in edition.AI_MODULES)])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [("X utf8=1", None, "OPTION")],
    exclude_binaries=True, name="agentduet-desktop", console=True, upx=False)
if sys.platform == "win32":
    background = EXE(pyz, a.scripts, [("X utf8=1", None, "OPTION")],
        exclude_binaries=True, name="agentduet-team-daemon", console=False, upx=False)
    coll = COLLECT(exe, background, a.binaries, a.datas, strip=False, upx=False,
                   name="agentduet-desktop")
else:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="agentduet-desktop")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="AgentDuet Team.app", icon=None,
        bundle_identifier="com.b3networks.agentduet-team",
        info_plist={"CFBundleName": "AgentDuet Team", "LSMinimumSystemVersion": "14.0"})

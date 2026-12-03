"""Reject AI/ASR code or native libraries in the shipped Windows Team daemon."""
import fnmatch
from pathlib import Path
import re
import sys

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from agentduet_desktop import edition  # noqa: E402

bundle = ROOT / "dist-bin/agentduet-desktop"
for name in ("agentduet-desktop.exe", "agentduet-team-daemon.exe"):
    archive = CArchiveReader(str(bundle / name))
    pyz = next(n for n in archive.toc if n.endswith(".pyz"))
    modules = archive.open_embedded_archive(pyz).toc
    for module in modules:
        assert not (module.startswith("agentduet_desktop.") and
                    module.split(".")[1] in edition.AI_MODULES), module
        assert not any(module == lib or module.startswith(lib + ".")
                       for lib in edition.AI_LIBRARIES), module

for path in bundle.rglob("*"):
    if not path.is_file():
        continue
    assert not (path.suffix.lower() == ".dll" and
                re.search(r"llama|ggml|whisper|onnxruntime|tokenizers|wasmtime|ctranslate",
                          path.name, re.I)), path
    if "agentduet_desktop" in path.parts:
        rel = path.relative_to(next(p for p in path.parents if p.name == "agentduet_desktop"))
        assert not any(fnmatch.fnmatch(rel.as_posix(), pattern)
                       for pattern in edition.AI_DATA), path

print("Windows Team bundle contains no AI or ASR")

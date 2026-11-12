"""Versioned Team Terms of Use and Privacy Policy."""
from __future__ import annotations

import json
import pathlib
import time

from . import edition, paths

#: The version of the terms an agreement is to. Bump it when the owner must read them again.
VERSION = "2026-10-05"

DOCUMENTS = {"terms": "terms.md", "privacy": "privacy.md"}


def folder() -> pathlib.Path:
    """THE RECORDER HAS ITS OWN TEXTS (2026-10-05), with nothing about AI in them: it contains no
    AI, and the full texts name the models. Its build leaves the full texts out (edition.AI_DATA),
    so the bundle a partner's reviewer lists names no model either."""
    base = pathlib.Path(__file__).resolve().parent / "legal"
    return base / "team"


HERE = folder()


def _record() -> pathlib.Path:
    return paths.RUN / "terms.json"


def text(name: str) -> str:
    """One document, as the owner reads it."""
    return (folder() / DOCUMENTS[name]).read_text(encoding="utf-8")


def agreement() -> dict:
    """What the owner agreed to, or {} if nothing readable is on file."""
    try:
        got = json.loads(_record().read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def agreed() -> bool:
    """Whether the owner has agreed to THESE terms."""
    return agreement().get("version") == VERSION


def agree(version: str) -> bool:
    """Record the owner's agreement. Refused unless `version` is the one being shown now, so an
    agreement can never be to words the owner was not shown."""
    if version != VERSION:
        return False
    paths.RUN.mkdir(parents=True, exist_ok=True)
    record = {"version": VERSION, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
              "edition": edition.name()}
    tmp = _record().with_suffix(".part")
    tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    tmp.replace(_record())
    return True


def state() -> dict:
    """What a UI needs to show the terms and ask for agreement."""
    got = agreement()
    return {"version": VERSION, "agreed": got.get("version") == VERSION,
            "agreed_at": got.get("at", "") if got.get("version") == VERSION else "",
            "terms": text("terms"), "privacy": text("privacy")}

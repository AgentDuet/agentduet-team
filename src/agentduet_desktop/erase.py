"""Delete a call and its recording, metadata and working legs. Active calls cannot be deleted."""
from __future__ import annotations

import logging
import pathlib
import re

from . import calls, carry, edition, merge, paths

logger = logging.getLogger("secretary")

#: What a call id looks like. Anything else is refused before it reaches a file name.
CALL_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _stem(name: str) -> str:
    """`<stamp>-<id>-caller.wav.part` -> `<stamp>-<id>`."""
    base = name.split(".", 1)[0]
    return carry.stem_of(base + ".wav")


def _folders() -> list[pathlib.Path]:
    out = []
    for folder in (carry.recordings(), paths.RUN / "recordings"):
        out += [folder, folder / carry.ANSWERED]
    return [f for f in dict.fromkeys(out) if f.is_dir()]


def _stems(call_id: str) -> set[str]:
    """Every stem this call was written under: from its row, and from what is on disk."""
    row = calls.get(call_id) or {}
    stems = {carry.stem_of(n) for n in row.get("recordings") or []}
    for folder in [carry.legs()] + _folders():
        if folder.is_dir():
            stems |= {_stem(f.name) for f in folder.iterdir()
                      if not f.name.startswith(".") and carry.call_id_of(_stem(f.name)) == call_id}
    # BY THE CALL ID INSIDE THE NAME: `<stamp>-<id>`, or AgentDuet Team's `…_<id>` (carry.kept_stem).
    return {s for s in stems if carry.call_id_of(s) == call_id}




def delete_call(call_id: str) -> dict:
    """Delete one call. {"ok": bool, "message": str, "files": n}."""
    if not CALL_ID.match(call_id or ""):
        return {"ok": False, "message": "No such call.", "files": 0}
    row = calls.get(call_id)
    stems = _stems(call_id)
    if row is None and not stems:
        return {"ok": False, "message": "No such call.", "files": 0}
    # A CALL STILL BEING RECORDED is not deleted: its legs are open, and would come back.
    if any(f.name.endswith(".part") for s in stems for f in merge.leg_files(s)):
        return {"ok": False, "message": "The call is still on.", "files": 0}
    # THE AI STORES FIRST, while the transcript is still there to say what to remove.
    n = 0
    for s in stems:
        n += merge.discard_legs(s, force=True)
        for folder in _folders():
            for f in folder.iterdir():
                if f.is_file() and _stem(f.name) == s:
                    try:
                        f.unlink()
                        n += 1
                    except OSError as exc:
                        logger.warning("delete %s: could not delete %s (%s)", call_id, f.name, exc)
    calls.forget(call_id)
    logger.info("call %s deleted (%d file(s))", call_id, n)
    return {"ok": True, "message": "Call deleted.", "files": n}

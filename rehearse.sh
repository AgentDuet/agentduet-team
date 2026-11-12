#!/usr/bin/env bash
# Reversibly park only Team's instance. Never modify another app's state.
set -euo pipefail
H="${AGENTDUET_HOME:-$HOME/.agentduet-team}"
BAK="$H.parked"
if [ -f "$H/run/secretary.pid" ] && kill -0 "$(cat "$H/run/secretary.pid")" 2>/dev/null; then
  echo "Quit AgentDuet Team before rehearsing setup"; exit 1
fi
case "${1:-}" in
  park)
    [ ! -e "$BAK" ] || { echo "Restore $BAK first"; exit 1; }
    [ -d "$H" ] || { echo "No instance to park"; exit 0; }
    mv "$H" "$BAK"
    echo "Parked $H at $BAK"
    ;;
  restore)
    [ -d "$BAK" ] || { echo "No parked instance"; exit 1; }
    if [ -e "$H" ]; then
      KEEP=$(mktemp -d "$H.rehearsal.XXXXXX")
      mv "$H" "$KEEP/instance"
      echo "Saved rehearsal data in $KEEP"
    fi
    mv "$BAK" "$H"
    echo "Restored $H"
    ;;
  *) echo "Usage: $0 park|restore"; exit 1 ;;
esac

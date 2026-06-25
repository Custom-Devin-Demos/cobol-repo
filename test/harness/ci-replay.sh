#!/bin/bash
# CI entrypoint for the CBSA characterization-test replay/diff harness.
#
# Runs `replay` mode over the committed fixtures/goldens and fails the build on
# ANY diff (conventions sec.7). Gated sensibly so it never breaks the existing
# Java/frontend build:
#   * if python3 is unavailable, it warns and exits 0 (harness needs Python);
#   * programs with no off-platform runner are SKIPPED, not failed (they are
#     ready for the z/OS zUnit runner -- see test/harness/RUNNER_DECISION.md).
#
# Invoked from build.sh. Run it directly too:  bash test/harness/ci-replay.sh
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ci-replay] python3 not found; skipping characterization replay." >&2
  exit 0
fi

echo "[ci-replay] running characterization replay over $REPO_ROOT/test ..."
python3 "$HERE/replay.py" replay
status=$?

if [ "$status" -ne 0 ]; then
  echo "[ci-replay] FAILED: observed behavior diverged from a committed golden." >&2
  echo "[ci-replay] If this change is intentional, regenerate goldens with:" >&2
  echo "             python3 test/harness/replay.py record --program <PROGRAM>" >&2
  echo "             and review the golden diff deliberately (conventions sec.7)." >&2
fi
exit "$status"

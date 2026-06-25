"""Standard nondeterminism-injection values.

These mirror ``doc/SAFETY_NET_CONVENTIONS.md`` section 3 exactly. A fixture may
override any of them via its ``injections`` block; ``resolve()`` merges a
fixture's overrides on top of these defaults.
"""

from __future__ import annotations

from typing import Any, Dict

# Conventions sec.3 -- the shared fixed values every test neutralizes against.
STANDARD_INJECTIONS: Dict[str, Any] = {
    # Clock for CURRENT-DATE / ASKTIME / FORMATTIME. abstime 0.
    "clock": "2020-01-01T00:00:00Z",
    "abstime": 0,
    # FUNCTION RANDOM(seed) / EIBTASKN-seeded logic.
    "random_seed": 1,
    "eibtaskn": "0000001",
    # EXEC CICS DELAY is a no-op (zero wait) under the harness.
    "delay_is_noop": True,
    # Credit-agency stub (CRDTAGY1-5).
    "credit_score": 500,
    "credit_success": "Y",
    # Region identifier.
    "applid": "CICSTEST",
}


def resolve(fixture: Dict[str, Any]) -> Dict[str, Any]:
    """Return the effective injection values for one fixture.

    Standard values from conventions sec.3, with the fixture's ``injections``
    block layered on top.
    """
    merged = dict(STANDARD_INJECTIONS)
    overrides = fixture.get("injections") or {}
    if not isinstance(overrides, dict):
        raise ValueError("fixture 'injections' must be an object")
    merged.update(overrides)
    return merged

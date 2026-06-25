"""The ``invoke_program(program, fixture)`` seam and runner registry.

This is the single point the chosen runner technology plugs into. The replay/diff
engine is entirely runner-agnostic: it only ever calls ``invoke_program`` and
diffs the returned ``commarea_out`` / ``datastore_after`` against the golden.

A runner is any object with::

    supports(program: str) -> bool
    invoke(program: str, fixture: dict, injections: dict, repo_root: str) -> dict
        # returns {"commarea_out": {...}, "datastore_after": {...}}

Two outcomes are normal:

* ``InvokeResult(status="ran", ...)``        -- the program executed; diff it.
* ``InvokeResult(status="unsupported", ...)`` -- no available runner can execute
  this program off-platform yet (heavy EXEC CICS/SQL). The case is SKIPPED, not
  failed; it is ready for the z/OS zUnit runner (see RUNNER_DECISION.md).

Anything genuinely broken (a runner that claims support but blows up) raises and
is reported as an ERROR (which fails the build).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol

from . import injection


@dataclass
class InvokeResult:
    status: str  # "ran" | "unsupported"
    commarea_out: Optional[Dict[str, Any]] = None
    datastore_after: Optional[Dict[str, Any]] = None
    reason: Optional[str] = None
    runner: Optional[str] = None

    def as_golden_body(self) -> Dict[str, Any]:
        return {
            "commarea_out": self.commarea_out or {},
            "datastore_after": self.datastore_after or {},
        }


class Runner(Protocol):
    name: str

    def supports(self, program: str, repo_root: str) -> bool: ...

    def invoke(
        self, program: str, fixture: Dict[str, Any], inj: Dict[str, Any], repo_root: str
    ) -> Dict[str, Any]: ...


@dataclass
class Registry:
    runners: List[Runner] = field(default_factory=list)

    def register(self, runner: Runner) -> None:
        self.runners.append(runner)

    def runner_for(self, program: str, repo_root: str) -> Optional[Runner]:
        for r in self.runners:
            if r.supports(program, repo_root):
                return r
        return None


def default_registry(repo_root: str) -> Registry:
    """Build the registry of runners available in this environment.

    Today: the off-platform GnuCOBOL runner for stateless programs. The z/OS
    zUnit runner is added here once it is published (it would ``supports()``
    every program when run on-platform).
    """
    reg = Registry()
    # Imported lazily so the engine still loads where GnuCOBOL is absent.
    try:
        from .gnucobol_runner import GnuCobolRunner

        reg.register(GnuCobolRunner())
    except Exception:  # pragma: no cover - defensive only
        pass
    return reg


def invoke_program(
    registry: Registry,
    program: str,
    fixture: Dict[str, Any],
    repo_root: str,
) -> InvokeResult:
    """The seam. Resolve injections, find a runner, execute (or report unsupported)."""
    inj = injection.resolve(fixture)
    runner = registry.runner_for(program, repo_root)
    if runner is None:
        return InvokeResult(
            status="unsupported",
            reason=(
                "no off-platform runner can execute this program yet "
                "(heavy EXEC CICS/EXEC SQL); wire to z/OS zUnit runner"
            ),
        )
    out = runner.invoke(program, fixture, inj, repo_root)
    return InvokeResult(
        status="ran",
        commarea_out=out.get("commarea_out", {}),
        datastore_after=out.get("datastore_after", {}),
        runner=getattr(runner, "name", None),
    )

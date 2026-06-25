"""CBSA characterization-test replay/diff harness.

This package implements the shared, runner-agnostic replay/diff engine described
in ``doc/SAFETY_NET_CONVENTIONS.md`` and ``test/harness/RUNNER_DECISION.md``.

The engine is deliberately split from the *runner*:

* ``suite``      -- discover fixtures, pair them with goldens, parse program/case.
* ``normalize``  -- normalize golden-shaped objects and produce readable diffs.
* ``injection``  -- the standard fixed nondeterminism-injection values (conventions sec.3).
* ``runner``     -- the ``invoke_program(program, fixture)`` seam + a runner registry.
* ``gnucobol_runner`` -- a concrete off-platform runner that actually executes the
  stateless utility programs with GnuCOBOL (proves the off-platform path is real).

A program that cannot be executed off-platform yet (heavy EXEC CICS / EXEC SQL)
is reported by the seam as ``unsupported`` so the build is not failed for it; it is
ready to be wired to the z/OS zUnit runner (see RUNNER_DECISION.md).
"""

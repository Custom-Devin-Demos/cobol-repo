"""Normalization + readable per-field diffing of golden-shaped objects.

The golden shape (conventions sec.5) is::

    {
      "program": "...", "case": "...",
      "commarea_out": { <field>: <string>, ... },
      "datastore_after": { <STORE>: [ { <col>: <string>, ... }, ... ], ... },
      "notes": "..."
    }

Authors need not sort fields -- ``normalize`` canonicalizes ordering so a diff
reflects only genuine value/shape changes. ``notes`` is documentation, not
behavior, so it is excluded from comparison.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

# Keys that describe behavior and are therefore compared.
COMPARED_KEYS = ("commarea_out", "datastore_after")


def normalize(golden: Dict[str, Any]) -> Dict[str, Any]:
    """Return the behavior-bearing, canonically-ordered subset of a golden."""
    norm: Dict[str, Any] = {}
    for key in COMPARED_KEYS:
        if key in golden and golden[key] is not None:
            norm[key] = _canon(golden[key])
    return norm


def _canon(value: Any) -> Any:
    if isinstance(value, dict):
        # COBOL data names are case-insensitive, but a copybook may spell a field
        # in mixed case (e.g. ``company-name``) while goldens use upper case
        # (``COMPANY-NAME``). Fold keys to upper case so the diff reflects only
        # genuine value/shape changes, not field-name casing.
        return {k.upper(): _canon(value[k]) for k in sorted(value, key=str.upper)}
    if isinstance(value, list):
        # Datastore rows: order is significant for some stores but the harness
        # cannot know intent, so list order is preserved (record order from the
        # runner). Each row is canonicalized internally.
        return [_canon(v) for v in value]
    return value


def _flatten(value: Any, prefix: str = "") -> Dict[str, Any]:
    """Flatten a nested object into dotted-path -> scalar pairs for diffing."""
    out: Dict[str, Any] = {}
    if isinstance(value, dict):
        for k in value:
            out.update(_flatten(value[k], f"{prefix}.{k}" if prefix else k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out.update(_flatten(v, f"{prefix}[{i}]"))
    else:
        out[prefix] = value
    return out


def diff(expected: Dict[str, Any], actual: Dict[str, Any]) -> List[str]:
    """Return a list of human-readable per-field diff lines.

    Empty list means the normalized objects are identical.
    """
    exp = _flatten(normalize(expected))
    act = _flatten(normalize(actual))
    lines: List[str] = []
    for path in sorted(set(exp) | set(act)):
        in_exp = path in exp
        in_act = path in act
        if in_exp and not in_act:
            lines.append(f"  - {path}: expected {exp[path]!r}, missing from actual")
        elif in_act and not in_exp:
            lines.append(f"  + {path}: unexpected {act[path]!r} in actual")
        elif exp[path] != act[path]:
            lines.append(
                f"  ~ {path}: expected {exp[path]!r}, actual {act[path]!r}"
            )
    return lines


def equal(expected: Dict[str, Any], actual: Dict[str, Any]) -> bool:
    return not diff(expected, actual)

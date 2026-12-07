#!/usr/bin/python3
"""
Startup Self-Check
==================

Run once when the server starts, before it serves anything, so that the first
tool call can say what is wrong instead of failing with an unrelated error.
In the first hardware session, even ``ping`` failed, and nothing said why.

The check is passive: it imports pytribeam and AutoScript and, if a
microscope host is configured, connects and reads the vacuum state and the
active view. It never switches the view or probes detectors, because it runs
every time the server starts, possibly while someone is using the microscope.
It never fails startup: the result is logged and reported by ``ping`` and
``get_server_info``.
"""

from __future__ import annotations

import datetime
import logging
from typing import Any, Callable, Dict, List

log = logging.getLogger("pytribeam.mcp.self_check")

# Set by run(); read by the diagnostics tools. None until the check has run.
RESULT: Dict[str, Any] = {}


def _import_pytribeam() -> str:
    from pytribeam import types  # noqa: F401  (imports AutoScript too)

    return "pytribeam and AutoScript import"


def _connect_and_read(connection) -> str:
    from pytribeam.mcp.capabilities.diagnostics import _probe

    with connection.use() as microscope:
        probe = _probe(microscope)
    return (
        f"connected; vacuum {probe['vacuum']}, active view {probe['active_view']} "
        f"({probe['active_device']})"
    )


# Exposed for tests: steps can be replaced without touching run().
STEPS: Dict[str, Callable] = {
    "import": _import_pytribeam,
    "microscope": _connect_and_read,
}


def run(config, connection) -> Dict[str, Any]:
    """Run each check, record the outcome in :data:`RESULT`, and return it."""
    checks: List[Dict[str, Any]] = []
    steps: List[tuple] = [("import", STEPS["import"])]
    if config.microscope_host:
        steps.append(("microscope", lambda: STEPS["microscope"](connection)))

    for name, step in steps:
        try:
            checks.append({"check": name, "ok": True, "detail": step()})
        except Exception as exc:  # record everything; never fail startup
            checks.append(
                {"check": name, "ok": False, "detail": f"{type(exc).__name__}: {exc}"}
            )
            if name == "import":
                break  # nothing else can work without pytribeam

    if not config.microscope_host:
        checks.append(
            {
                "check": "microscope",
                "ok": None,
                "detail": "skipped: no microscope host is set",
            }
        )

    RESULT.clear()
    RESULT.update(
        {
            "ok": all(c["ok"] is not False for c in checks),
            "ran_at": datetime.datetime.now()
            .astimezone()
            .isoformat(timespec="seconds"),
            "checks": checks,
        }
    )
    for c in checks:
        level = logging.INFO if c["ok"] is not False else logging.WARNING
        log.log(level, "self-check %s: %s", c["check"], c["detail"])
    return dict(RESULT)


def report() -> Dict[str, Any]:
    """The last result, for tools to return; says so if the check never ran."""
    if not RESULT:
        return {
            "ok": None,
            "checks": [],
            "note": "self-check has not run in this process",
        }
    return dict(RESULT)

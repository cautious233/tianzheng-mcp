"""Restricted, non-interactive command adapter for parking operations."""
from .acad_conn import _active_document
from .axis_grid import parse_point

ALLOWED = {"TParkingSpace"}


def resolve_command(candidates):
    from t20_openings import evaluate
    doc = _active_document()
    for cmd in candidates:
        if cmd in ALLOWED and evaluate(doc, f'(if (getcname "{cmd}") "YES" "NO")') == "YES":
            return {"ok": True, "command": cmd}
    return {"ok": False, "error": "No registered non-interactive command found."}


def run_command(command, inputs, verify_type, **_):
    from t20_openings import evaluate
    from t20_structure import pos
    if not resolve_command([command])["ok"]:
        raise ValueError(f"{command} unavailable; no GUI or CAD fallback.")
    doc = _active_document()
    args = " ".join('"_non" ' + pos(*parse_point(p)) if p else '""' for p in inputs)
    def count():
        kind = f'(0 . "{verify_type}")' if verify_type else ''
        return int(evaluate(doc, f"""((lambda (/ s) (setq s (ssget "_X" '({kind} (410 . "Model"))))
            (if s (sslength s) 0)))"""))
    before = count()
    resp = evaluate(doc, f"""((lambda (/ r) (setq r (vl-catch-all-apply 'command-s
        (list "{command}" {args}))) (if (vl-catch-all-error-p r) "FAILED" "DONE")))""")
    delta = count()-before
    return {"success":resp == "DONE" and delta > 0, "command_result":resp,
            "verified_type":verify_type or "model_space_total", "delta":delta}

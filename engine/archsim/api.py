"""JSON in, JSON out. The browser worker and the FastAPI server both call these."""

from __future__ import annotations

import json

from . import compare as comparison
from .cost import estimate
from .model import DesignError, parse
from .network import validate
from .security import assess
from .terraform import generate


def analyze(raw: dict) -> dict:
    design = parse(raw)
    return {"cost": estimate(design), "network": validate(design), "security": assess(design)}


def compare(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise DesignError("Send two designs as a and b")
    return comparison.compare(parse(raw.get("a")), parse(raw.get("b")))


def terraform(raw: dict) -> dict:
    return {"files": generate(parse(raw))}


OPERATIONS = {"analyze": analyze, "compare": compare, "terraform": terraform}


def call(operation: str, payload: str) -> str:
    """Entry point for the browser: never raises for a bad design."""
    try:
        return json.dumps({"ok": True, "result": OPERATIONS[operation](json.loads(payload))})
    except DesignError as error:
        return json.dumps({"ok": False, "error": str(error)})

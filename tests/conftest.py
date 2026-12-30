import json
from copy import deepcopy

import pytest

from archsim.model import DATA, parse

TEMPLATES = {t["id"]: t["design"] for t in json.loads((DATA / "templates.json").read_text())}


@pytest.fixture
def raw():
    """Load a template as a fresh dict: raw("three-tier")."""
    return lambda name: deepcopy(TEMPLATES[name])


@pytest.fixture
def edit():
    """Change settings of one resource and parse: edit(design, "alb", https=False)."""
    def apply(design, node_id, **config):
        next(n for n in design["nodes"] if n["id"] == node_id)["config"].update(config)
        return parse(design)
    return apply

"""Local API around the engine. Adds the one thing a browser cannot do: run `terraform validate`."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from threading import Lock
from typing import Annotated

from fastapi import Body, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from archsim import api
from archsim.model import PRICING, DesignError

DIST = Path(__file__).resolve().parents[1] / "web/dist"
HOSTS = os.environ.get("ARCHSIM_HOSTS", "localhost,127.0.0.1").split(",")
MAX_BODY = 1_000_000

app = FastAPI(title="AWS Architecture Simulator", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)
terraform_lock = Lock()  # each run loads a large provider, so do them one at a time

Payload = Annotated[dict, Body()]


@app.exception_handler(DesignError)
def bad_design(_: Request, error: DesignError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=422)


@app.middleware("http")
async def limit_body(request: Request, call_next):
    length = request.headers.get("content-length")
    if request.method == "POST" and (not length or not length.isdigit() or int(length) > MAX_BODY):
        return JSONResponse({"detail": "The design is too large"}, status_code=413)
    return await call_next(request)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "terraform": shutil.which("terraform") is not None}


@app.get("/api/pricing")
def pricing() -> dict:
    return PRICING


@app.post("/api/analyze")
def analyze(design: Payload) -> dict:
    return api.analyze(design)


@app.post("/api/compare")
def compare(designs: Payload) -> dict:
    return api.compare(designs)


@app.post("/api/terraform")
def terraform(design: Payload) -> dict:
    return api.terraform(design)


@app.post("/api/terraform/validate")
def validate(design: Payload) -> dict:
    """Run fmt, init and validate on the generated files. Never plan or apply."""
    files = api.terraform(design)["files"]
    if not shutil.which("terraform"):
        return {"available": False, "valid": False, "messages": ["Terraform is not installed."]}
    with terraform_lock, tempfile.TemporaryDirectory(prefix="archsim-") as folder:
        return run_terraform(files, Path(folder))


def run_terraform(files: dict[str, str], folder: Path) -> dict:
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    env = {**os.environ, "TF_IN_AUTOMATION": "1", "CHECKPOINT_DISABLE": "1"}

    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["terraform", *args], cwd=folder, env=env, capture_output=True,
                              text=True, timeout=300, check=False)

    def result(valid: bool, messages: list[str]) -> dict:
        return {"available": True, "valid": valid, "messages": messages}

    try:
        formatted = run("fmt", "-check", "-recursive")
        if formatted.returncode:
            return result(False, [f"Not formatted or not valid HCL: {formatted.stdout}{formatted.stderr}"])
        init = run("init", "-backend=false", "-input=false", "-no-color")
        if init.returncode:
            return result(False, [init.stderr.strip() or "terraform init failed"])
        report = json.loads(run("validate", "-json").stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        return result(False, ["Terraform did not finish. Try again."])
    messages = [f"{d['summary']}: {d.get('detail', '')}" for d in report["diagnostics"]]
    return result(report["valid"], messages)


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    page = DIST / "index.html"
    if not page.exists():
        return "<p>Build the interface first: <code>cd web && npm install && npm run build</code></p>"
    # Tells the page to use this API instead of running the engine in the browser.
    return page.read_text(encoding="utf-8").replace(
        '<meta name="archsim-api" content="" />', '<meta name="archsim-api" content="/api" />')


if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST), name="site")

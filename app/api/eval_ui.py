from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request
from fastapi.responses import FileResponse, JSONResponse

from app.api.proxy import process
from eval.generate_dataset import KINDS, SEED, Generator

router = APIRouter()
ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "app/ui"


@router.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse(UI / "index.html")


@router.get("/demo/config")
def config(request: Request) -> dict:
    cfg = request.app.state.cfg
    g = Generator(SEED)
    return {
        "model": cfg.allowed_model,
        "mock": cfg.upstream_url is None,
        "samples": [
            g.positive("mixed", list(KINDS), 2).text,
            g.positive("noisy", ["PHONE", "AADHAAR", "PAN"], 3).text,
            g.negative(4).text,
        ],
    }


@router.post("/demo/run")
def preview(request: Request, body: Annotated[Any, Body()]) -> JSONResponse:
    return process(request, body, demo=True)


@router.get("/v1/eval/latest")
def scorecard() -> FileResponse:
    return FileResponse(ROOT / "eval/results/latest.json", media_type="application/json")

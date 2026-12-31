"""What the app's half (../desktop/plugin.js) reads: the page, and a day's card."""

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from plugins.plugin_storage import plugin_data_dir

router = APIRouter()
PAGE = Path(__file__).parent.parent / "page.html"


@router.get("/page")
def page():
    return {"html": PAGE.read_text(encoding="utf-8")}


@router.get("/day/{day}")
def card(day: str):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise HTTPException(400, "day must be YYYY-MM-DD")
    file = plugin_data_dir("day-review") / f"{day}.json"
    if not file.exists():
        raise HTTPException(404, "no card for this day")
    return Response(file.read_bytes(), media_type="application/json")

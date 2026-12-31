"""The evening location review as one card in the chat.

The tool reads the day from dawarich-ops, fills page.html and writes it in the chat's own folder,
where every Hermes app can show it with ::preview. What the card says is kept in the plugin's data
folder, for the next call.
"""

import base64
import io
import json
import re
import time
from pathlib import Path

from PIL import Image, ImageOps
from plugins.plugin_storage import plugin_data_dir

NAME = "day-review"
MAX_QUESTIONS = 3
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")

SCHEMA = {
    "name": "day_review",
    "description": (
        "Build or refresh the location review card of one day. It reads the day itself: do not call "
        "day_plan or copy routes. Call it first with only the day to see the stops, rides and questions, "
        "then again with your answers, guesses and question wording until at most 3 questions are left. "
        "Skipping a stop joins the rides around it and changes their keys. Then show the card: copy "
        "the lines of `card` as they are into your message. It saves nothing in Dawarich."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "day": {"type": "string", "description": "YYYY-MM-DD"},
            "place": {"type": "string", "description": "City shown in the title"},
            "shift_minutes": {
                "type": "integer",
                "description": "Minutes from the tools' clock (New York) to the person's clock that day, e.g. -120",
            },
            "answers": {
                "type": "object",
                "description": "What you are sure of or guess, by key, as day_plan takes it: "
                '{"stop 14:35": "skip", "leg 12:48": "walk then bus at 12:56"}',
            },
            "guesses": {
                "type": "object",
                "description": 'Keys you guessed, each with a short reason or "": {"leg 12:48": ""}',
                "additionalProperties": {"type": "string"},
            },
            "questions": {
                "type": "object",
                "description": "Wording for the open questions, by key. options: 2-4 names, or "
                '{"label", "say"} with say a place id. photos: up to 3 ids from day_photos, only for a '
                "stop that has no name otherwise.",
                "additionalProperties": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "options": {"type": "array"},
                        "photos": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
                    },
                },
            },
            "saved": {"type": "boolean", "description": "Show a day that is already saved, without questions"},
        },
        "required": ["day"],
    },
}


def card_file(day):
    if not DAY.fullmatch(day):
        raise ValueError("day must be YYYY-MM-DD")
    return plugin_data_dir(NAME) / f"{day}.json"


def shrink(path):
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((800, 800))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


def fill(day_map, review):
    page = (Path(__file__).parent / "page.html").read_text()
    for slot, value in (("MAP_JSON", day_map), ("REVIEW_JSON", review)):
        page = page.replace(slot, json.dumps(value, ensure_ascii=False).replace("<", "\\u003c"), 1)
    return page


class DayReview:
    def __init__(self, ctx):
        self.ctx = ctx

    def ops(self, tool, **args):
        reply = self.ctx.call_mcp("tools", f"dawarich-ops_{tool}", args, timeout=120)
        if not reply["ok"]:
            raise RuntimeError(f"{tool}: {reply['error']}")
        return str(reply["result"])

    def photos(self, ids):
        text = self.ops("photo_show", ids=ids)
        found = re.findall(r"MEDIA:(\S+)", text)
        if not found:
            raise RuntimeError(f"photo_show gave no picture: {text[:300]}")
        return [shrink(path) for path in found]

    def build(self, args):
        day = str(args.get("day", ""))
        file = card_file(day)
        old = json.loads(file.read_text()) if file.exists() else {}
        done = bool(args.get("saved"))
        plan = self.ops("day_plan", day=day, **({"answers": args["answers"]} if args.get("answers") else {}))
        line = re.search(r"^MAP (\{.*\})$", plan, re.M)
        if not line:
            raise RuntimeError(f"day_plan gave no MAP line: {plan[:500]}")
        day_map = json.loads(line[1])

        keys = {s["key"] for s in day_map["stays"] if s.get("key")} | {l["key"] for l in day_map.get("legs", [])}
        numbers = {q["q"] for q in day_map["questions"]}
        rows = day_map["stays"] + day_map.get("legs", [])
        asked = [r["key"] for r in rows if r.get("q") in numbers]
        guesses, questions, notes = args.get("guesses"), args.get("questions") or {}, []
        if guesses is None:
            about = {} if done else old.get("about", {})
        else:
            about = {key: {"guess": True, "note": why} for key, why in guesses.items()}
        ask = {}
        for key, q in {} if done else questions.items():
            if key not in asked:
                notes.append(f"{key} is not an open question")
                continue
            ask[key] = {k: q[k] for k in ("text", "options") if q.get(k)}
            if q.get("photos"):
                ask[key]["photos"] = self.photos(q["photos"])
        notes += [f"{key} is not in the day" for key in about if key not in keys]
        if not done and len(asked) > MAX_QUESTIONS:
            notes.append(f"{len(asked)} questions are open, settle all but the {MAX_QUESTIONS} longest stops")

        review = {
            "shift": args.get("shift_minutes", old.get("shift", 0)),
            "place": args.get("place", old.get("place", "")),
            "about": about,
            "ask": ask,
            "saved": "saved ✓" if done else "",
        }
        # A new name each time: write_file refuses to replace a file the chat has not read.
        name = f"location-review-{day}-{time.strftime('%H%M%S')}.html"
        written = self.ctx.call_tool("write_file", {"path": name, "content": fill(day_map, review)})
        if isinstance(written, dict) and written.get("error"):
            raise RuntimeError(f"write_file: {written['error']}")
        file.write_text(json.dumps(review, ensure_ascii=False))
        maps = "https://www.google.com/maps/search/?api=1&query="
        links = " · ".join(f"[{n}]({maps}{s['lat']},{s['lon']})" for n, s in enumerate(day_map["stays"], 1))
        return {
            "card": f'::preview{{file="{name}"}}\n\nGoogle Maps: {links}',
            "open_questions": [] if done else asked,
            "keys": sorted(keys),
            "notes": notes,
            "plan": plan[: line.start()].partition("SPEC ")[0].strip(),
        }

    def handle(self, args, **_):
        try:
            return json.dumps(self.build(args), ensure_ascii=False)
        except Exception as exc:  # the contract: report, never raise
            return json.dumps({"error": str(exc) or type(exc).__name__})


def register(ctx):
    ctx.register_tool("day_review", "file", SCHEMA, DayReview(ctx).handle, emoji="🗺️")

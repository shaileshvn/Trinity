"""What the dashboard in Trinity's window asks for: reports and connected apps.

Every route has the same guard as the rest of Trinity's own (this window only), and the
ones about accounts work on this PC only, never from the phone.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from trinity.server import (
    assistant_tools,
    connections,
    creator,
    creator_brief,
    ideas,
    research,
)
from trinity.server.own_browser import NeedsUser
from trinity.server.trinity_brain import _check, _local_only

router = APIRouter()


def _tried(do: Any) -> Any:
    try:
        return do()
    except (ValueError, NeedsUser) as why:
        raise HTTPException(status_code=400, detail=str(why)) from why


class _Ask(BaseModel):
    kind: str
    topic: str = Field("", max_length=500)
    channel: str = Field("", max_length=300)
    site: str = Field("", max_length=60)
    count: int = Field(10, ge=1, le=30)
    script_of: int | None = Field(None, ge=1, le=30)
    when: str = Field("", max_length=10)
    language: str = Field("", max_length=40)
    # a script from a video in a report that is there already
    report: str = Field("", max_length=12)


@router.get("/v1/trinity/reports")
def list_reports(request: Request) -> list[dict[str, Any]]:
    _check(request)
    return research.reports()


@router.get("/v1/trinity/reports/{ident}")
def one_report(ident: str, request: Request) -> dict[str, Any]:
    _check(request)
    report = research.read(ident)
    if report is None:
        raise HTTPException(status_code=404, detail="That report is gone")
    research.seen(ident)
    return report


@router.post("/v1/trinity/reports")
def new_report(req: _Ask, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    ask = req.model_dump(exclude={"kind", "report"})
    if req.report:
        old = research.read(req.report)
        videos = (old or {}).get("videos") or []
        if not req.script_of or req.script_of > len(videos):
            raise HTTPException(
                status_code=400, detail="That video isn't in the report"
            )
        ask["video"] = videos[req.script_of - 1]
    return _tried(lambda: research.start(req.kind, **ask))


@router.post("/v1/trinity/reports/{ident}/{what}")
def report_action(ident: str, what: str, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    if what == "again":
        return _tried(lambda: research.again(ident))
    if what == "stop":
        research.stop(ident)
        return {"ok": True}
    if what == "remove":
        return {"ok": _tried(lambda: research.remove(ident))}
    raise HTTPException(status_code=404, detail="Unknown action")


# -- the creator desk: the user's own channels, uploads and goals ----------------------


class _Channel(BaseModel):
    who: str = Field(..., min_length=1, max_length=200)
    kind: str = Field("", pattern="^(|youtube|instagram)$")


class _Goal(BaseModel):
    channel: str = Field("", max_length=200)
    metric: str = Field(..., max_length=20)
    target: float = Field(..., ge=1, le=1e12)
    by: str = Field("", max_length=10)


@router.get("/v1/trinity/creator")
def creator_view(request: Request, fresh: bool = False) -> dict[str, Any]:
    _check(request)
    view = creator.overview(fresh=fresh)
    slim = [{**c, "uploads": c["uploads"][:15]} for c in view["channels"]]
    return {**view, "channels": slim, "brief": creator_brief.status()}


class _Brief(BaseModel):
    on: bool | None = None
    at: str | None = Field(None, max_length=8)
    alerts: bool | None = None
    sunday: bool | None = None
    sunday_at: str | None = Field(None, max_length=8)


@router.post("/v1/trinity/creator/brief")
def creator_brief_set(req: _Brief, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    _tried(lambda: creator_brief.change(**req.model_dump(exclude_none=True)))
    return creator_brief.status()


@router.post("/v1/trinity/creator/brief/now")
def creator_brief_now(request: Request) -> dict[str, Any]:
    """Today's brief, said aloud and shown."""
    _check(request, json_body=True)
    if not creator.channels():
        raise HTTPException(status_code=400, detail="Add your channel first.")
    text = _tried(lambda: creator_brief.brief(creator_brief._hindi()))
    if text:
        assistant_tools.push_event("brief", text)
    return {"text": text}


@router.post("/v1/trinity/creator/channels")
def creator_add(req: _Channel, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    fig = _tried(lambda: creator.add(req.who, req.kind))
    return {"ok": True, "name": fig["name"]}


@router.post("/v1/trinity/creator/channels/{ident}/remove")
def creator_remove(ident: str, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    return {"ok": bool(creator.remove(ident))}


@router.post("/v1/trinity/creator/goals")
def creator_goal(req: _Goal, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    return _tried(lambda: creator.add_goal(req.channel, req.metric, req.target, req.by))


@router.post("/v1/trinity/creator/goals/{ident}/remove")
def creator_goal_remove(ident: str, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    return {"ok": creator.remove_goal(ident)}


@router.post("/v1/trinity/creator/report")
def creator_report(request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    if not creator.channels():
        raise HTTPException(status_code=400, detail="Add your channel first.")
    return _tried(lambda: research.start("creator"))


# -- the idea bank and the content calendar ----------------------------------------------


class _Idea(BaseModel):
    text: str = Field(..., min_length=1, max_length=300)
    channel: str = Field("", max_length=120)
    day: str = Field("", max_length=10)


class _IdeaChange(BaseModel):
    text: str | None = Field(None, min_length=1, max_length=300)
    channel: str | None = Field(None, max_length=120)
    day: str | None = Field(None, max_length=10)
    done: bool | None = None


def _idea_view() -> dict[str, Any]:
    return {
        "ideas": ideas.everything(),
        "today": date.today().isoformat(),
        "channels": [
            {"id": c["id"], "name": c["name"], "kind": creator.kind_of(c)}
            for c in creator.channels()
        ],
    }


@router.get("/v1/trinity/ideas")
def idea_list(request: Request) -> dict[str, Any]:
    _check(request)
    return _idea_view()


@router.post("/v1/trinity/ideas")
def idea_add(req: _Idea, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    _tried(lambda: ideas.add(req.text, req.channel, req.day))
    return _idea_view()


@router.post("/v1/trinity/ideas/{ident}")
def idea_change(ident: str, req: _IdeaChange, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    _tried(lambda: ideas.change(ident, **req.model_dump(exclude_none=True)))
    return _idea_view()


@router.post("/v1/trinity/ideas/{ident}/remove")
def idea_remove(ident: str, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    if not ideas.remove(ident):
        raise HTTPException(
            status_code=404, detail="That idea is no longer in your bank."
        )
    return _idea_view()


@router.get("/v1/trinity/connections")
def list_connections(request: Request) -> list[dict[str, Any]]:
    _check(request)
    _local_only(request)
    return connections.everything()


class _Site(BaseModel):
    name: str = Field("", max_length=60)
    url: str = Field(max_length=300)


@router.post("/v1/trinity/connections")
def add_connection(req: _Site, request: Request) -> dict[str, Any]:
    _check(request, json_body=True)
    _local_only(request)
    return _tried(lambda: connections.add_site(req.name, req.url))


class _Keys(BaseModel):
    values: dict[str, str] = Field(default_factory=dict)


@router.post("/v1/trinity/connections/{ident}/{what}")
def connection_action(
    ident: str, what: str, req: _Keys, request: Request
) -> dict[str, Any]:
    _check(request, json_body=True)
    _local_only(request)
    from trinity import owner_lock

    if owner_lock.locked() and not owner_lock.allowed("self_dev"):
        raise HTTPException(status_code=403, detail="Owner lock is on")
    if what == "connect":
        note = _tried(lambda: connections.connect(ident))
    elif what == "check":
        note = _tried(lambda: connections.check(ident))
    elif what == "keys":
        note = _tried(lambda: connections.set_keys(ident, req.values))
    elif what == "disconnect":
        connections.disconnect(ident)
        note = ""
    else:
        raise HTTPException(status_code=404, detail="Unknown action")
    return {"note": note, "apps": connections.everything()}


@router.get("/v1/trinity/local-ai")
def local_ai(request: Request) -> dict[str, Any]:
    """Can this PC run an AI of its own? Ollama does that, if it is here."""
    _check(request)
    import os
    import shutil
    from pathlib import Path

    import httpx
    import psutil

    try:
        running = httpx.get("http://127.0.0.1:11434/api/tags", timeout=1).is_success
    except httpx.HTTPError:
        running = False
    exe = Path(os.environ.get("LOCALAPPDATA", ""), "Programs/Ollama/ollama.exe")
    return {
        "running": running,
        "installed": running or bool(shutil.which("ollama")) or exe.exists(),
        "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
    }

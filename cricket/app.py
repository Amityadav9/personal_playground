"""Cricket Live: FastAPI backend serving live Cricbuzz data and the web page."""

import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import cricbuzz
import game
from pydantic import BaseModel

app = FastAPI(title="Cricket Live")
STATIC = Path(__file__).parent / "static"


@app.get("/api/matches")
def matches():
    try:
        return cricbuzz.list_matches()
    except Exception as e:
        raise HTTPException(502, f"Cricbuzz unavailable: {e}")


@app.get("/api/match/{match_id}")
def match(match_id: int):
    try:
        return cricbuzz.match_detail(match_id)
    except Exception as e:
        raise HTTPException(502, f"Cricbuzz unavailable: {e}")


@app.get("/api/schedule")
def schedule(kind: str = "international"):
    try:
        return cricbuzz.schedule(kind)
    except Exception as e:
        raise HTTPException(502, f"Cricbuzz unavailable: {e}")


@app.get("/api/players/search")
def search(q: str):
    try:
        return cricbuzz.search_players(q)
    except Exception as e:
        raise HTTPException(502, f"Player list unavailable: {e}")


@app.get("/api/player/{player_id}/profile")
def profile(player_id: int):
    try:
        p = cricbuzz.player_profile(player_id)
    except Exception as e:
        raise HTTPException(502, f"Cricbuzz unavailable: {e}")
    for row in p["recentBatting"]:
        row["pts"] = game.estimate_batting(row["fig"])
    for row in p["recentBowling"]:
        row["pts"] = game.estimate_bowling(row["fig"])
    return p


@app.on_event("startup")
def warm_index():
    threading.Thread(target=cricbuzz.player_index, daemon=True).start()


@app.get("/api/match/{match_id}/squad")
def squad(match_id: int):
    try:
        teams = cricbuzz.squads(match_id)
        cricbuzz.add_to_index([{"id": p["id"], "name": p["name"], "team": t["team"]}
                               for t in teams for p in t["players"]])
        return teams
    except Exception as e:
        raise HTTPException(502, f"Cricbuzz unavailable: {e}")


@app.get("/api/player/{player_id}")
def player(player_id: int):
    try:
        p = cricbuzz.player(player_id)
    except Exception as e:
        raise HTTPException(502, f"Cricbuzz unavailable: {e}")
    for row in p["recentBatting"]:
        row["pts"] = game.estimate_batting(row["fig"])
    for row in p["recentBowling"]:
        row["pts"] = game.estimate_bowling(row["fig"])
    return p


@app.get("/api/game/{match_id}")
def game_state(match_id: int):
    g = game.load(match_id)
    try:
        innings = cricbuzz.match_detail(match_id)["innings"]
    except Exception:
        innings = []
    return {
        "rules": game.RULES,
        "participants": g["participants"],
        "locked": g.get("locked", False),
        "draft": g.get("draft"),
        "turn": game.draft_turn(g["draft"]) if g.get("draft") else None,
        "leaderboard": game.leaderboard(g, innings),
    }


class Entry(BaseModel):
    name: str
    picks: list[int]
    captain: int
    names: dict[str, str] = {}


@app.put("/api/game/{match_id}/participant")
def save_entry(match_id: int, e: Entry):
    try:
        game.save_participant(match_id, e.name, e.picks, e.captain, e.names)
    except ValueError as err:
        raise HTTPException(400, str(err))
    return game_state(match_id)


@app.delete("/api/game/{match_id}/participant/{name}")
def delete_entry(match_id: int, name: str):
    try:
        game.delete_participant(match_id, name)
    except ValueError as err:
        raise HTTPException(400, str(err))
    return game_state(match_id)


class DraftStart(BaseModel):
    order: list[str]
    shuffle: bool = True


class DraftPick(BaseModel):
    name: str
    player_id: int
    player: str = ""


class DraftCaptain(BaseModel):
    name: str
    player_id: int


def _draft(match_id: int, fn, *args):
    try:
        fn(match_id, *args)
    except ValueError as err:
        raise HTTPException(400, str(err))
    return game_state(match_id)


@app.post("/api/game/{match_id}/draft/start")
def draft_start(match_id: int, b: DraftStart):
    return _draft(match_id, game.draft_start, b.order, b.shuffle)


@app.post("/api/game/{match_id}/draft/pick")
def draft_pick(match_id: int, b: DraftPick):
    return _draft(match_id, game.draft_pick, b.name, b.player_id, b.player)


@app.post("/api/game/{match_id}/draft/undo")
def draft_undo(match_id: int):
    return _draft(match_id, game.draft_undo)


@app.post("/api/game/{match_id}/draft/captain")
def draft_captain(match_id: int, b: DraftCaptain):
    return _draft(match_id, game.draft_captain, b.name, b.player_id)


class DraftSwap(BaseModel):
    name: str
    old_id: int
    new_id: int
    player: str = ""


@app.post("/api/game/{match_id}/draft/remove")
def draft_remove(match_id: int, b: DraftCaptain):
    return _draft(match_id, game.draft_remove, b.name, b.player_id)


@app.post("/api/game/{match_id}/draft/swap")
def draft_swap(match_id: int, b: DraftSwap):
    return _draft(match_id, game.draft_swap, b.name, b.old_id, b.new_id, b.player)


@app.post("/api/game/{match_id}/draft/cancel")
def draft_cancel(match_id: int):
    return _draft(match_id, game.draft_cancel)


class Lock(BaseModel):
    locked: bool


@app.put("/api/game/{match_id}/lock")
def lock(match_id: int, body: Lock):
    game.set_locked(match_id, body.locked)
    return game_state(match_id)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")

"""Our friends' game: rules and automatic points from the live scorecard.

Every rule value lives in RULES so it can be changed in one place.
Points are counted per innings (matters only for Tests), then the
captain multiplier is applied to the player's total (incl. negatives).
"""

import json
import random
import re
import threading
from pathlib import Path

RULES = {
    "picks": 5,                      # players each participant chooses (any team)
    "run": 1,                        # points per run
    "run_multipliers": [(100, 3), (50, 2)],   # 50+ -> all runs x2, 100+ -> all runs x3
    "wicket": 20,                    # points per wicket
    "wicket_multipliers": [(5, 3), (3, 2)],   # 3+ wkts -> x2, 5+ -> x3
    "duck": -50,                     # batter out for 0
    "expensive_limit": 45,           # bowler conceding MORE than this...
    "expensive": -50,                # ...gets this
    "catch": 10,
    "stumping": 10,                  # keeper stumping
    "runout_direct": 10,             # direct-hit run out only (thrower/keeper relay = nothing)
    "maiden": 100,
    "captain_multiplier": 2,         # captain: everything x2, positive or negative
}


def _mult(value: int, table: list[tuple[int, int]]) -> int:
    for threshold, m in table:
        if value >= threshold:
            return m
    return 1


def _is_out(b: dict) -> bool:
    if b.get("wicketCode"):
        return True
    desc = (b.get("out") or "").strip().lower()
    return bool(desc) and desc not in ("not out", "batting") and not desc.startswith("retired")


def player_points(innings: list[dict], r: dict = RULES) -> dict[int, dict]:
    """Points per player id, with a readable breakdown, from parsed scorecard innings."""
    pts: dict[int, dict] = {}

    def entry(pid, name):
        e = pts.setdefault(pid, {"id": pid, "name": name, "points": 0, "items": []})
        if name and not e["name"]:
            e["name"] = name
        return e

    def add(pid, name, label, value):
        if not pid or not value:
            return
        e = entry(pid, name)
        e["points"] += value
        e["items"].append({"label": label, "points": value})

    names = {}
    for inn in innings:
        for b in inn["batters"]:
            names[b["id"]] = b["name"]
        for b in inn["bowlers"]:
            names[b["id"]] = b["name"]

    multi = len(innings) > 2  # Tests: label which innings
    for n, inn in enumerate(innings, 1):
        tag = f" (inns {n})" if multi else ""
        for b in inn["batters"]:
            runs = b.get("runs") or 0
            if runs:
                m = _mult(runs, r["run_multipliers"])
                label = f"{runs} runs" + (f" x{m}" if m > 1 else "") + tag
                add(b["id"], b["name"], label, runs * r["run"] * m)
            if runs == 0 and _is_out(b):
                add(b["id"], b["name"], "Out for 0" + tag, r["duck"])
            code = (b.get("wicketCode") or "").upper()
            if code == "CAUGHT" and b.get("fielderIds"):
                fid = b["fielderIds"][0]
                add(fid, names.get(fid, ""), f"Catch ({b['name']})", r["catch"])
            elif code == "STUMPED" and b.get("fielderIds"):
                fid = b["fielderIds"][0]
                add(fid, names.get(fid, ""), f"Stumping ({b['name']})", r["stumping"])
            elif code == "RUNOUT" and len(b.get("fielderIds") or []) == 1 and "/" not in (b.get("out") or ""):
                fid = b["fielderIds"][0]
                add(fid, names.get(fid, ""), f"Direct-hit run out ({b['name']})", r["runout_direct"])
            elif code == "CAUGHTBOWLED" and b.get("bowlerId"):
                fid = b["bowlerId"]
                add(fid, names.get(fid, ""), f"Catch ({b['name']}, c&b)", r["catch"])
        for bw in inn["bowlers"]:
            w = bw.get("wickets") or 0
            if w:
                m = _mult(w, r["wicket_multipliers"])
                label = f"{w} wkt{'s' if w > 1 else ''}" + (f" x{m}" if m > 1 else "") + tag
                add(bw["id"], bw["name"], label, w * r["wicket"] * m)
            if (bw.get("maidens") or 0) > 0:
                add(bw["id"], bw["name"], f"{bw['maidens']} maiden{'s' if bw['maidens'] > 1 else ''}" + tag,
                    bw["maidens"] * r["maiden"])
            if (bw.get("runs") or 0) > r["expensive_limit"]:
                add(bw["id"], bw["name"], f"Conceded {bw['runs']} (> {r['expensive_limit']})" + tag,
                    r["expensive"])
    return pts


def leaderboard(game: dict, innings: list[dict], r: dict = RULES) -> list[dict]:
    pp = player_points(innings, r)
    rows = []
    for p in game.get("participants", []):
        players, total = [], 0
        for pid in p["picks"]:
            e = pp.get(pid, {"points": 0, "items": []})
            is_cap = pid == p.get("captain")
            mult = r["captain_multiplier"] if is_cap else 1
            score = e["points"] * mult
            total += score
            players.append({
                "id": pid, "name": p.get("names", {}).get(str(pid)) or e.get("name") or str(pid),
                "captain": is_cap, "base": e["points"], "points": score, "items": e["items"],
            })
        players.sort(key=lambda x: -x["points"])
        rows.append({"name": p["name"], "total": total, "players": players})
    rows.sort(key=lambda x: -x["total"])
    return rows


# ------------------------------------------- estimate from recent-form strings

def estimate_batting(fig: str, r: dict = RULES) -> int | None:
    """'64(46)', '45*(30)', '0(1)', 'DNB', '12 & 30*' -> our-game points (runs + duck only)."""
    total, any_inns = 0, False
    for part in fig.split("&"):
        m = re.match(r"\s*(\d+)(\*?)", part)
        if not m:
            continue
        any_inns = True
        runs, not_out = int(m.group(1)), bool(m.group(2))
        total += runs * r["run"] * _mult(runs, r["run_multipliers"])
        if runs == 0 and not not_out:
            total += r["duck"]
    return total if any_inns else None


def estimate_bowling(fig: str, r: dict = RULES) -> int | None:
    """'2-25', '0-2 & DNB' -> our-game points (wickets + expensive only)."""
    total, any_inns = 0, False
    for part in fig.split("&"):
        m = re.match(r"\s*(\d+)-(\d+)", part)
        if not m:
            continue
        any_inns = True
        wkts, runs = int(m.group(1)), int(m.group(2))
        total += wkts * r["wicket"] * _mult(wkts, r["wicket_multipliers"])
        if runs > r["expensive_limit"]:
            total += r["expensive"]
    return total if any_inns else None


# ------------------------------------------------------------------ storage

DATA = Path(__file__).parent / "data"
_lock = threading.Lock()


def _file(match_id: int) -> Path:
    return DATA / f"game_{match_id}.json"


def load(match_id: int) -> dict:
    f = _file(match_id)
    if f.exists():
        return json.loads(f.read_text())
    return {"match_id": match_id, "participants": [], "locked": False}


def _write(match_id: int, g: dict) -> None:
    DATA.mkdir(exist_ok=True)
    _file(match_id).write_text(json.dumps(g, indent=2))


def set_locked(match_id: int, locked: bool) -> dict:
    with _lock:
        g = load(match_id)
        g["locked"] = locked
        _write(match_id, g)
    return g


def save_participant(match_id: int, name: str, picks: list[int], captain: int,
                     names: dict[str, str]) -> dict:
    name = name.strip()
    if not name:
        raise ValueError("Name is required")
    if len(set(picks)) != RULES["picks"]:
        raise ValueError(f"Pick exactly {RULES['picks']} different players")
    if captain not in picks:
        raise ValueError("Captain must be one of your picks")
    with _lock:
        g = load(match_id)
        if g.get("locked"):
            raise ValueError("Teams are locked. Unlock them first to make changes.")
        g["participants"] = [p for p in g["participants"] if p["name"].lower() != name.lower()]
        g["participants"].append({"name": name, "picks": picks, "captain": captain, "names": names})
        _write(match_id, g)
    return g


def delete_participant(match_id: int, name: str) -> dict:
    with _lock:
        g = load(match_id)
        if g.get("locked"):
            raise ValueError("Teams are locked. Unlock them first to make changes.")
        g["participants"] = [p for p in g["participants"] if p["name"].lower() != name.lower()]
        _write(match_id, g)
    return g


# ----------------------------------------------------------------- draft
# Plain alternation: toss winner, other, toss winner, other ...
# Turn = whoever has the fewest picks (ties -> earlier in order), so if someone
# removes a pick, they simply get the next turn to refill it.
# draft = {"order": [names], "per": 5, "picks": [{"name", "id", "player"}],
#          "captains": {name: player_id}, "status": "picking" | "captains" | "done"}

def draft_turn(d: dict) -> str | None:
    counts = {n: 0 for n in d["order"]}
    for p in d["picks"]:
        counts[p["name"]] = counts.get(p["name"], 0) + 1
    open_ = [n for n in d["order"] if counts[n] < d["per"]]
    return min(open_, key=lambda n: counts[n]) if open_ else None


def _sync(g: dict) -> None:
    """Rebuild participants from the draft so the leaderboard always matches it."""
    d = g.get("draft")
    if not d:
        return
    g["participants"] = [{
        "name": name,
        "picks": [p["id"] for p in d["picks"] if p["name"] == name],
        "captain": d["captains"].get(name),
        "names": {str(p["id"]): p["player"] for p in d["picks"] if p["name"] == name},
    } for name in d["order"]]
    if draft_turn(d) is not None:
        d["status"] = "picking"
    elif d["status"] == "picking":
        d["status"] = "captains"
    if d["status"] == "captains" and all(d["captains"].get(n) for n in d["order"]):
        d["status"] = "done"


def _mutate(match_id: int, fn) -> dict:
    with _lock:
        g = load(match_id)
        if g.get("locked"):
            raise ValueError("Teams are locked. Unlock them first to make changes.")
        fn(g)
        _sync(g)
        _write(match_id, g)
    return g


def draft_start(match_id: int, order: list[str], shuffle: bool) -> dict:
    names = []
    for n in (x.strip() for x in order):
        if n and n.lower() not in (m.lower() for m in names):
            names.append(n)
    if len(names) < 2:
        raise ValueError("Add at least 2 different names")
    if shuffle:
        random.shuffle(names)

    def fn(g):
        g["draft"] = {"order": names, "per": RULES["picks"], "picks": [], "captains": {}, "status": "picking"}
    return _mutate(match_id, fn)


def draft_pick(match_id: int, name: str, player_id: int, player: str) -> dict:
    def fn(g):
        d = g.get("draft")
        if not d or d["status"] != "picking":
            raise ValueError("The draft is not running")
        turn = draft_turn(d)
        if turn != name:
            raise ValueError(f"It's {turn}'s turn, not {name}'s")
        if any(p["id"] == player_id for p in d["picks"]):
            raise ValueError(f"{player} was already picked")
        d["picks"].append({"name": name, "id": player_id, "player": player})
    return _mutate(match_id, fn)


def draft_undo(match_id: int) -> dict:
    def fn(g):
        d = g.get("draft")
        if not d or not d["picks"]:
            raise ValueError("Nothing to undo")
        last = d["picks"].pop()
        if d["captains"].get(last["name"]) == last["id"]:
            d["captains"].pop(last["name"])
        d["status"] = "picking"
    return _mutate(match_id, fn)


def draft_captain(match_id: int, name: str, player_id: int) -> dict:
    def fn(g):
        d = g.get("draft")
        if not d:
            raise ValueError("No draft")
        if not any(p["id"] == player_id and p["name"] == name for p in d["picks"]):
            raise ValueError("Captain must be one of your own picks")
        d["captains"][name] = player_id
    return _mutate(match_id, fn)


def draft_cancel(match_id: int) -> dict:
    def fn(g):
        g.pop("draft", None)
        g["participants"] = []
    return _mutate(match_id, fn)


def _own(d: dict, name: str, player_id: int) -> dict:
    for p in d["picks"]:
        if p["id"] == player_id and p["name"] == name:
            return p
    raise ValueError(f"That player is not in {name}'s team")


def draft_remove(match_id: int, name: str, player_id: int) -> dict:
    """Drop one pick; that person gets the next turn to pick a new one."""
    def fn(g):
        d = g.get("draft") or {}
        p = _own(d, name, player_id)
        d["picks"].remove(p)
        if d["captains"].get(name) == player_id:
            d["captains"].pop(name)
    return _mutate(match_id, fn)


def draft_swap(match_id: int, name: str, old_id: int, new_id: int, player: str) -> dict:
    """Replace one pick with a free player (captaincy moves to the new player)."""
    def fn(g):
        d = g.get("draft") or {}
        p = _own(d, name, old_id)
        if any(x["id"] == new_id for x in d["picks"]):
            raise ValueError(f"{player} was already picked")
        p["id"], p["player"] = new_id, player
        if d["captains"].get(name) == old_id:
            d["captains"][name] = new_id
    return _mutate(match_id, fn)

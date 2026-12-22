"""Cricbuzz data source: live match list, match details, scorecard, commentary.

Uses the JSON feeds behind cricbuzz.com. Results are cached briefly so many
phones refreshing at once only cause one upstream request.
"""

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

BASE = "https://www.cricbuzz.com"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_client = httpx.Client(headers=HEADERS, timeout=15, follow_redirects=True)
_cache: dict[str, tuple[float, object]] = {}


def _get(path: str, ttl: float, as_json: bool = True):
    now = time.time()
    hit = _cache.get(path)
    if hit and now - hit[0] < ttl:
        return hit[1]
    try:
        r = _client.get(BASE + path)
        r.raise_for_status()
        data = r.json() if as_json else r.text
    except Exception:
        if hit:  # upstream hiccup: serve last good copy
            return hit[1]
        raise
    _cache[path] = (now, data)
    return data


# ---------------------------------------------------------------- match list

def list_matches() -> list[dict]:
    html = _get("/cricket-match/live-scores", ttl=30, as_json=False)
    text = html.replace('\\"', '"')
    dec = json.JSONDecoder()
    seen: dict[int, dict] = {}
    for m in re.finditer(r'"matchInfo":', text):
        try:
            info, end = dec.raw_decode(text, m.end())
        except ValueError:
            continue
        mid = info.get("matchId")
        if not isinstance(mid, int):
            continue
        score = None
        if text.startswith(',"matchScore":', end):
            try:
                score, _ = dec.raw_decode(text, end + len(',"matchScore":'))
            except ValueError:
                pass
        if mid in seen and not score:
            continue
        seen[mid] = _summarise(info, score)
    return sorted(seen.values(), key=_sort_key)


def _team_score(s: dict | None) -> str:
    if not s:
        return ""
    parts = []
    for key in ("inngs1", "inngs2"):
        i = s.get(key)
        if not i:
            continue
        txt = f"{i.get('runs', 0)}"
        if i.get("wickets", 10) != 10:
            txt += f"/{i.get('wickets', 0)}"
        if i.get("isDeclared"):
            txt += "d"
        if i.get("overs") is not None:
            txt += f" ({i['overs']})"
        parts.append(txt)
    return " & ".join(parts)


def _summarise(info: dict, score: dict | None) -> dict:
    t1, t2 = info.get("team1", {}), info.get("team2", {})
    score = score or {}
    venue = info.get("venueInfo", {})
    return {
        "id": info["matchId"],
        "series": info.get("seriesName", ""),
        "desc": info.get("matchDesc", ""),
        "format": info.get("matchFormat", ""),
        "state": info.get("state", ""),
        "status": info.get("status", ""),
        "start": int(info.get("startDate", 0) or 0),
        "venue": ", ".join(x for x in (venue.get("ground"), venue.get("city")) if x),
        "team1": {"name": t1.get("teamName"), "short": t1.get("teamSName"),
                  "score": _team_score(score.get("team1Score"))},
        "team2": {"name": t2.get("teamName"), "short": t2.get("teamSName"),
                  "score": _team_score(score.get("team2Score"))},
    }


_STATE_ORDER = {"In Progress": 0, "Toss": 1, "Innings Break": 0, "Stumps": 2,
                "Lunch": 0, "Tea": 0, "Drink": 0, "Preview": 3, "Upcoming": 3}


def _sort_key(m: dict):
    return (_STATE_ORDER.get(m["state"], 4), m["start"])


# ------------------------------------------------------------- match detail

def match_detail(match_id: int) -> dict:
    comm = _get(f"/api/mcenter/comm/{match_id}", ttl=8)
    sc = _get(f"/api/mcenter/scorecard/{match_id}", ttl=8)
    header = comm.get("matchHeader") or sc.get("matchHeader") or {}
    return {
        "id": match_id,
        "header": _header(header),
        "mini": _mini(comm.get("miniscore")),
        "innings": [_innings(i) for i in (sc.get("scoreCard") or [])],
        "commentary": _commentary(comm.get("matchCommentary") or {}),
        "updated": int(time.time()),
    }


def _header(h: dict) -> dict:
    toss = h.get("tossResults") or {}
    t1, t2 = h.get("team1") or {}, h.get("team2") or {}
    return {
        "desc": h.get("matchDescription", ""),
        "series": h.get("seriesDesc") or h.get("seriesName", ""),
        "format": h.get("matchFormat", ""),
        "state": h.get("state", ""),
        "status": h.get("status", ""),
        "start": h.get("matchStartTimestamp"),
        "toss": f"{toss['tossWinnerName']} chose to "
        f"{'bat' if toss.get('decision', '').lower().startswith('bat') else 'bowl'}"
        if toss.get("tossWinnerName") else "",
        "team1": {"id": t1.get("id"), "name": t1.get("name"), "short": t1.get("shortName")},
        "team2": {"id": t2.get("id"), "name": t2.get("name"), "short": t2.get("shortName")},
        "pom": [p.get("fullName") or p.get("name") for p in h.get("playersOfTheMatch") or []],
    }


def _mini(m: dict | None) -> dict | None:
    if not m:
        return None
    bat = m.get("batTeam") or {}

    def batter(b):
        if not b or not b.get("name"):
            return None
        return {k: b.get(k) for k in ("id", "name", "runs", "balls", "fours", "sixes", "strikeRate")}

    def bowler(b):
        if not b or not b.get("name"):
            return None
        return {k: b.get(k) for k in ("id", "name", "overs", "maidens", "runs", "wickets", "economy")}

    return {
        "inningsId": m.get("inningsId"),
        "score": bat.get("teamScore"),
        "wickets": bat.get("teamWkts"),
        "overs": m.get("overs"),
        "crr": m.get("currentRunRate"),
        "rrr": m.get("requiredRunRate"),
        "target": m.get("target"),
        "status": m.get("status") or m.get("customStatus", ""),
        "recent": m.get("recentOvsStats", ""),
        "partnership": m.get("partnerShip", {}),
        "lastWicket": m.get("lastWicket", ""),
        "striker": batter(m.get("batsmanStriker")),
        "nonStriker": batter(m.get("batsmanNonStriker")),
        "bowler": bowler(m.get("bowlerStriker")),
        "bowler2": bowler(m.get("bowlerNonStriker")),
    }


def _innings(i: dict) -> dict:
    bt = i.get("batTeamDetails") or {}
    bw = i.get("bowlTeamDetails") or {}
    sd = i.get("scoreDetails") or {}
    batters = [
        {
            "id": b.get("batId"), "name": b.get("batName"),
            "captain": b.get("isCaptain"), "keeper": b.get("isKeeper"),
            "runs": b.get("runs", 0), "balls": b.get("balls", 0),
            "fours": b.get("fours", 0), "sixes": b.get("sixes", 0),
            "sr": b.get("strikeRate", 0), "dots": b.get("dots", 0),
            "out": b.get("outDesc", ""), "wicketCode": b.get("wicketCode", ""),
            "bowlerId": b.get("bowlerId", 0),
            "fielderIds": [f for f in (b.get("fielderId1"), b.get("fielderId2"), b.get("fielderId3")) if f],
        }
        for b in (bt.get("batsmenData") or {}).values()
    ]
    bowlers = [
        {
            "id": b.get("bowlerId"), "name": b.get("bowlName"),
            "overs": b.get("overs", 0), "maidens": b.get("maidens", 0),
            "runs": b.get("runs", 0), "wickets": b.get("wickets", 0),
            "econ": b.get("economy", 0), "dots": b.get("dots", 0),
            "wides": b.get("wides", 0), "noballs": b.get("no_balls", 0),
        }
        for b in (bw.get("bowlersData") or {}).values()
    ]
    fow = sorted(
        ({"n": w.get("wktNbr"), "name": w.get("batName"), "runs": w.get("wktRuns"),
          "over": w.get("wktOver")} for w in (i.get("wicketsData") or {}).values()),
        key=lambda w: w["n"] or 0,
    )
    return {
        "id": i.get("inningsId"),
        "team": bt.get("batTeamName"), "short": bt.get("batTeamShortName"),
        "bowlTeam": bw.get("bowlTeamName"),
        "runs": sd.get("runs", 0), "wickets": sd.get("wickets", 0),
        "overs": sd.get("overs", 0), "rr": sd.get("runRate", 0),
        "declared": sd.get("isDeclared", False),
        "extras": i.get("extrasData") or {},
        "batters": batters, "bowlers": bowlers, "fow": fow,
    }


_TAG = re.compile(r"<[^>]+>")


def _commentary(items: dict) -> list[dict]:
    out = []
    for it in items.values():
        if it.get("commType") not in ("commentary", None):
            continue
        text = it.get("commText") or ""
        # Cricbuzz puts bold/italic markers like B0$ and their values in commentaryFormats
        for fmt in (it.get("commentaryFormats") or {}).values():
            for k, v in zip(fmt.get("formatId", []), fmt.get("formatValue", [])):
                text = text.replace(k, v)
        text = _TAG.sub("", text.replace("<br>", "\n")).strip()
        if not text:
            continue
        out.append({
            "ts": it.get("timestamp", 0),
            "over": it.get("ballMetric") or it.get("overNumber"),
            "event": ",".join(e for e in (it.get("event") or []) if e not in ("none", "all")),
            "text": text,
            "innings": it.get("inningsId"),
        })
    out.sort(key=lambda c: c["ts"], reverse=True)
    return out[:40]


# -------------------------------------------------------------------- squads

def squads(match_id: int) -> list[dict]:
    """Both teams' players. Uses Playing XI once announced, otherwise full squad."""
    html = _get(f"/cricket-match-squads/{match_id}/x", ttl=120, as_json=False)
    text = html.replace('\\"', '"')
    dec = json.JSONDecoder()
    teams: dict[str, dict] = {}
    for m in re.finditer(r'"players":\{', text):
        try:
            groups, _ = dec.raw_decode(text, m.end() - 1)
        except ValueError:
            continue
        for group, plist in groups.items():
            if group.lower() == "support staff" or not isinstance(plist, list):
                continue
            for p in plist:
                if not isinstance(p, dict) or not p.get("id"):
                    continue
                team = teams.setdefault(p.get("teamName", "?"), {"team": p.get("teamName", "?"), "players": {}})
                team["players"].setdefault(p["id"], {
                    "id": p["id"], "name": p.get("name") or p.get("fullName"),
                    "role": p.get("role", ""), "captain": bool(p.get("captain")),
                    "keeper": bool(p.get("keeper")),
                    "playing": group.lower() == "playing xi",
                    "bench": group.lower() == "bench",
                })
    out = []
    for t in teams.values():
        players = list(t["players"].values())
        players.sort(key=lambda p: (p["bench"], not p["playing"]))
        out.append({"team": t["team"], "xiAnnounced": any(p["playing"] for p in players),
                    "players": players})
    return out


# ------------------------------------------------------------ player profile

def player(player_id: int) -> dict:
    """Recent form (last batting scores / bowling figures) and career stats."""
    html = _get(f"/profiles/{player_id}/x", ttl=3600, as_json=False)
    text = html.replace('\\"', '"').replace("\\u0026", "&")
    dec = json.JSONDecoder()

    def block(key):
        i = text.find(f'"{key}":')
        if i < 0:
            return None
        try:
            obj, _ = dec.raw_decode(text, i + len(key) + 3)
            return obj
        except ValueError:
            return None

    def recent(key):
        b = block(key) or {}
        rows = []
        for r in b.get("rows") or []:
            v = r.get("values") or []
            if len(v) >= 5:
                rows.append({"match": v[0], "fig": v[1], "opp": v[2], "format": v[3], "date": v[4]})
        return rows

    def career(key):
        b = block(key) or {}
        formats = (b.get("headers") or [])[1:]
        stats = {f: {} for f in formats}
        for row in b.get("values") or []:
            v = row.get("values") or []
            for f, val in zip(formats, v[1:]):
                stats[f][v[0]] = val
        return stats

    m = re.search(r'"role":"([^"]+)"', text)
    return {
        "id": player_id,
        "role": m.group(1) if m else "",
        "recentBatting": recent("recentBatting"),
        "recentBowling": recent("recentBowling"),
        "batting": career("battingStats"),
        "bowling": career("bowlingStats"),
    }


# ------------------------------------------------------------------ schedule

SCHEDULE_TYPES = ("international", "league", "domestic", "women")


def schedule(kind: str = "international") -> list[dict]:
    if kind not in SCHEDULE_TYPES:
        kind = "international"
    html = _get(f"/cricket-schedule/upcoming-series/{kind}", ttl=600, as_json=False)
    text = html.replace('\\"', '"').replace("\\u0026", "&")
    i = text.find('"matchScheduleMap":')
    if i < 0:
        return []
    try:
        days, _ = json.JSONDecoder().raw_decode(text, i + len('"matchScheduleMap":'))
    except ValueError:
        return []
    out = []
    for d in days:
        w = d.get("scheduleAdWrapper") if isinstance(d, dict) else None
        if not w:
            continue
        matches = []
        for s in w.get("matchScheduleList") or []:
            for mi in s.get("matchInfo") or []:
                v = mi.get("venueInfo") or {}
                matches.append({
                    "id": mi.get("matchId"), "series": s.get("seriesName", ""),
                    "desc": mi.get("matchDesc", ""), "format": mi.get("matchFormat", ""),
                    "start": int(mi.get("startDate", 0) or 0),
                    "team1": (mi.get("team1") or {}).get("teamName", ""),
                    "team2": (mi.get("team2") or {}).get("teamName", ""),
                    "venue": ", ".join(x for x in (v.get("ground"), v.get("city")) if x),
                })
        if matches:
            out.append({"date": w.get("date", ""), "matches": matches})
    return out


# -------------------------------------------------------------- player index

_INDEX_FILE = Path(__file__).parent / "data" / "players.json"
_index: list[dict] = []
_index_lock = threading.Lock()


def _build_index() -> list[dict]:
    teams_html = _get("/cricket-team", ttl=86400, as_json=False)
    teams = sorted(set(re.findall(r'href="/cricket-team/([a-z0-9-]+)/(\d+)"', teams_html)))
    found: dict[int, dict] = {}

    def one(team):
        slug, tid = team
        try:
            html = _client.get(f"{BASE}/cricket-team/{slug}/{tid}/players").text
        except Exception:
            return []
        name = slug.replace("-", " ").title()
        return [(int(pid), title, name) for pid, title in
                re.findall(r'href="/profiles/(\d+)/[a-z0-9-]+" title="([^"]+)"', html)]

    with ThreadPoolExecutor(8) as ex:
        for rows in ex.map(one, teams):
            for pid, title, team in rows:
                found.setdefault(pid, {"id": pid, "name": title, "team": team})
    return sorted(found.values(), key=lambda p: p["name"])


def player_index() -> list[dict]:
    global _index
    with _index_lock:
        if _index:
            return _index
        if _INDEX_FILE.exists() and time.time() - _INDEX_FILE.stat().st_mtime < 7 * 86400:
            _index = json.loads(_INDEX_FILE.read_text())
            return _index
        _index = _build_index()
        _INDEX_FILE.parent.mkdir(exist_ok=True)
        _INDEX_FILE.write_text(json.dumps(_index))
        return _index


def add_to_index(players: list[dict]) -> None:
    """Remember players seen in match squads (covers league/domestic players too)."""
    with _index_lock:
        known = {p["id"] for p in _index}
        for p in players:
            if p["id"] not in known:
                _index.append(p)
                known.add(p["id"])


def search_players(q: str, limit: int = 15) -> list[dict]:
    q = q.strip().lower()
    if len(q) < 2:
        return []
    scored = []
    for p in player_index():
        n = p["name"].lower()
        if n.startswith(q):
            s = 0
        elif any(w.startswith(q) for w in n.split()):
            s = 1
        elif q in n:
            s = 2
        elif all(any(w.startswith(t) for w in n.split()) for t in q.split()):
            s = 3
        else:
            continue
        scored.append((s, n, p))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [p for _, _, p in scored[:limit]]


def player_profile(player_id: int) -> dict:
    """player() plus name, photo, country, personal info and ICC rankings."""
    p = player(player_id)
    html = _get(f"/profiles/{player_id}/x", ttl=3600, as_json=False)
    text = html.replace('\\"', '"').replace("\\u0026", "&")
    anchor = max(text.find('"DoBFormat"'), 0)
    seg = text[max(0, anchor - 3000): anchor + 3000]

    def field(key):
        m = re.search(rf'"{key}":"([^"]*)"', seg)
        return m.group(1) if m else ""

    name = re.search(r'"mainEntity":\{"type":"Person","name":"([^"]+)"', text)
    face = re.search(r'"faceImageId":(\d+)', text)
    ranks = {}
    i = text.find('"rankings":')
    if i >= 0:
        try:
            ranks, _ = json.JSONDecoder().raw_decode(text, i + len('"rankings":'))
        except ValueError:
            ranks = {}
    p.update({
        "name": name.group(1) if name else "",
        "country": field("intlTeam"),
        "role": field("role") or p.get("role", ""),
        "batStyle": field("bat"), "bowlStyle": field("bowl"),
        "born": field("DoBFormat"), "birthPlace": field("birthPlace"),
        "teams": field("teams"),
        "image": f"https://static.cricbuzz.com/a/img/v1/152x152/i1/c{face.group(1)}/i.jpg" if face else "",
        "rankings": ranks,
    })
    return p

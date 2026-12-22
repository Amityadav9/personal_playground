# Cricket Live

Live cricket scores (Cricbuzz) on one mobile-friendly page, plus our friends' game scoring (coming).

## Run

```bash
uv run uvicorn app:app --host 0.0.0.0 --port 8000 --reload
```

Open http://localhost:8000

## Files

- `cricbuzz.py`: fetches and cleans Cricbuzz JSON (match list, scorecard, commentary), cached for 8–30s
- `app.py`: FastAPI: `/api/matches`, `/api/match/{id}`, serves the page
- `static/index.html`: live scores, match pages, our game (no build step), auto-refreshes every 15s
- `static/pages.js`: Schedule, Players (search + profile) and Compare pages
- `game.py`: game rules and scoring; `data/`: saved teams + cached player index

Pages: 🏏 Live · 📅 Schedule (international / leagues / domestic / women) · 👤 Players (photo, ICC rankings,
career stats, last 5 games with our-game points) · ⚖️ Compare (side by side per format, better value in green).
The ☀️/🌙 button switches light and dark. Player search covers current squads of 36 international teams
(index rebuilt weekly) plus anyone from a match squad you've opened.

ESPNcricinfo blocks automated requests (HTTP 403), so Cricbuzz is the data source.

## Our game

Match page → **Our game** tab → "+ Add a person's team" → pick 5 players (any team) and tap **C** for captain.
Points update automatically from the live scorecard. Rules live in `RULES` in `game.py`; tests are in `test_game.py` (`uv run pytest`).
Teams are saved in `data/game_<matchId>.json`.

## Open on your phone (same Wi-Fi)

WSL runs behind its own network, so Windows has to forward the port. Run this once in **PowerShell as Administrator**:

```powershell
$wsl = (wsl hostname -I).Trim().Split(" ")[0]
netsh interface portproxy add v4tov4 listenport=8000 listenaddress=0.0.0.0 connectport=8000 connectaddress=$wsl
New-NetFirewallRule -DisplayName "Cricket Live 8000" -Direction Inbound -LocalPort 8000 -Protocol TCP -Action Allow
```

Then on the phone open `http://<your PC's Wi-Fi IP>:8000`. The WSL IP can change after a reboot; if it does, run the first two lines again.

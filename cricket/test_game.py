from game import leaderboard, player_points


def bat(pid, runs, code="", out="", bowler=0, fielders=()):
    return {"id": pid, "name": f"B{pid}", "runs": runs, "wicketCode": code, "out": out,
            "bowlerId": bowler, "fielderIds": list(fielders)}


def bowl(pid, wkts=0, runs=0, maidens=0):
    return {"id": pid, "name": f"W{pid}", "wickets": wkts, "runs": runs, "maidens": maidens}


def inn(batters=(), bowlers=()):
    return {"batters": list(batters), "bowlers": list(bowlers)}


def pts(innings, pid):
    return player_points(innings).get(pid, {"points": 0})["points"]


def test_runs_and_milestones():
    i = [inn([bat(1, 49), bat(2, 50), bat(3, 99), bat(4, 100), bat(5, 120, out="not out")])]
    assert pts(i, 1) == 49
    assert pts(i, 2) == 100     # paper: 50 runs -> 100
    assert pts(i, 3) == 198
    assert pts(i, 4) == 300     # paper: 100 runs -> 300
    assert pts(i, 5) == 360


def test_wickets_and_milestones():
    i = [inn(bowlers=[bowl(1, 1), bowl(2, 2), bowl(3, 3), bowl(4, 4), bowl(5, 5)])]
    assert [pts(i, n) for n in range(1, 6)] == [20, 40, 120, 160, 300]   # 20/wkt, 3+ x2, 5+ x3


def test_duck_only_when_out():
    i = [inn([bat(1, 0, code="BOWLED", out="b X"), bat(2, 0, out="not out"), bat(3, 0, out="batting"),
              bat(4, 0, code="RUNOUT", out="run out (Y)")])]
    assert pts(i, 1) == -50
    assert pts(i, 2) == 0
    assert pts(i, 3) == 0
    assert pts(i, 4) == -50


def test_expensive_bowler_maiden_and_catches():
    i = [inn(
        [bat(1, 10, code="CAUGHT", out="c F b W", bowler=20, fielders=[30]),
         bat(2, 5, code="CAUGHTBOWLED", out="c and b W", bowler=20),
         bat(3, 7, code="STUMPED", out="st K b W", bowler=20, fielders=[31])],
        [bowl(20, wkts=3, runs=46, maidens=1), bowl(21, runs=45)])]
    assert pts(i, 30) == 10                       # catch
    assert pts(i, 31) == 10                       # keeper stumping
    assert pts(i, 21) == 0                        # exactly 45 is fine
    # 3 wkts x2 = 120, maiden 100, conceded 46 -> -50, c&b catch +10
    assert pts(i, 20) == 120 + 100 - 50 + 10


def test_run_outs_only_direct_hit():
    i = [inn([bat(1, 4, code="RUNOUT", out="run out (Jadeja)", fielders=[40]),
              bat(2, 4, code="RUNOUT", out="run out (Jadeja/Pant)", fielders=[40, 41])])]
    assert pts(i, 40) == 10      # only the direct hit
    assert pts(i, 41) == 0       # keeper on the relay gets nothing


def test_captain_doubles_everything_including_negatives():
    i = [inn([bat(1, 0, code="LBW", out="lbw b X"), bat(2, 50)], [bowl(3, runs=50)])]
    game = {"participants": [
        {"name": "Amit", "picks": [1, 2, 3, 4, 5], "captain": 1},
        {"name": "GF", "picks": [1, 2, 3, 4, 5], "captain": 2},
    ]}
    rows = {r["name"]: r["total"] for r in leaderboard(game, i)}
    assert rows["Amit"] == -100 + 100 - 50       # duck as captain = -100
    assert rows["GF"] == -50 + 200 - 50          # 50 runs as captain = 200


def test_estimates_from_recent_form():
    from game import estimate_batting, estimate_bowling
    assert estimate_batting("64(46)") == 128
    assert estimate_batting("0(1)") == -50
    assert estimate_batting("0*(2)") == 0
    assert estimate_batting("DNB") is None
    assert estimate_batting("12 & 104*") == 12 + 312
    assert estimate_bowling("3-28") == 120
    assert estimate_bowling("0-46") == -50
    assert estimate_bowling("0-2 & DNB") == 0


def test_alternating_draft(tmp_path, monkeypatch):
    import game, pytest
    monkeypatch.setattr(game, "DATA", tmp_path)
    game.draft_start(1, ["A", "B"], shuffle=False)
    order = []
    for pid in range(1, 11):
        g = game.load(1)
        turn = game.draft_turn(g["draft"])
        order.append(turn)
        game.draft_pick(1, turn, pid, f"P{pid}")
    assert order == ["A", "B"] * 5
    g = game.load(1)
    assert g["draft"]["status"] == "captains"
    assert [p["picks"] for p in g["participants"]] == [[1, 3, 5, 7, 9], [2, 4, 6, 8, 10]]
    with pytest.raises(ValueError):
        game.draft_captain(1, "A", 2)          # not A's player
    game.draft_captain(1, "A", 3)
    game.draft_captain(1, "B", 10)
    assert game.load(1)["draft"]["status"] == "done"
    game.draft_undo(1)                         # B loses player 10, and that captaincy
    g = game.load(1)
    assert g["draft"]["status"] == "picking" and "B" not in g["draft"]["captains"]


def test_draft_rejects_wrong_turn_and_duplicates(tmp_path, monkeypatch):
    import game, pytest
    monkeypatch.setattr(game, "DATA", tmp_path)
    game.draft_start(2, ["A", "B"], shuffle=False)
    with pytest.raises(ValueError):
        game.draft_pick(2, "B", 1, "P1")       # A goes first
    game.draft_pick(2, "A", 1, "P1")
    with pytest.raises(ValueError):
        game.draft_pick(2, "B", 1, "P1")       # already taken


def test_draft_remove_and_swap(tmp_path, monkeypatch):
    import game, pytest
    monkeypatch.setattr(game, "DATA", tmp_path)
    game.draft_start(3, ["A", "B"], shuffle=False)
    for pid in range(1, 5):
        game.draft_pick(3, game.draft_turn(game.load(3)["draft"]), pid, f"P{pid}")
    game.draft_remove(3, "B", 2)                     # B drops a player...
    assert game.draft_turn(game.load(3)["draft"]) == "B"   # ...and refills next
    game.draft_pick(3, "B", 9, "P9")
    with pytest.raises(ValueError):
        game.draft_swap(3, "A", 1, 9, "P9")          # taken by B
    with pytest.raises(ValueError):
        game.draft_swap(3, "A", 2, 8, "P8")          # not A's player
    game.draft_swap(3, "A", 1, 8, "P8")
    assert game.load(3)["participants"][0]["picks"] == [8, 3]

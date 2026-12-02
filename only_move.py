"""
Only-move analysis: when a position has exactly one good move, does the player find it?

For every position in which the studied player is to move, Stockfish compares
the best and second-best moves in *expected-score* space (win probability,
0-100), not centipawns. A large gap means the position has an "only move":
every alternative throws away a meaningful share of the game.

Not every only move is hard. The script separates them into:

- forced       : two or fewer legal moves - nothing to find
- recapture    : the best move takes back on the square the opponent just captured on
- forcing      : the move is a capture, check or promotion - the moves players look at first
- quiet        : everything else - a quiet only move, the hard-to-find case

For each category it reports how often the player played the engine's move,
how much expected score they lost when they did not, and how long they spent
on the move (from Chess.com's %clk annotations), compared with ordinary positions.

Usage:
    python only_move.py --username <name> --alias "Player A" --time-class bullet --games 150
"""

import argparse
import concurrent.futures
import io
import json
import math
import multiprocessing
import os
import random
import statistics

import chess
import chess.engine
import chess.pgn

from data import filter_games_by_time_control

DEFAULT_ENGINE_PATHS = [
    "./stockfish",
    "/usr/local/bin/stockfish",
    "/opt/homebrew/bin/stockfish",
    "/usr/bin/stockfish",
    "/usr/games/stockfish",
]

CATEGORIES = ("forced", "recapture", "forcing", "quiet")


def find_engine(path=None):
    for candidate in [path] if path else DEFAULT_ENGINE_PATHS:
        if candidate and os.path.exists(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise FileNotFoundError("Stockfish not found; pass --engine-path.")


def expected_score(score, pov):
    """Map an engine score to the side-to-move's expected score (0-100).

    Uses the Lichess win-probability curve, so a 300cp gap at +800 is worth
    almost nothing while the same gap near equality is decisive. Mates map to 0/100.
    """
    s = score.pov(pov)
    if s.is_mate():
        return 100.0 if s.mate() > 0 else 0.0
    cp = s.score()
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def parse_time_control(tc):
    base, _, inc = str(tc).partition("+")
    try:
        return float(base), float(inc or 0)
    except ValueError:
        return None, 0.0


# ---------------------------------------------------------------- worker side

def analyze_batch(jobs):
    """Analyze several games with one engine process, closed when done."""
    if not jobs:
        return []
    engine = chess.engine.SimpleEngine.popen_uci(jobs[0][2])
    try:
        engine.configure({"Threads": 1, "Hash": 64})
        return [analyze_game(job, engine) for job in jobs]
    finally:
        engine.quit()


def analyze_game(args, engine):
    """Return one record per position where the studied player was to move."""
    pgn_text, player, engine_path, depth, gap_threshold, skip_plies = args
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        return []
    white = game.headers.get("White", "").lower() == player.lower()
    color = chess.WHITE if white else chess.BLACK
    base, inc = parse_time_control(game.headers.get("TimeControl", ""))

    records = []
    board = game.board()
    last_own_clock = base
    prev_move = None
    node = game
    ply = 0
    while node.variations:
        child = node.variations[0]
        move = child.move
        if board.turn == color:
            clock_after = child.clock()
            spent = None
            if clock_after is not None and last_own_clock is not None:
                spent = max(0.0, last_own_clock - clock_after + inc)
            clock_before = last_own_clock
            last_own_clock = clock_after

            if ply >= skip_plies and not board.is_game_over():
                rec = _analyze_position(
                    board, move, prev_move, color, engine, depth, gap_threshold
                )
                if rec is not None:
                    rec.update(
                        ply=ply,
                        time_spent=spent,
                        clock_before=clock_before,
                        clock_fraction=(clock_before / base) if (clock_before is not None and base) else None,
                    )
                    records.append(rec)
        board.push(move)
        prev_move = move
        node = child
        ply += 1
    return records


def _analyze_position(board, played, prev_move, color, engine, depth, gap_threshold):
    legal = board.legal_moves.count()
    infos = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=2)
    if not infos or "pv" not in infos[0]:
        return None
    best = infos[0]["pv"][0]
    w_best = expected_score(infos[0]["score"], color)
    w_second = expected_score(infos[1]["score"], color) if len(infos) > 1 else 0.0
    gap = w_best - w_second
    only_move = legal == 1 or gap >= gap_threshold

    found = played == best
    if found:
        w_played = w_best
    elif len(infos) > 1 and infos[1].get("pv", [None])[0] == played:
        w_played = w_second
    else:
        info = engine.analyse(board, chess.engine.Limit(depth=depth), root_moves=[played])
        w_played = expected_score(info["score"], color)

    category = None
    if only_move:
        if legal <= 2:
            category = "forced"
        elif (
            prev_move is not None
            and board.is_capture(best)
            and best.to_square == prev_move.to_square
        ):
            category = "recapture"
        elif board.is_capture(best) or board.gives_check(best) or best.promotion:
            category = "forcing"
        else:
            category = "quiet"

    return {
        "legal_moves": legal,
        "w_best": round(w_best, 2),
        "gap": round(gap, 2),
        "only_move": only_move,
        "category": category,
        "found": found,
        "loss": round(max(0.0, w_best - w_played), 2),
    }


# ---------------------------------------------------------------- aggregation


def _median(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), 2) if values else None


def _rate(values):
    values = list(values)
    return round(100 * sum(values) / len(values), 1) if values else None


def summarize(records):
    normal = [r for r in records if not r["only_move"]]
    summary = {
        "positions": len(records),
        "only_move_share_pct": _rate(r["only_move"] for r in records),
        "normal": {
            "n": len(normal),
            "top_move_rate_pct": _rate(r["found"] for r in normal),
            "median_seconds": _median(r["time_spent"] for r in normal),
            "mean_loss": round(statistics.fmean(r["loss"] for r in normal), 2) if normal else None,
        },
        "categories": {},
    }
    base_time = summary["normal"]["median_seconds"]
    for cat in CATEGORIES:
        rows = [r for r in records if r["category"] == cat]
        missed = [r for r in rows if not r["found"]]
        med = _median(r["time_spent"] for r in rows)
        summary["categories"][cat] = {
            "n": len(rows),
            "found_rate_pct": _rate(r["found"] for r in rows),
            "median_seconds": med,
            "time_ratio_vs_normal": round(med / base_time, 2) if med is not None and base_time else None,
            "median_loss_when_missed": _median(r["loss"] for r in missed),
            "median_seconds_found": _median(r["time_spent"] for r in rows if r["found"]),
            "median_seconds_missed": _median(r["time_spent"] for r in missed),
        }

    # Non-trivial only-moves (forcing + quiet) split by how much of the clock was left.
    hidden = [
        r for r in records
        if r["category"] in ("forcing", "quiet") and r["clock_fraction"] is not None
    ]
    buckets = [(0.0, 0.2, "<20% clock"), (0.2, 0.5, "20-50% clock"), (0.5, 10.0, ">50% clock")]
    summary["nontrivial_by_clock"] = {
        label: {
            "n": len(rows),
            "found_rate_pct": _rate(r["found"] for r in rows),
        }
        for lo, hi, label in buckets
        for rows in [[r for r in hidden if lo <= r["clock_fraction"] < hi]]
    }
    return summary


# ---------------------------------------------------------------- driver


def load_games(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run(args):
    path = args.data or os.path.join("Data", f"Data_{args.username}_chess_games.json")
    games = [g for g in load_games(path) if g.get("rules", "chess") == "chess" and "%clk" in g.get("pgn", "")]
    games = filter_games_by_time_control(games, args.time_class)
    if args.time_control:  # exact match: "60" must not also select "600"
        games = [g for g in games if str(g.get("time_control")) == args.time_control]
    games = [g for g in games if g["pgn"].count("%clk") >= 2 * args.min_moves]
    random.Random(args.seed).shuffle(games)
    games = games[: args.games]
    if not games:
        raise SystemExit("No matching games.")

    engine_path = find_engine(args.engine_path)
    jobs = [
        (g["pgn"], args.username, engine_path, args.depth, args.gap, args.skip_plies)
        for g in games
    ]
    records = []
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=args.workers, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        batches = [jobs[i : i + 5] for i in range(0, len(jobs), 5)]
        done = 0
        for batch_records in pool.map(analyze_batch, batches):
            for recs in batch_records:
                records.extend(recs)
            done += 5
            print(f"  {min(done, len(jobs))}/{len(jobs)} games, {len(records)} positions", flush=True)

    ratings = []
    for g in games:
        side = g["white"] if g["white"]["username"].lower() == args.username.lower() else g["black"]
        ratings.append(side.get("rating"))

    result = {
        "player": args.alias or args.username,
        "time_class": args.time_class,
        "time_control": args.time_control,
        "games": len(games),
        "median_rating": _median(ratings),
        "settings": {
            "depth": args.depth,
            "gap_threshold": args.gap,
            "skip_plies": args.skip_plies,
            "seed": args.seed,
        },
        "summary": summarize(records),
    }

    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result["summary"], indent=2))
    print(f"Wrote {args.output}")


def parse_arguments():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--username", required=True, help="Chess.com username whose moves are studied.")
    p.add_argument("--alias", help="Name written to the output instead of the username (anonymisation).")
    p.add_argument("--data", help="NDJSON game file. Defaults to Data/Data_<username>_chess_games.json.")
    p.add_argument("--time-class", default="blitz", help="bullet, blitz or rapid.")
    p.add_argument("--time-control", help="Exact time control within the time class, such as 60 or 180+2.")
    p.add_argument("--games", type=int, default=100, help="Number of games to sample.")
    p.add_argument("--min-moves", type=int, default=20, help="Skip games shorter than this many moves.")
    p.add_argument("--skip-plies", type=int, default=10, help="Ignore the opening plies.")
    p.add_argument("--depth", type=int, default=12, help="Stockfish depth.")
    p.add_argument("--gap", type=float, default=20.0, help="Expected-score gap (0-100) that defines an only move.")
    p.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--engine-path")
    p.add_argument("--output", required=True)
    return p.parse_args()


if __name__ == "__main__":
    run(parse_arguments())

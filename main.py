import argparse
import math
import os
import statistics
import concurrent.futures
import chess
import chess.pgn
import chess.engine
import io
import matplotlib.pyplot as plt
import json

PIECE_VALUES = {
    chess.PAWN: 1.0,
    chess.KNIGHT: 3.0,
    chess.BISHOP: 3.0,
    chess.ROOK: 5.0,
    chess.QUEEN: 9.0,
    chess.KING: 12.0,
}


CP_CLIP = 1000.0


def piece_value(piece):
    if piece is None:
        return 0.0
    return PIECE_VALUES.get(piece.piece_type, 0.0)


def calculate_position_tension(board):
    """
    Calculate the unexecuted trade tension of a position.

    Tension is driven by contested pieces: squares where an opponent can
    capture and the defender is also contributing resources.
    """
    tension_heatmap = [[0.0 for _ in range(8)] for _ in range(8)]  # 8 x 8 board
    total_tension = 0.0
    contested_squares = []

    for square in chess.SQUARES:
        piece = board.piece_at(square)
        if piece is None:
            continue

        attackers = len(
            board.attackers(not piece.color, square)
        )  # Opponent's attackers on this square
        if attackers == 0:
            continue

        defenders = len(board.attackers(piece.color, square))  #
        value = piece_value(piece)
        tension = (1.0 + attackers) * (1.0 + 0.5 * defenders) * math.log1p(value)

        rank = chess.square_rank(square)
        file = chess.square_file(square)
        tension_heatmap[7 - rank][file] = tension
        total_tension += tension
        contested_squares.append((square, piece, attackers, defenders, tension))

    return total_tension, tension_heatmap, contested_squares


def summarize_move_tension(board):
    """Return a short summary of the current position's trade tension."""
    total_tension, heatmap, contested = calculate_position_tension(board)
    contested.sort(key=lambda item: item[4], reverse=True)
    summary = {
        "total_tension": total_tension,
        "contested_piece_count": len(contested),
        "top_contested": [
            {
                "square": chess.square_name(sq),
                "piece": piece.symbol(),
                "attackers": attackers,
                "defenders": defenders,
                "tension": round(tension, 3),
            }
            for sq, piece, attackers, defenders, tension in contested[:5]
        ],
    }

    return summary, heatmap


def find_stockfish_binary():
    candidates = [
        "./stockfish",
        "/usr/local/bin/stockfish",
        "/opt/homebrew/bin/stockfish",
        "/usr/bin/stockfish",
    ]
    for path in candidates:
        if os.path.exists(path) and os.access(path, os.X_OK):
            return path
    raise FileNotFoundError(
        "Stockfish binary not found. Please install Stockfish or set the engine path."
    )


def score_to_cp(score, pov_color=None):
    """ cp = centipawns, positive means advantage for the side to move """
    if score is None:
        return 0.0
    if isinstance(score, chess.engine.PovScore):
        if pov_color is None:
            raise ValueError("pov_color is required for PovScore conversion")
        score = score.white() if pov_color == chess.WHITE else score.black()
    # Clip to +/-1000cp (mates included): beyond that the game is decided, and
    # unclipped mate scores (formerly +/-100000) dominated every average.
    if score.is_mate():
        return CP_CLIP if score.mate() > 0 else -CP_CLIP
    return float(max(-CP_CLIP, min(CP_CLIP, score.score())))


def analyze_top_moves(board, engine_path, depth=5, multipv=5, engine_start_timeout=30):
    """Return the top moves and their evaluations at a given search depth."""
    with chess.engine.SimpleEngine.popen_uci(engine_path, timeout=engine_start_timeout) as engine:
        infos = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=multipv)

    top_moves = []
    for info in infos:
        move = info.get("pv", [None])[0]
        if move is None:
            continue
        score = info["score"]
        cp = score_to_cp(score, board.turn)
        top_moves.append(
            {
                "move": move,
                "san": board.san(move),
                "score_cp": cp,
            }
        )
    return top_moves


def compute_high_risk_chaos(top_moves):
    """Use the top-move evaluation spread as a chaos index."""
    values = [move["score_cp"] for move in top_moves]
    if len(values) < 2:
        return 0.0
    return statistics.pstdev(values) # standard deviation of the top move scores


def compute_horizon_divergence(
    board, engine_path, shallow_depth=5, deep_depth=18, multipv=5, engine_start_timeout=30
):
    """Measure how much the best shallow move changes when analyzed deeply."""
    top_moves = analyze_top_moves(
        board,
        engine_path,
        depth=shallow_depth,
        multipv=multipv,
        engine_start_timeout=engine_start_timeout,
    )
    if not top_moves:
        return 0.0, [], 0.0

    shallow_best = top_moves[0]
    board.push(shallow_best["move"])
    try:
        with chess.engine.SimpleEngine.popen_uci(engine_path, timeout=engine_start_timeout) as engine:
            deep_info = engine.analyse(board, chess.engine.Limit(depth=deep_depth))
    finally:
        board.pop()

    deep_cp = score_to_cp(deep_info["score"], board.turn)
    divergence = abs(shallow_best["score_cp"] - deep_cp)
    return divergence, top_moves, deep_cp


def predictive_chaos_metrics(
    board,
    engine_path=None,
    shallow_depth=5,
    deep_depth=18,
    multipv=5,
    engine_start_timeout=30,
):
    """Compute Phase 1 predictive chaos metrics for a position."""
    if engine_path is None:
        engine_path = find_stockfish_binary()

    top_moves = analyze_top_moves(
        board,
        engine_path,
        depth=shallow_depth,
        multipv=multipv,
        engine_start_timeout=engine_start_timeout,
    )
    high_risk_chaos = compute_high_risk_chaos(top_moves)
    horizon_divergence, _, deep_cp = compute_horizon_divergence(
        board,
        engine_path,
        shallow_depth=shallow_depth,
        deep_depth=deep_depth,
        multipv=multipv,
        engine_start_timeout=engine_start_timeout,
    )
    return {
        "high_risk_chaos": high_risk_chaos,
        "horizon_divergence": horizon_divergence,
        "top_moves": top_moves,
        "deep_cp": deep_cp,
    }


def serialize_predictive_metrics(metrics):
    if not isinstance(metrics, dict):
        return metrics
    serialized = metrics.copy()
    top_moves = serialized.get("top_moves")
    if isinstance(top_moves, list):
        serialized["top_moves"] = [
            {
                "move_uci": m["move"].uci() if isinstance(m.get("move"), chess.Move) else m.get("move"),
                "san": m.get("san"),
                "score_cp": m.get("score_cp"),
            }
            for m in top_moves
        ]
    return serialized


def predictive_chaos_metrics_for_position(
    fen,
    turn,
    engine_path=None,
    shallow_depth=5,
    deep_depth=18,
    multipv=5,
    engine_start_timeout=30,
):
    board = chess.Board(fen)
    return predictive_chaos_metrics(
        board,
        engine_path=engine_path,
        shallow_depth=shallow_depth,
        deep_depth=deep_depth,
        multipv=multipv,
        engine_start_timeout=engine_start_timeout,
    )


def sample_game_predictive_report(
    pgn_text,
    max_moves=12,
    engine_path=None,
    parallel=False,
    workers=None,
    save_combined_heatmaps=False,
    shallow_depth=5,
    deep_depth=18,
    multipv=5,
    engine_start_timeout=30,
):
    """Analyze a full game and return predictive chaos metrics for each position."""
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        raise ValueError("No game found in PGN text.")

    if engine_path is None:
        engine_path = find_stockfish_binary()

    if workers is None:
        workers = min(4, max_moves or 1)

    board = game.board()
    positions = []

    for move_number, move in enumerate(game.mainline_moves(), start=1):
        san_move = board.san(move)
        board.push(move)
        summary, heatmap = summarize_move_tension(board)
        positions.append(
            {
                "move_number": move_number,
                "san_move": san_move,
                "fen": board.fen(),
                "turn": board.turn,
                "summary": summary,
                "heatmap": heatmap,
            }
        )
        if move_number >= max_moves:
            break

    if parallel:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as executor:
            futures = [
                executor.submit(
                    predictive_chaos_metrics_for_position,
                    pos["fen"],
                    pos["turn"],
                    engine_path,
                    shallow_depth,
                    deep_depth,
                    multipv,
                    engine_start_timeout,
                )
                for pos in positions
            ]
            for pos, future in zip(positions, futures):
                try:
                    metrics = future.result()
                    pos["predictive_metrics"] = serialize_predictive_metrics(metrics)
                except Exception as exc:
                    pos["predictive_metrics"] = {
                        "high_risk_chaos": 0.0,
                        "horizon_divergence": 0.0,
                        "top_moves": [],
                        "deep_cp": 0.0,
                        "error": str(exc),
                    }
    else:
        for pos in positions:
            try:
                metrics = predictive_chaos_metrics_for_position(
                    pos["fen"],
                    pos["turn"],
                    engine_path,
                    shallow_depth,
                    deep_depth,
                    multipv,
                    engine_start_timeout,
                )
                pos["predictive_metrics"] = serialize_predictive_metrics(metrics)
            except Exception as exc:
                pos["predictive_metrics"] = {
                    "high_risk_chaos": 0.0,
                    "horizon_divergence": 0.0,
                    "top_moves": [],
                    "deep_cp": 0.0,
                    "error": str(exc),
                }

    if save_combined_heatmaps:
        max_tension = max(
            max(cell for row in pos["heatmap"] for cell in row) for pos in positions
        )
        max_tension = max(max_tension, 1.0)
        for pos in positions:
            plot_tension_heatmap(
                pos["heatmap"],
                move_number=pos["move_number"],
                san_move=pos["san_move"],
                predictive_metrics=pos["predictive_metrics"],
                vmin=0.0,
                vmax=max_tension,
                filename=os.path.join(
                    "results",
                    "heatmaps",
                    f"tension_heatmap_move_{pos['move_number']}_combined.png",
                ),
            )

    return positions


def plot_tension_heatmap(
    heatmap,
    move_number=None,
    san_move=None,
    vmin=0.0,
    vmax=1.0,
    predictive_metrics=None,
    filename=None,
):
    """Visualize the tension heatmap using matplotlib."""
    if filename is None:
        filename = os.path.join("results", "heatmaps", f"tension_heatmap_move_{move_number}.png")

    os.makedirs(os.path.dirname(filename) or ".", exist_ok=True)

    fig, ax = plt.subplots(figsize=(7, 7))
    im = ax.imshow(heatmap, cmap="hot", interpolation="nearest", vmin=vmin, vmax=vmax)
    fig.colorbar(im, ax=ax, label="Unexecuted Trade Tension")

    title = "Position Tension Heatmap"
    if move_number is not None and san_move is not None:
        title += f" - Move {move_number}: {san_move}"
    if predictive_metrics is not None:
        title += (
            f" | HR chaos {predictive_metrics['high_risk_chaos']:.1f}"
            f" | Horizon {predictive_metrics['horizon_divergence']:.1f}"
        )
    ax.set_title(title, pad=18)

    ax.set_xticks(range(8))
    ax.set_xticklabels(["a", "b", "c", "d", "e", "f", "g", "h"])
    ax.set_yticks(range(8))
    ax.set_yticklabels(["8", "7", "6", "5", "4", "3", "2", "1"])

    ax.set_xticks([x - 0.5 for x in range(9)], minor=True)
    ax.set_yticks([y - 0.5 for y in range(9)], minor=True)
    ax.grid(which="minor", color="white", linestyle="-", linewidth=1)
    ax.tick_params(which="minor", bottom=False, left=False)
    ax.invert_yaxis()
    ax.set_aspect("equal")

    fig.tight_layout(rect=[0, 0, 1, 0.92])
    plt.savefig(filename)
    plt.close(fig)


def sample_game_tension_report(pgn_text, max_moves=12, save_tension_heatmaps=False):
    """Parse PGN and return tension scores for the first moves of the first game."""
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        raise ValueError("No game found in PGN text.")

    board = game.board()
    report = []
    move_states = []

    move_number = 0
    for move in game.mainline_moves():
        move_number += 1
        if move_number > max_moves:
            break

        san_move = board.san(move)
        board.push(move)
        summary, heatmap = summarize_move_tension(board)
        move_states.append((move_number, san_move, summary, heatmap))

    if move_states:
        max_tension = max(
            max(cell for row in heatmap for cell in row)
            for _, _, _, heatmap in move_states
        )
        max_tension = max(max_tension, 1.0)
    else:
        max_tension = 1.0

    for move_number, san_move, summary, heatmap in move_states:
        if save_tension_heatmaps:
            plot_tension_heatmap(heatmap, move_number, san_move, vmin=0.0, vmax=max_tension)
        report.append((move_number, san_move, summary))

    return report


def get_move_heatmap_and_summary(pgn_text, move_number=5):
    """Return the tension summary and heatmap for a given move in a PGN."""
    game = chess.pgn.read_game(io.StringIO(pgn_text))
    if game is None:
        raise ValueError("No game found in PGN text.")

    board = game.board()
    san_move = None
    for i, move in enumerate(game.mainline_moves(), start=1):
        san_move = board.san(move)
        board.push(move)
        if i == move_number:
            break

    summary, heatmap = summarize_move_tension(board)
    return san_move, summary, heatmap


def analyze_game(
    pgn_text,
    max_moves=12,
    engine_path=None,
    parallel=False,
    workers=None,
    save_combined_heatmaps=False,
    save_tension_heatmaps=False,
    shallow_depth=5,
    deep_depth=18,
    multipv=5, # number of top moves to analyze for chaos metrics
):
    """Analyze one game for tension and predictive chaos metrics."""
    tension_report = sample_game_tension_report(
        pgn_text,
        max_moves=max_moves,
        save_tension_heatmaps=save_tension_heatmaps,
    )
    predictive_positions = sample_game_predictive_report(
        pgn_text,
        max_moves=max_moves,
        engine_path=engine_path,
        parallel=parallel,
        workers=workers,
        save_combined_heatmaps=save_combined_heatmaps,
        shallow_depth=shallow_depth,
        deep_depth=deep_depth,
        multipv=multipv,
    )
    return {
        "tension_report": tension_report,
        "predictive_positions": predictive_positions,
    }


def player_profiling(
    game_pgn_texts,
    max_moves=12,
    max_games=10,
    engine_path=None,
    parallel=False,
    workers=None,
    save_combined_heatmaps=False,
    save_tension_heatmaps=False,
    shallow_depth=5,
    deep_depth=18,
    multipv=5,
    start_date=None, # optional just for the filename, not used for filtering here since we assume the PGNs are pre-filtered
    end_date=None,
    player_name=None,
    profile_filename=None,
    time_control=None,
):
    """Compute a game-level player profile from multiple PGN games."""
    profiles = []
    all_hr = []
    all_horizon = []
    all_tension = []

    for idx, pgn_text in enumerate(game_pgn_texts, start=1):
        if idx > max_games:
            break

        game_result = analyze_game(
            pgn_text,
            max_moves=max_moves,
            engine_path=engine_path,
            parallel=parallel,
            workers=workers,
            save_combined_heatmaps=save_combined_heatmaps,
            save_tension_heatmaps=save_tension_heatmaps,
            shallow_depth=shallow_depth,
            deep_depth=deep_depth,
            multipv=multipv,
        )

        for pos in game_result["predictive_positions"]:
            metrics = pos["predictive_metrics"]
            all_hr.append(metrics["high_risk_chaos"])
            all_horizon.append(metrics["horizon_divergence"])
            all_tension.append(pos["summary"]["total_tension"])

        profiles.append(
            {
                "game_index": idx,
                "game_summary": {
                    "moves_analyzed": len(game_result["predictive_positions"]),
                    "average_hr_chaos": statistics.mean(
                        [pos["predictive_metrics"]["high_risk_chaos"] for pos in game_result["predictive_positions"]]
                    ) if game_result["predictive_positions"] else 0.0,
                    "average_horizon_divergence": statistics.mean(
                        [pos["predictive_metrics"]["horizon_divergence"] for pos in game_result["predictive_positions"]]
                    ) if game_result["predictive_positions"] else 0.0,
                },
                "predictive_positions": game_result["predictive_positions"],
            }
        )

    per_game_hr = [game["game_summary"]["average_hr_chaos"] for game in profiles]
    per_game_horizon = [game["game_summary"]["average_horizon_divergence"] for game in profiles]

    aggregate = {
        "games_analyzed": len(profiles),
        "average_hr_chaos": statistics.mean(all_hr) if all_hr else 0.0,
        "median_hr_chaos": statistics.median(all_hr) if all_hr else 0.0,
        "average_per_game_hr_chaos": statistics.mean(per_game_hr) if per_game_hr else 0.0,
        "median_per_game_hr_chaos": statistics.median(per_game_hr) if per_game_hr else 0.0,
        "average_horizon_divergence": statistics.mean(all_horizon) if all_horizon else 0.0,
        "median_horizon_divergence": statistics.median(all_horizon) if all_horizon else 0.0,
        "average_per_game_horizon_divergence": statistics.mean(per_game_horizon) if per_game_horizon else 0.0,
        "median_per_game_horizon_divergence": statistics.median(per_game_horizon) if per_game_horizon else 0.0,
        "average_tension": statistics.mean(all_tension) if all_tension else 0.0,
        "median_tension": statistics.median(all_tension) if all_tension else 0.0,
        "profiles": profiles,
    }

    # Save the aggregate profile to a JSON file for later analysis
    if profile_filename is None:
        safe_name = player_name if player_name else "player"
        date_range = f"from{start_date}_to{end_date}" if start_date or end_date else "all"
        time_control_str = f"_{time_control}" if time_control else ""
        profile_filename = os.path.join(
            "results",
            "profiles",
            f"player_profile_{safe_name}_{date_range}{time_control_str}.json",
        )

    os.makedirs(os.path.dirname(profile_filename) or ".", exist_ok=True)
    with open(profile_filename, "w") as out:
        json.dump(aggregate, out, indent=2)

    return aggregate


def load_ndjson_games(username):
    file_path = f"Data/Data_{username}_chess_games.json"
    with open(file_path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def parse_arguments():
    from data import END_DATE, START_DATE, TIME_CONTROL, USERNAME

    parser = argparse.ArgumentParser(
        description="Profile chess games using positional tension and engine-depth metrics."
    )
    parser.add_argument("--username", default=USERNAME, help="Chess.com username matching a Data file.")
    parser.add_argument("--time-control", default=TIME_CONTROL, help="Time class or time control to analyze.")
    parser.add_argument("--start-date", default=START_DATE, help="Date label for the output filename.")
    parser.add_argument("--end-date", default=END_DATE, help="Date label for the output filename.")
    parser.add_argument("--max-games", type=int, default=1, help="Number of newest games to analyze.")
    parser.add_argument("--max-moves", type=int, default=12, help="Positions to analyze per game.")
    parser.add_argument("--shallow-depth", type=int, default=5, help="Depth for multi-PV analysis.")
    parser.add_argument("--deep-depth", type=int, default=17, help="Depth for the horizon comparison.")
    parser.add_argument("--multipv", type=int, default=3, help="Number of candidate moves to compare.")
    parser.add_argument("--workers", type=int, default=5, help="Stockfish processes for parallel analysis.")
    parser.add_argument("--engine-path", help="Path to the Stockfish executable.")
    parser.add_argument("--output", help="JSON path for the generated player profile.")
    parser.add_argument("--save-heatmaps", action="store_true", help="Save a heatmap PNG for every analyzed position.")
    parser.add_argument("--sequential", action="store_true", help="Analyze positions in one process instead of parallel workers.")
    return parser.parse_args()


if __name__ == "__main__":
    from data import filter_games_by_time_control

    args = parse_arguments()
    if args.max_games < 1 or args.max_moves < 1 or args.workers < 1:
        raise ValueError("--max-games, --max-moves, and --workers must be at least 1.")
    if args.shallow_depth < 1 or args.deep_depth < 1 or args.multipv < 1:
        raise ValueError("--shallow-depth, --deep-depth, and --multipv must be at least 1.")

    username = args.username
    print(
        f"Analyzing {username} on {args.time_control} games "
        f"with output labels from {args.start_date} to {args.end_date}."
    )

    # Retrieve games from Data folder
    games_data = load_ndjson_games(username)

    if args.time_control:
        games_data = filter_games_by_time_control(games_data, args.time_control)
        print(f"Filtered to {len(games_data)} {args.time_control} games for analysis.")

        # Be aware we want the latest games from games_data 
    games_data.sort(key=lambda entry: entry.get("end_time", 0) or 0, reverse=True)
    if games_data:
        print(
            f"Analyzing latest games first: newest end_time={games_data[0].get('end_time')}"
        )
    sample_games = [entry["pgn"] for entry in games_data]
    sample_game_timestamps = [entry.get("end_time") for entry in games_data if entry.get("end_time")]

    profile = player_profiling(
        sample_games,
        max_moves=args.max_moves,
        max_games=args.max_games,
        engine_path=args.engine_path,
        parallel=not args.sequential,
        workers=args.workers,
        save_combined_heatmaps=args.save_heatmaps,
        shallow_depth=args.shallow_depth,
        deep_depth=args.deep_depth,
        multipv=args.multipv,
        start_date=args.start_date,
        end_date=args.end_date,
        player_name=username,
        profile_filename=args.output,
        time_control=args.time_control,
    )

    print(f"Player profile across {profile['games_analyzed']} games:")
    print(f"  Mean tension: {profile['average_tension']:.3f}")
    print(f"  Median tension: {profile['median_tension']:.3f}")
    print(f"  Mean HR chaos: {profile['average_hr_chaos']:.3f}")
    print(f"  Median HR chaos: {profile['median_hr_chaos']:.3f}")
    print(f"  Mean horizon divergence: {profile['average_horizon_divergence']:.3f}")
    print(f"  Median horizon divergence: {profile['median_horizon_divergence']:.3f}")
    print(f"  Mean per-game HR chaos: {profile['average_per_game_hr_chaos']:.3f}")
    print(f"  Median per-game HR chaos: {profile['median_per_game_hr_chaos']:.3f}")
    print(f"  Mean per-game horizon divergence: {profile['average_per_game_horizon_divergence']:.3f}")
    print(f"  Median per-game horizon divergence: {profile['median_per_game_horizon_divergence']:.3f}")

    for game in profile['profiles']:
        print(
            f"Game {game['game_index']}: analyzed {game['game_summary']['moves_analyzed']} moves, "
            f"avg HR chaos {game['game_summary']['average_hr_chaos']:.2f}, "
            f"avg Horizon {game['game_summary']['average_horizon_divergence']:.2f}"
        )

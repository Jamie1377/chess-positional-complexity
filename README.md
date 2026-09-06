# Chess Positional Complexity

A research-oriented Python toolkit for looking at chess games through positional tension and practical decision difficulty.

Rather than focusing on openings, move accuracy, or a single engine-best-move label, this project asks questions such as:

- Where are the unexecuted trades and contested pieces in a position?
- How widely do strong candidate moves disagree at a shallow search depth?
- How sensitive is the apparent best move to deeper engine analysis?
- Do these signals differ between a player's rapid, blitz, and bullet games, or change over time?

The metrics are exploratory heuristics. They are intended to generate chess questions and visualizations, not establish an objective measure of position quality or player strength.

## Metrics

### Positional tension

For every occupied square attacked by the opposing side, the tension score combines the number of attackers, defenders, and the nominal value of the piece:

$$
(1 + A)(1 + 0.5D)\log(1 + V)
$$

The script aggregates this score across the board and can produce a heatmap for each analyzed position.

### Candidate-move dispersion

The `high_risk_chaos` field is the population standard deviation of centipawn evaluations across the engine's top candidate moves at shallow depth. Larger values indicate that plausible moves have more divergent evaluations. The name is conceptual; it is not a standard chess metric.

### Horizon divergence

The `horizon_divergence` field is the absolute difference between the shallow evaluation of the best candidate move and the deeper evaluation after that move. Larger values may indicate positions where a shallow assessment is less stable.

Mate scores are mapped to large centipawn-like values. Consequently, compare medians as well as means: a small number of tactical or mating positions can dominate averages.

## Setup

This project requires Python 3.10+ and a local [Stockfish](https://stockfishchess.org/) executable. On macOS with Homebrew:

```bash
brew install stockfish
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The program searches for Stockfish at `./stockfish`, `/usr/local/bin/stockfish`, `/opt/homebrew/bin/stockfish`, and `/usr/bin/stockfish`. Supply another location with `--engine-path`.

## Included Public Data

This repository includes a curated, reproducible sample of public Chess.com game archives and generated profiles in `results/profiles/` for selected public chess figures: `AnishGiri`, `MagnusCarlsen`, `Oleksandr_Bortnyk`, `levonaronian`, `hansen`, `hexo29`, and `xQcow1`.

The checked-in data is intended to make the analysis inspectable and to support small comparison experiments. The repository deliberately excludes `WhateverJY` data and profiles. Do not add private, personal, or unnecessary third-party game archives without permission.

## Fetch Games

Download public Chess.com games without editing source:

```bash
python data.py --username levonaronian --start-date 2026-01-01 --end-date 2026-12-31
```

This appends games to `Data/Data_<username>_chess_games.json` in NDJSON format. Chess.com user game archives are public API data; respect Chess.com's API terms and only commit a deliberate, public, well-documented dataset.

## Analyze a Small Sample

Start with a small sample because every position launches engine work at both shallow and deep search depths:

```bash
python main.py --username levonaronian --time-control rapid --max-games 1 --max-moves 12
```

Useful study configurations:

```bash
# A faster exploratory pass
python main.py --username xQcow1 --time-control bullet --max-games 3 --max-moves 10 --deep-depth 12

# A deeper, slower comparison with heatmaps
python main.py --username levonaronian --time-control rapid --max-games 10 --max-moves 40 --deep-depth 18 --save-heatmaps

# Choose a custom engine and output filename
python main.py --username levonaronian --engine-path /path/to/stockfish --output results.json
```

Run `python main.py --help` for all analysis options. The JSON output contains overall, per-game, and per-position results. By default it writes `results/profiles/player_profile_<username>_from<start>_to<end>_<time-control>.json`; generated heatmaps are written to `results/heatmaps/`.

## Example Result

The included `levonaronian` rapid profile analyzes ten games and fifty positions per game using shallow depth 5, deep depth 17, and three candidate moves. Its aggregate medians are:

| Signal | Median |
| --- | ---: |
| Positional tension | 15.25 |
| Candidate-move dispersion | 10.23 cp |
| Horizon divergence | 21.50 cp |

These numbers are a reproducible observation under the recorded engine budget, not a claim about the player's strength or style in general. They are most useful as a baseline for a comparison run with the same settings.

## Interpreting Results

A useful comparison is between like-for-like samples: same time control, comparable number of recent games, identical engine depths, and identical `multipv` settings. Comparing rapid with bullet can be interesting, but it measures a mixture of position type, clock pressure, opponent pool, and the player's own choices.

Potential research directions include:

- Track the same player across time windows.
- Compare rapid, blitz, and bullet profiles under the same analysis budget.
- Compare a player's wins and losses.
- Identify positions with high tension but low candidate-move dispersion, and the reverse.
- Inspect outliers manually with the generated heatmaps and PGNs.

## Limitations

- Engine settings, hardware, and Stockfish version affect the results.
- The tension formula treats attackers and defenders as counts, not a full exchange calculation.
- Candidate-move dispersion is engine-evaluation spread, not a direct measure of human difficulty.
- Depth sensitivity is a signal to investigate, not proof of a tactical mistake or positional truth.
- The project currently profiles a fixed number of positions per game rather than detecting meaningful phase boundaries.

## License

Released under the [MIT License](LICENSE).

# Chess Positional Complexity

**When a chess position has exactly one good move, does the player find it?**

Most positions forgive you: several moves keep the balance. Some don't. This project measures those *only-move* positions in real Chess.com games, separates the trivially forced ones (a recapture, the single legal reply to check) from the ones a player actually has to see, and asks how often players find the move and how long they spend on it, using the `%clk` timestamps Chess.com records for every move.

![Only-move find rate by time control](results/only_move/only_move_find_rate.png)

## Findings

Six samples of up to 400 games, analysed with Stockfish 16 at depth 12. "Player A" is an anonymised club player whose account climbed from a rating of about 100 to 1100-1300 over the sample period; the reference players are grandmasters at the same time controls.

| Sample | Median rating | Positions | Ordinary: top move played | Forcing only move found | Quiet only move found |
| --- | ---: | ---: | ---: | ---: | ---: |
| Player A, bullet 1+0 | 960 | 13,132 | 28% | 55% (n=187) | 47% (n=88) |
| GM Bortnyk, bullet 1+0 | 3283 | 16,579 | 41% | 87% (n=260) | 80% (n=205) |
| Player A, blitz | 457 | 13,145 | 31% | 61% (n=227) | 53% (n=121) |
| GM Carlsen, blitz | 3335 | 16,506 | 50% | 94% (n=209) | 94% (n=234) |
| Player A, rapid 10+0 | 457 | 12,988 | 32% | 69% (n=255) | 55% (n=108) |
| GM Aronian, rapid 10+0 | 2789 | 1,220 | 51% | 92% (n=26) | 88% (n=16) |

1. **Only-move positions are about equally common at every level** - 6.0-6.4% of the moves in every sample. The difference is not in how often a player is tested, but in how often they pass.
2. **Filtering trivial only moves matters.** Recaptures are "only moves" too, and everybody finds them (85-99%). Counting them would make every player look far more accurate in critical positions than they are.
3. **Quiet only moves are the hardest.** For Player A, a quiet only move (no capture, check or promotion) is found 8-14 points less often than a forcing one, in every time control.
4. **Grandmasters get *faster* in only-move positions; the club player gets *slower*.** The GMs spend 0.4-1.0x their usual think time on these moves; Player A spends about 1.0-1.3x, and 1.2x on quiet only moves in every time control. Strong players appear to recognise the critical moment rather than calculate it - while the weaker player senses something is going on, spends more time, and still misses about half of the quiet ones.
5. **More clock helps, but less than expected.** Player A finds 52% of non-trivial (forcing + quiet) only moves in bullet versus 65% in rapid, despite ten times as much time. Knowing *what* to look for seems to matter more than having time to look.

![Think time on only moves relative to ordinary positions](results/only_move/only_move_think_time.png)

### How an only move is defined

For each position where the studied player is to move (after the first ten plies), Stockfish evaluates the two best moves. Scores are converted to an **expected score** (0-100, using the Lichess win-probability curve) rather than compared in centipawns, so a 300cp gap is decisive near equality but irrelevant when one side is already winning by a queen. A position is an only-move position when the best move is at least **20 expected-score points** better than the second-best. Each one is then labelled:

| Category | Rule | Why it is separated |
| --- | --- | --- |
| forced | two or fewer legal moves | nothing to find |
| recapture | the best move takes back on the square just captured on | automatic for any player |
| forcing | the best move is a capture, check or promotion | the moves players look at first |
| quiet | everything else | the genuinely hard-to-see case |

"Found" means the player played Stockfish's best move. Think time is the clock difference between the player's consecutive moves plus any increment.

### Caveats

- The samples are not matched for opponent strength or opening choice, and Player A's games span a period of rapid improvement.
- Aronian's rapid sample is small (26 games); treat that row as indicative only.
- Depth 12 is a modest engine budget. Some "only moves" may be refuted at higher depth, and Stockfish's best move is not always the only good human choice.
- Carlsen's blitz sample mixes 3+0, 3+1 and 5+0 games.

### Reproduce

```bash
python data.py --username MagnusCarlsen --start-date 2026-01-01 --end-date 2026-12-31
python only_move.py --username MagnusCarlsen --time-class blitz --games 400 --output results/only_move/gm_carlsen_blitz.json
python plot_only_move.py
```

`--alias "Player A"` writes a pseudonym instead of the username to the output, so a result can be published without naming the account. Only aggregate statistics are written; no game URLs, opponent names or positions.

## Other signals in this toolkit

`main.py` predates the only-move study and computes three exploratory, per-position signals. They are useful for finding interesting positions to inspect, but they do not separate forced moves from difficult ones.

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

Engine scores are clipped to +/-1000cp, with mates mapped to the clip value. Profiles in `results/profiles/` were generated before this clip, when mates counted as +/-100000cp, so compare their medians rather than their means.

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

This repository includes a curated, reproducible sample of public Chess.com game archives and generated profiles in `results/profiles/` for selected public chess figures: `AnishGiri`, `MagnusCarlsen`, `Oleksandr_Bortnyk`, `levonaronian`, `KNVB`, `hexo29`, and `xQcow1`.

The checked-in data is intended to make the analysis inspectable and to support small comparison experiments. Do not add private, personal, or unnecessary third-party game archives without permission.

## Fetch Games

Download public Chess.com games without editing source:

```bash
python data.py --username levonaronian --start-date 2026-01-01 --end-date 2026-12-31
```

This appends games to `Data/Data_<username>_chess_games.json` in NDJSON format. Chess.com user game archives are public API data; respect Chess.com's API terms and only commit a deliberate, public, well-documented dataset.

## Analyze a Small Sample with `main.py`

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

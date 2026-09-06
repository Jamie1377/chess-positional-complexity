import argparse
from datetime import datetime
import calendar
import os
import re
import json
import requests


def normalize_time_control_filter(time_control):
    """Normalize time control selection to a list of lowercase tokens."""
    if time_control is None:
        return None
    if isinstance(time_control, str):
        time_control = [time_control]
    normalized = []
    for item in time_control:
        if item is None:
            continue
        normalized.append(item.strip().lower())
    return normalized or None


def game_matches_time_control(game, time_control_filters):
    """Return True if the game matches one of the requested time controls."""
    if not time_control_filters:
        return True

    tc_class = str(game.get("time_class", "")).strip().lower()
    tc_label = str(game.get("time_control", "")).strip().lower()
    for token in time_control_filters:
        if token in {"bullet", "blitz", "rapid", "daily", "correspondence", "chess960"}:
            if tc_class == token:
                return True
        elif tc_label == token:
            return True
        elif tc_label.startswith(token) or token.startswith(tc_label):
            return True
    return False


def filter_games_by_time_control(games, time_control):
    """Return only games matching the requested time control."""
    time_control_filters = normalize_time_control_filter(time_control)
    if not time_control_filters:
        return list(games)
    return [game for game in games if game_matches_time_control(game, time_control_filters)]


def append_games_to_ndjson(file_path, games):
    """Append new games to an NDJSON file, one JSON object per line."""
    existing_urls = set()
    if os.path.exists(file_path):
        with open(file_path, "r", encoding="utf-8") as f:
            for line in f: # read the current data
                line = line.strip()
                if not line:
                    continue
                try:
                    existing = json.loads(line)
                except json.JSONDecodeError:
                    continue
                url = existing.get("url")
                if url:
                    existing_urls.add(url)

    appended = 0
    with open(file_path, "a", encoding="utf-8") as f:
        for game in games:
            if game.get("url") in existing_urls:
                continue
            f.write(json.dumps(game, ensure_ascii=False) + "\n")
            appended += 1
    return appended


def get_chess_games(username, start_date=None, end_date=None):
    """Fetches chess.com games for a user.

    Parameters:
    - username: Chess.com username to fetch games for.
    - start_date: Optional start date (YYYY-MM-DD) to filter game archives.
    - end_date: Optional end date (YYYY-MM-DD) to filter game archives.
    """
    # 1. Provide a clear User-Agent string to satisfy Chess.com rules
    headers = {
        "User-Agent": f"ChessDataFetcherApp/1.0 (contact: youremail@example.com)"
    }

    # 2. Get the list of all available monthly archive URLs for the player
    archive_url = f"https://api.chess.com/pub/player/{username}/games/archives"
    response = requests.get(archive_url, headers=headers)

    if response.status_code != 200:
        print(f"Error fetching archives: {response.status_code}")
        return []

    # The API returns an array of string URLs
    archives = response.json().get("archives", [])
    
    if start_date and end_date:
        # Convert to datetime objects for comparison
        start_dt = datetime.strptime(start_date, "%Y-%m-%d")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d")

        # Filter archives based on the date range
        def is_within_range(url):
            match = re.search(r"/(\d{4})/(\d{2})/?$", url)
            if match:
                year, month = int(match.group(1)), int(match.group(2))
                archive_start = datetime(year, month, 1)
                archive_end = datetime(year, month, calendar.monthrange(year, month)[1])
                return archive_start <= end_dt and archive_end >= start_dt
            return False

        target_archives = [url for url in archives if is_within_range(url)]
    else:
        target_archives = archives

    # 4. Iterate and download the games
    all_games = []
    for url in target_archives:
        print(f"Fetching games from: {url}")
        month_response = requests.get(url, headers=headers)

        if month_response.status_code == 200:
            month_data = month_response.json()
            all_games.extend(month_data.get("games", []))

    return all_games

USERNAME = "WhateverJY"  # Replace with any Chess.com username
# USERNAME = "AnishGiri"  # Replace with any Chess.com username
# USERNAME = "MagnusCarlsen"  # Replace with any Chess.com username
# USERNAME = "Oleksandr_Bortnyk"  # Replace with any Chess.com username
# USERNAME = "hexo29"  # Replace with any Chess.com username
# USERNAME = "xQcow1"  # Replace with any Chess.com username
# USERNAME = "levonaronian"  # Replace with any Chess.com username
# USERNAME = "KNVB"  # Replace with any Chess.com username
# USERNAME = "hansen"  # Replace with any Chess.com username
START_DATE = "2026-09-06"  # Optional: Set to None if not filtering by date
END_DATE = "2026-12-31"    # Optional: Set to None if not filtering by date
TIME_CONTROL = 'bullet'         # Optional: filter games by time control during analysis


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="Download public Chess.com games into a local NDJSON data file."
    )
    parser.add_argument("--username", default=USERNAME, help="Chess.com username to download.")
    parser.add_argument("--start-date", default=START_DATE, help="First archive date, YYYY-MM-DD.")
    parser.add_argument("--end-date", default=END_DATE, help="Last archive date, YYYY-MM-DD.")
    parser.add_argument("--output", help="Destination NDJSON path. Defaults to Data/Data_<username>_chess_games.json.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_arguments()

    current_games = get_chess_games(
        args.username,
        start_date=args.start_date,
        end_date=args.end_date,
    )
    if args.start_date and args.end_date:
        print(f"Retrieved {len(current_games)} games from {args.start_date} to {args.end_date}.")

    output_path = args.output or os.path.join("Data", f"Data_{args.username}_chess_games.json")
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    appended = append_games_to_ndjson(output_path, current_games)
    print(f"Appended {appended} new games to {output_path}.")

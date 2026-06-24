"""
IMDb Top 250 Movies Scraper
----------------------------
Scrapes title, year, rating, votes, rank, and runtime.
Handles pagination, data cleaning, and deduplication.
Saves to CSV with a timestamped filename.
"""

import requests
from bs4 import BeautifulSoup
import csv
import time
import re
import logging
from datetime import datetime
from dataclasses import dataclass, fields, asdict
from typing import Optional

# ── Config ────────────────────────────────────────────────────────────────────
BASE_URL = "https://www.imdb.com/chart/top/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}
REQUEST_DELAY = 1.5   # seconds between page requests (be polite)
OUTPUT_DIR = "."

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ── Data model ────────────────────────────────────────────────────────────────
@dataclass
class Movie:
    rank: int
    title: str
    year: int
    rating: float
    votes: int
    runtime_mins: Optional[int]
    imdb_url: str


# ── Cleaning helpers ──────────────────────────────────────────────────────────
def clean_title(raw: str) -> str:
    """Strip rank prefix like '1. ' and extra whitespace."""
    return re.sub(r"^\d+\.\s*", "", raw).strip()


def clean_year(raw: str) -> int:
    match = re.search(r"\d{4}", raw)
    return int(match.group()) if match else 0


def clean_votes(raw: str) -> int:
    """'(1,234,567)' → 1234567"""
    digits = re.sub(r"[^\d]", "", raw)
    return int(digits) if digits else 0


def clean_runtime(raw: str) -> Optional[int]:
    """'2h 22m' or '142 min' → minutes as int."""
    if not raw:
        return None
    hours = re.search(r"(\d+)\s*h", raw)
    mins = re.search(r"(\d+)\s*m", raw)
    total = 0
    if hours:
        total += int(hours.group(1)) * 60
    if mins:
        total += int(mins.group(1))
    return total if total else None


# ── Scraping ──────────────────────────────────────────────────────────────────
def fetch_page(url: str, session: requests.Session) -> BeautifulSoup:
    log.info(f"Fetching: {url}")
    response = session.get(url, headers=HEADERS, timeout=15)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


def parse_movies(soup: BeautifulSoup) -> list[Movie]:
    """Parse all movies from a Top 250 page."""
    movies = []

    # IMDb Top 250 uses a JSON blob embedded in the page (more reliable than HTML)
    script_tag = soup.find("script", {"id": "\\__NEXT_DATA__"}) or \
                 soup.find("script", id="__NEXT_DATA__")

    if script_tag:
        movies = _parse_from_json(script_tag.string)
        if movies:
            return movies

    # Fallback: parse HTML table rows
    log.info("JSON parse failed, falling back to HTML parsing...")
    movies = _parse_from_html(soup)
    return movies


def _parse_from_json(json_str: str) -> list[Movie]:
    import json
    try:
        data = json.loads(json_str)
        # Navigate to the chart items
        items = (
            data.get("props", {})
                .get("pageProps", {})
                .get("pageData", {})
                .get("chartTitles", {})
                .get("edges", [])
        )
        if not items:
            return []

        movies = []
        for i, edge in enumerate(items, start=1):
            node = edge.get("node", {})
            title = node.get("titleText", {}).get("text", "Unknown")
            year = node.get("releaseYear", {}).get("year", 0)
            rating_data = node.get("ratingsSummary", {})
            rating = rating_data.get("aggregateRating") or 0.0
            votes = rating_data.get("voteCount") or 0
            runtime_raw = node.get("runtime", {})
            runtime_mins = runtime_raw.get("seconds", 0) // 60 if runtime_raw else None
            imdb_id = node.get("id", "")
            url = f"https://www.imdb.com/title/{imdb_id}/" if imdb_id else BASE_URL

            movies.append(Movie(
                rank=i,
                title=clean_title(title),
                year=int(year),
                rating=float(rating),
                votes=int(votes),
                runtime_mins=runtime_mins or None,
                imdb_url=url,
            ))
        return movies
    except Exception as e:
        log.warning(f"JSON parsing error: {e}")
        return []


def _parse_from_html(soup: BeautifulSoup) -> list[Movie]:
    rows = soup.select("tbody.lister-list tr") or soup.select("li.ipc-metadata-list-summary-item")
    movies = []

    for i, row in enumerate(rows, start=1):
        try:
            # Try different selectors for title
            title_el = (
                row.select_one(".titleColumn a") or
                row.select_one("h3.ipc-title__text") or
                row.select_one("td.titleColumn a")
            )
            title = clean_title(title_el.get_text()) if title_el else "Unknown"

            year_el = (
                row.select_one(".titleColumn .secondaryInfo") or
                row.select_one("span.cli-title-metadata-item")
            )
            year = clean_year(year_el.get_text()) if year_el else 0

            rating_el = (
                row.select_one("td.ratingColumn strong") or
                row.select_one("span.ipc-rating-star--rating")
            )
            rating = float(rating_el.get_text().strip()) if rating_el else 0.0

            votes_el = row.select_one("td.ratingColumn strong")
            votes = clean_votes(votes_el.get("title", "0")) if votes_el else 0

            link_el = row.select_one("a[href*='/title/']")
            href = link_el["href"] if link_el else ""
            url = f"https://www.imdb.com{href.split('?')[0]}" if href else BASE_URL

            movies.append(Movie(
                rank=i,
                title=title,
                year=year,
                rating=rating,
                votes=votes,
                runtime_mins=None,
                imdb_url=url,
            ))
        except Exception as e:
            log.warning(f"Skipping row {i}: {e}")

    return movies


# ── Deduplication ─────────────────────────────────────────────────────────────
def deduplicate(movies: list[Movie]) -> list[Movie]:
    seen = set()
    unique = []
    for m in movies:
        key = (m.title.lower(), m.year)
        if key not in seen:
            seen.add(key)
            unique.append(m)
    before, after = len(movies), len(unique)
    if before != after:
        log.info(f"Deduplication: removed {before - after} duplicate(s).")
    return unique


# ── CSV export ────────────────────────────────────────────────────────────────
def save_to_csv(movies: list[Movie], filepath: str):
    if not movies:
        log.warning("No movies to save.")
        return

    fieldnames = [f.name for f in fields(Movie)]
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for m in movies:
            writer.writerow(asdict(m))

    log.info(f"Saved {len(movies)} movies → {filepath}")


# ── Main ──────────────────────────────────────────────────────────────────────
def scrape_imdb_top250() -> list[Movie]:
    session = requests.Session()
    all_movies: list[Movie] = []

    # IMDb Top 250 is a single page — no traditional pagination.
    # We fetch the main page; the JSON blob contains all 250 entries.
    # If IMDb ever splits it, this loop structure handles multiple pages.
    pages = [BASE_URL]

    for url in pages:
        try:
            soup = fetch_page(url, session)
            movies = parse_movies(soup)
            log.info(f"Parsed {len(movies)} movies from {url}")
            all_movies.extend(movies)
            time.sleep(REQUEST_DELAY)
        except requests.HTTPError as e:
            log.error(f"HTTP error on {url}: {e}")
        except Exception as e:
            log.error(f"Unexpected error on {url}: {e}")

    all_movies = deduplicate(all_movies)
    all_movies.sort(key=lambda m: m.rank)
    return all_movies


if __name__ == "__main__":
    log.info("Starting IMDb Top 250 scraper...")
    movies = scrape_imdb_top250()

    if movies:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = f"{OUTPUT_DIR}/imdb_top250_{timestamp}.csv"
        save_to_csv(movies, output_path)
        print(f"\n✅ Done! {len(movies)} movies saved to: {output_path}")
        print("\nTop 5 preview:")
        for m in movies[:5]:
            print(f"  #{m.rank} {m.title} ({m.year}) — ⭐ {m.rating} ({m.votes:,} votes)")
    else:
        print("❌ No movies scraped. IMDb may have blocked the request.")
        print("   Try adding a real browser User-Agent or use a VPN.")

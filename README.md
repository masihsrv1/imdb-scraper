# 🎬 IMDb Top 250 Scraper

Scrapes the full IMDb Top 250 movies list and saves to a timestamped CSV.

## Features

- ✅ Scrapes all 250 movies in one run
- ✅ Parses from IMDb's embedded JSON (fast & reliable)
- ✅ HTML fallback if JSON structure changes
- ✅ Data cleaning — titles, years, vote counts, runtimes
- ✅ Deduplication by `(title, year)` key
- ✅ Polite rate limiting (1.5s delay between requests)
- ✅ Timestamped CSV output

## Setup

```bash
pip install -r requirements.txt
python scraper.py
```

## Output

CSV file named `imdb_top250_YYYYMMDD_HHMMSS.csv` with columns:

| Column | Example |
|---|---|
| `rank` | 1 |
| `title` | The Shawshank Redemption |
| `year` | 1994 |
| `rating` | 9.3 |
| `votes` | 2847123 |
| `runtime_mins` | 142 |
| `imdb_url` | https://www.imdb.com/title/tt0111161/ |

## Notes

IMDb actively rate-limits bots. If you get blocked:
- Wait a few minutes and retry
- Use a VPN or rotate User-Agents
- Consider the [IMDb Datasets](https://datasets.imdbws.com/) for bulk data (free, official)

## Project Structure

```
imdb-scraper/
├── scraper.py       # Main scraper
├── requirements.txt
└── README.md
```

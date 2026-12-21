"""Collect upcoming Prime Video titles and write site/data/titles.json.

Sources:
  1. FilmVandaag.nl: dates for Prime Video in the Netherlands (required).
  2. TVmaze: new seasons further ahead, worldwide dates (optional extra).

If FilmVandaag cannot be read, the old file is kept and the script fails,
so GitHub reports the failed run.
"""

import json
import re
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

BASE_URL = "https://www.filmvandaag.nl"
NL_URL = BASE_URL + "/video-on-demand/amazon-prime-video/binnenkort-op-amazon-prime-video"
TVMAZE_URL = "https://api.tvmaze.com/schedule/full"
OUTPUT = Path(__file__).resolve().parent.parent / "site" / "data" / "titles.json"

MONTHS = {
    name: number
    for number, name in enumerate(
        "januari februari maart april mei juni juli augustus "
        "september oktober november december".split(),
        start=1,
    )
}


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "coming-up-tracker/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def parse_dutch_date(text):
    match = re.search(r"(\d{1,2}) ([a-z]+) (\d{4})", text.lower())
    if not match or match[2] not in MONTHS:
        return None
    return date(int(match[3]), MONTHS[match[2]], int(match[1]))


def clean(text):
    return re.sub(r"\s+", " ", text.replace("\u2060", "")).strip()


def parse_season(text):
    """Return (season, episodes) from e.g. 'Seizoen 3, aflevering 4 en 5'."""
    match = re.search(r"Seizoen (\d+)(?:, aflevering(?:en)? ([\d ,ent/m\-–]*\d))?", text)
    if not match:
        return None, None
    episodes = match[2]
    if episodes:
        episodes = episodes.replace("t/m", "to").replace(" en ", " and ")
    return int(match[1]), episodes


def is_premiere(kind, season, episodes, marked_new):
    """Films and season starts are premieres. Later weekly episodes are not."""
    if kind == "film" or marked_new:
        return True
    if season is None:
        return False
    return episodes is None or re.match(r"1\b", episodes) is not None


def parse_filmvandaag(html):
    soup = BeautifulSoup(html, "html.parser")
    titles = []
    for heading in soup.select("h3.is-list-heading"):
        day = parse_dutch_date(heading.get_text())
        items = heading.find_next_sibling("ul")
        if day is None or items is None:
            continue
        for item in items.select("li.item"):
            link = item.select_one("a.title")
            if link is None:
                continue
            name = re.sub(r"\s*\(\d{4}[^)]*\)$", "", clean(link.get_text()))
            kind = "film" if "is-movie" in item.get("class", []) else "series"
            content = clean(item.select_one(".item-content").get_text(" "))
            season, episodes = parse_season(content)
            rating_box = item.select_one(".rating span")
            rating = re.search(r"\d+[.,]\d", rating_box.get_text()) if rating_box else None
            poster = item.select_one(".image img")
            path = link["href"].split("?")[0]
            titles.append({
                "id": path.strip("/").split("-")[0],
                "title": name,
                "type": kind,
                "date": day.isoformat(),
                "season": season,
                "episodes": episodes,
                "premiere": is_premiere(kind, season, episodes, "Nieuw!" in content),
                "genres": [clean(a.get_text()) for a in item.select('.item-content a[href*="/zoek"]')
                           if clean(a.get_text()).islower()],
                "rating": float(rating[0].replace(",", ".")) if rating else None,
                "poster": urljoin(BASE_URL, poster["src"]) if poster and poster.get("src") else None,
                "link": BASE_URL + path,
                "confirmed_nl": True,
            })
    return titles


def parse_tvmaze(episodes, today):
    """Keep season starts on the worldwide Prime Video channel."""
    titles = []
    for episode in episodes:
        show = episode.get("_embedded", {}).get("show", {})
        channel = show.get("webChannel") or {}
        if channel.get("name") != "Prime Video" or channel.get("country"):
            continue
        if episode.get("number") != 1 or (episode.get("airdate") or "") < today.isoformat():
            continue
        season = episode.get("season")
        if season and season > 1900:  # yearly shows use the year as season
            season = None
        titles.append({
            "id": f"tvmaze/{show['id']}",
            "title": show["name"],
            "type": "series",
            "date": episode["airdate"],
            "season": season,
            "episodes": None,
            "premiere": True,
            "genres": [genre.lower() for genre in show.get("genres", [])],
            "rating": (show.get("rating") or {}).get("average"),
            "poster": (show.get("image") or {}).get("medium"),
            "link": show["url"],
            "confirmed_nl": False,
        })
    return titles


def name_key(name):
    return re.sub(r"[\W_]+", "", name.casefold())


def merge(dutch, worldwide):
    """The Dutch list wins. Add worldwide titles it does not have yet."""
    known = {(name_key(t["title"]), t["season"]) for t in dutch}
    extra = [t for t in worldwide if (name_key(t["title"]), t["season"]) not in known]
    return sorted(dutch + extra, key=lambda t: (t["date"], t["title"]))


def main():
    today = datetime.now(ZoneInfo("Europe/Amsterdam")).date()
    dutch = [t for t in parse_filmvandaag(fetch(NL_URL)) if t["date"] >= today.isoformat()]
    if not dutch:
        sys.exit("No titles found on FilmVandaag. The page may have changed. Old list kept.")

    try:
        worldwide = parse_tvmaze(json.loads(fetch(TVMAZE_URL)), today)
    except Exception as error:  # the extra source must never stop the update
        print(f"::warning::TVmaze skipped: {error}")
        worldwide = []

    titles = merge(dutch, worldwide)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps({
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "titles": titles,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Saved {len(titles)} titles ({len(dutch)} from the Dutch list).")


if __name__ == "__main__":
    main()

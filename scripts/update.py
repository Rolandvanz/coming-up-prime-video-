"""Collect upcoming Prime Video titles and write site/data/titles.json.

Sources, most trusted first:
  1. FilmVandaag.nl: dates for the Netherlands.
  2. Wikipedia: worldwide dates of Prime Video films.
  3. TVmaze: worldwide dates of Prime Video series.

Every source may fail. Then its titles from the last good day are kept, and
the other sources still update. Only Python itself is needed, no packages.
"""

import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

OUTPUT = Path(__file__).resolve().parent.parent / "site" / "data" / "titles.json"

NL_SITE = "https://www.filmvandaag.nl"
NL_PRIME = NL_SITE + "/video-on-demand/amazon-prime-video/"
WIKIPEDIA_PAGE = "List_of_Amazon_Prime_Video_original_films"
WIKIPEDIA_URL = ("https://en.wikipedia.org/w/api.php?action=parse&prop=text&format=json"
                 "&formatversion=2&redirects=1&page=" + WIKIPEDIA_PAGE)
TVMAZE_URL = "https://api.tvmaze.com/schedule/full"

DUTCH_MONTHS = ("januari februari maart april mei juni juli augustus "
                "september oktober november december").split()
ENGLISH_MONTHS = ("january february march april may june july august "
                  "september october november december").split()

# FilmVandaag looks about five weeks ahead. Inside that period it is complete.
NL_PERIOD = timedelta(days=35)

# Look again after this many days when there was no proof for the Netherlands.
CHECK_AGAIN = 7

# Read at most this many extra pages per run for descriptions.
MAX_DESCRIPTIONS = 40

# Two sources may give a new episode a slightly different day.
SAME_EPISODE = timedelta(days=2)

# One title in the list has less text than this. It stops the last title from
# swallowing the bottom of the page.
ITEM_LENGTH = 800


# ---------- helpers ----------

def fetch(url, tries=4):
    """Download a page. Wait and try again when the site is busy."""
    request = urllib.request.Request(url, headers={"User-Agent": "coming-up-tracker/1.0"})
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError) as error:
            gone = isinstance(error, urllib.error.HTTPError) and error.code in (401, 403, 404, 410)
            if gone or attempt == tries:
                raise
            time.sleep(5 * attempt)


def clean(text):
    return re.sub(r"\s+", " ", text.replace("\u2060", "")).strip()


def name_key(name):
    """'Tempête!' and 'tempete' give the same key."""
    plain = unicodedata.normalize("NFKD", name.casefold())
    return "".join(c for c in plain if c.isalnum())


def shorten(text, limit=300):
    """Keep whole sentences up to the limit, or cut at a word."""
    text = clean(text)
    if len(text) <= limit:
        return text or None
    end = max(text.rfind(mark, 0, limit) for mark in (". ", "! ", "? "))
    if end > 60:
        return text[:end + 1]
    return text[:limit].rsplit(" ", 1)[0] + "…"


def make_date(year, month, day):
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def find_date(text):
    """Find a full date in Dutch, English or number style."""
    text = text.lower()
    if m := re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", text):
        return make_date(m[1], m[2], m[3])
    if m := re.search(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", text):
        return make_date(m[3], m[2], m[1])
    if (m := re.search(r"\b(\d{1,2}) ([a-z]+) (\d{4})\b", text)) and m[2] in DUTCH_MONTHS:
        return make_date(m[3], DUTCH_MONTHS.index(m[2]) + 1, m[1])
    if (m := re.search(r"\b([a-z]+) (\d{1,2}), (\d{4})\b", text)) and m[1] in ENGLISH_MONTHS:
        return make_date(m[3], ENGLISH_MONTHS.index(m[1]) + 1, m[2])
    return None


def make_title(source, **values):
    title = {
        "source": source, "id": None, "title": None, "type": None, "date": None,
        "season": None, "episodes": None, "premiere": True, "genres": [],
        "rating": None, "poster": None, "year": None, "about": {},
        "link": None,
        # "date": Dutch date known. "coming": comes to NL, Dutch date not known yet.
        # None: no proof that it comes to NL.
        "nl": None,
    }
    title.update(values)
    return title


# ---------- FilmVandaag ----------

class PageReader(HTMLParser):
    """Turn a page into a flat list of texts, links and images.

    The look of the page (boxes, class names, headings) is ignored on
    purpose, so a new design does not break the reader.
    """

    def __init__(self, page):
        super().__init__()
        self.parts = []  # (kind, text, address)
        self.link = None
        self.link_text = ""
        self.hidden = 0
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self.hidden += 1
        elif tag == "a":
            self.end_link()
            self.link = attrs.get("href") or ""
            self.parts.append(("open", "", self.link))
        elif tag == "img":
            address = attrs.get("src") or attrs.get("data-src") or ""
            self.parts.append(("image", clean(attrs.get("alt") or ""), address))
        elif tag == "time" and attrs.get("datetime"):
            self.parts.append(("text", attrs["datetime"], ""))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        elif tag == "a":
            self.end_link()

    def handle_data(self, data):
        if self.hidden:
            return
        if self.link is not None:
            self.link_text += data
        elif clean(data):
            self.parts.append(("text", clean(data), ""))

    def end_link(self):
        if self.link is not None:
            self.parts.append(("link", clean(self.link_text), self.link))
        self.link, self.link_text = None, ""


def title_path(address):
    """'/film/149241-spa-weekend/online-kijken' gives ('film', '149241', 'spa-weekend')."""
    parts = urlsplit(address)
    if parts.netloc and not parts.netloc.endswith("filmvandaag.nl"):
        return None
    match = re.match(r"/(film|serie)/(\d+)-([^/]+)", parts.path)
    return match.groups() if match else None


def parse_season(text):
    """Return (season, episodes) from e.g. 'Seizoen 3, aflevering 4 en 5'."""
    match = re.search(r"Seizoen (\d+)(?:,? afl(?:evering(?:en)?|\.) ([\d ,ent/m\-–]*\d))?", text, re.I)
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


def parse_filmvandaag(page):
    """Read top to bottom: a date, then the titles that belong to that date."""
    groups = []
    day = group = None
    for kind, text, address in PageReader(page).parts:
        if kind == "text" and len(text) <= 60 and (found := find_date(text)):
            day, group = found, None
            continue
        path = title_path(address) if kind in ("open", "link") else None
        if path and day and (group is None or group["path"] != path):
            group = {"path": path, "day": day, "parts": [], "length": 0}
            groups.append(group)
        if group and group["length"] < ITEM_LENGTH:
            group["parts"].append((kind, text, address))
            group["length"] += len(text)
    return [title for group in groups if (title := read_group(**group))]


def read_group(path, day, parts, length):
    # Items in the list say where to watch. Loose tips beside the list do not.
    if not any("Prime Video" in text for _, text, _ in parts):
        return None
    section, number, slug = path
    name = None
    for kind, text, address in parts:
        if kind != "link" or title_path(address) != path:
            continue
        without_year = re.sub(r"\s*\(\d{4}[^)]*\)$", "", text)
        if without_year and (without_year != text or name_key(without_year) == name_key(slug)):
            name = without_year
            break
    if name is None:
        return None  # a loose link, not an item in the list
    years = [m[1] for part, text, _ in parts if part == "link" and (m := re.search(r"\((\d{4})[^)]*\)$", text))]

    kind = "film" if section == "film" else "series"
    season, episodes = None, None
    if kind == "series":
        season, episodes = parse_season(" ".join(text for _, text, _ in parts))
    ratings = [text for part, text, _ in parts
               if part == "text" and re.fullmatch(r"(10|\d)[.,]\d", text)]
    # The poster has the number of the title in its address, or its name as text.
    posters = [address for part, text, address in parts
               if part == "image" and address and (number in address or text.startswith(name))]
    # The first long text in an item is the description.
    texts = [text.lstrip("•·-– ") for part, text, _ in parts if part == "text"]
    about = next((text for text in texts if len(text) >= 40), "")
    return make_title(
        "filmvandaag",
        id=f"{section}/{number}",
        title=name,
        type=kind,
        date=day.isoformat(),
        season=season,
        episodes=episodes,
        premiere=is_premiere(kind, season, episodes, any("Nieuw!" in text for _, text, _ in parts)),
        genres=[text for part, text, address in parts
                if part == "link" and "/zoek" in address and text.islower()],
        rating=float(ratings[0].replace(",", ".")) if ratings else None,
        poster=urljoin(NL_SITE, posters[0]) if posters else None,
        year=int(years[0]) if years else None,
        about={"nl": shorten(about)} if about else {},
        link=f"{NL_SITE}/{section}/{number}-{slug}",
        nl="date",
    )


def load_filmvandaag(today):
    """Three pages have the same kind of list, so one may disappear."""
    next_month = (today.replace(day=1) + timedelta(days=32))
    pages = ["binnenkort-op-amazon-prime-video", f"{today:%m-%Y}", f"{next_month:%m-%Y}"]
    found = {}
    for page in pages:
        try:
            titles = parse_filmvandaag(fetch(NL_PRIME + page))
        except Exception as error:
            print(f"::warning::FilmVandaag page {page} skipped: {error}")
            continue
        for title in titles:
            found.setdefault((title["id"], title["date"]), title)
    return list(found.values())


# ---------- proof that a worldwide title comes to the Netherlands ----------

def find_pages(title, sitemap):
    """Find the FilmVandaag pages with exactly this name, newest first."""
    section = "film" if title["type"] == "film" else "serie"
    pages = [(int(number), slug) for number, slug in re.findall(rf"/{section}/(\d+)-([^/<]+)/", sitemap)
             if name_key(slug) == name_key(title["title"])]
    return [f"{NL_SITE}/{section}/{number}-{slug}" for number, slug in sorted(set(pages), reverse=True)]


def find_description(page):
    """The first long text on a FilmVandaag title page is the description."""
    for part, text, _ in PageReader(page).parts:
        if part == "text" and len(text) >= 60 and not text.startswith("Alternatieve titel"):
            return shorten(text)
    return None


def add_descriptions(titles):
    """Read the page of a title when the list had no description."""
    missing = [t for t in titles if not t["about"]]
    for title in missing[:MAX_DESCRIPTIONS]:
        try:
            time.sleep(1)  # be polite to the site
            about = find_description(fetch(title["link"]))
        except Exception as error:
            print(f"::warning::Descriptions stopped early: {error}")
            return
        if about:
            title["about"] = {"nl": about}


def says_coming(title, page):
    """Does this Dutch page say the title is coming to Prime Video?"""
    text = clean(" ".join(text for _, text, _ in PageReader(page).parts))
    if re.search(r"is (?:vanaf [\w ]{1,30} |binnenkort )te zien (?:op|bij|via) (?:Amazon )?Prime Video", text):
        return True
    # New seasons and episodes come to the place that has the older ones.
    return ((title["season"] or 0) > 1 or not title["premiere"]) and re.search(r"Prime Video \(\d+ seizoen", text) is not None


def check_title(title, sitemap):
    """Return the address and poster of the Dutch page that gives proof, or None."""
    last_part = "/online-kijken" if title["type"] == "film" else "/nieuw-seizoen"
    for address in find_pages(title, sitemap)[:2]:
        time.sleep(1)  # be polite to the site
        page = fetch(address + last_part)
        if says_coming(title, page):
            number = re.search(r"/(\d+)-", address)[1]
            poster = next((a for part, _, a in PageReader(page).parts
                           if part == "image" and f"/{number}." in a), None)
            time.sleep(1)
            return {"link": address, "poster": poster, "about": find_description(fetch(address))}
    return None


def add_proof(titles, proof, today):
    """Mark worldwide titles that are coming to the Netherlands.

    Answers are remembered in `proof`, so most days need no extra downloads.
    """
    proof = {t["id"]: proof[t["id"]] for t in titles if t["id"] in proof}
    sitemaps = {}
    try:
        for title in titles:
            known = proof.get(title["id"])
            if known and known["page"] and "about" in known["page"]:
                continue
            again = (today - timedelta(days=CHECK_AGAIN)).isoformat()
            if known and not known["page"] and known["checked"] > again:
                continue
            name = "online-kijken" if title["type"] == "film" else "nieuw-seizoen"
            if name not in sitemaps:
                sitemaps[name] = fetch(f"{NL_SITE}/sitemaps/{name}")
            proof[title["id"]] = {"checked": today.isoformat(), "page": check_title(title, sitemaps[name])}
    except Exception as error:
        print(f"::warning::Check for the Netherlands stopped early: {error}")
    for title in titles:
        page = proof.get(title["id"], {}).get("page")
        title["nl"] = "coming" if page else None
        if page:
            title["link"] = page["link"]
            title["poster"] = title["poster"] or page["poster"]
            if page.get("about"):
                title["about"] = {**title["about"], "nl": page["about"]}
    return proof


# ---------- Wikipedia ----------

class TableReader(HTMLParser):
    """Collect the text of every table row."""

    def __init__(self, page):
        super().__init__()
        self.rows = []
        self.in_cell = False
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
            self.in_cell = False
        elif tag in ("td", "th") and self.rows:
            self.rows[-1].append("")
            self.in_cell = True

    def handle_endtag(self, tag):
        if tag in ("td", "th", "tr", "table"):
            self.in_cell = False

    def handle_data(self, data):
        if self.in_cell:
            self.rows[-1][-1] += data


GENRE_WORDS = {
    "action": "action", "adventure": "adventure", "animat": "animation", "comedy": "comedy",
    "crime": "crime", "documentary": "documentary", "drama": "drama", "fantasy": "fantasy",
    "horror": "horror", "music": "music", "mystery": "mystery", "roman": "romance",
    "science fiction": "science-fiction", "thriller": "thriller", "war": "war",
}


def parse_wikipedia(page):
    titles = []
    for row in TableReader(page).rows:
        cells = [clean(re.sub(r"\[[^\]]*\]", "", cell)) for cell in row]
        day = next((found for cell in cells[1:] if (found := find_date(cell))), None)
        if day is None or not cells[0]:
            continue
        titles.append(make_title(
            "wikipedia",
            id=f"wikipedia/{name_key(cells[0])}",
            title=cells[0],
            type="film",
            date=day.isoformat(),
            genres=[genre for word, genre in GENRE_WORDS.items()
                    if any(re.search(rf"\b{word}", cell.lower()) for cell in cells[1:2])],
            link="https://en.wikipedia.org/wiki/" + WIKIPEDIA_PAGE,
        ))
    return titles


def load_wikipedia(today):
    return parse_wikipedia(json.loads(fetch(WIKIPEDIA_URL))["parse"]["text"])


# ---------- TVmaze ----------

def parse_tvmaze(episodes):
    """Read all new episodes on the worldwide Prime Video channel, one title per day."""
    days = {}
    for episode in episodes:
        show = episode.get("_embedded", {}).get("show", {})
        channel = show.get("webChannel") or {}
        if channel.get("name") != "Prime Video" or channel.get("country"):
            continue
        if not episode.get("number") or not episode.get("airdate"):
            continue
        key = (show["id"], episode["airdate"], episode.get("season"))
        days.setdefault(key, (show, []))[1].append(episode["number"])

    titles = []
    for (_, day, season), (show, numbers) in days.items():
        numbers.sort()
        starts = numbers[0] == 1
        if len(numbers) > 2:
            text = f"{numbers[0]} to {numbers[-1]}"
        else:
            text = " and ".join(map(str, numbers))
        about = shorten(html.unescape(re.sub(r"<[^>]+>", " ", show.get("summary") or "")))
        titles.append(make_title(
            "tvmaze",
            id=f"tvmaze/{show['id']}",
            title=show["name"],
            type="series",
            date=day,
            season=None if season and season > 1900 else season,  # yearly shows use the year
            episodes=None if starts else text,
            premiere=starts,
            genres=[genre.lower() for genre in show.get("genres", [])],
            rating=(show.get("rating") or {}).get("average"),
            poster=(show.get("image") or {}).get("medium"),
            about={"en": about} if about else {},
            link=show["url"],
        ))
    return titles


def load_tvmaze(today):
    return parse_tvmaze(json.loads(fetch(TVMAZE_URL)))


# ---------- put it together ----------

LOADERS = {
    "filmvandaag": load_filmvandaag,
    "wikipedia": load_wikipedia,
    "tvmaze": load_tvmaze,
}


def refresh(name, load, old, today):
    """Return (titles, worked). Keep the old titles when a source fails."""
    kept = [t for t in old if t.get("source") == name and t["date"] >= today.isoformat()]
    try:
        titles = [t for t in load(today) if t["date"] >= today.isoformat()]
    except Exception as error:
        print(f"::warning::{name} failed, old titles kept: {error}")
        return kept, False
    # Far fewer titles than yesterday means the page is probably broken.
    if not titles or len(titles) < len(kept) * 0.3:
        print(f"::warning::{name} gave only {len(titles)} titles, {len(kept)} old titles kept.")
        return kept, False
    print(f"{name}: {len(titles)} titles.")
    # On the day itself FilmVandaag shows less detail. Then use what we knew.
    known = {(t["id"], t["date"]): t for t in kept if t.get("about")}
    titles = [t if t["about"] else known.get((t["id"], t["date"]), t) for t in titles]
    return titles, True


def merge(found, dutch_ok, today):
    """The Dutch dates win. The other sources add what is not in the Dutch list."""
    result = list(found["filmvandaag"])
    seasons = {(name_key(t["title"]), t["season"]) for t in result if t["premiere"]}
    days = {}
    for title in result:
        days.setdefault(name_key(title["title"]), []).append(date.fromisoformat(title["date"]))
    # Films can have another name in the Dutch list. So only add films after that period.
    films_from = ""
    if dutch_ok:
        films_from = min(max(t["date"] for t in result), (today + NL_PERIOD).isoformat())

    worldwide = [t for name, titles in found.items() if name != "filmvandaag" for t in titles]
    for title in worldwide:
        name, day = name_key(title["title"]), date.fromisoformat(title["date"])
        if title["type"] == "film" and title["date"] <= films_from:
            continue
        if title["premiere"] and (name, title["season"]) in seasons:
            continue
        if any(abs(day - other) <= SAME_EPISODE for other in days.get(name, [])):
            continue
        if title["premiere"]:
            seasons.add((name, title["season"]))
        result.append(title)
    return sorted(result, key=lambda t: (t["date"], t["title"]))


def update(old, loaders, now):
    today = now.astimezone(ZoneInfo("Europe/Amsterdam")).date()
    stamp = now.isoformat(timespec="seconds")
    found, updated = {}, dict(old.get("updated_by_source", {}))
    dutch_ok = False
    # All titles of the last run are kept, also those the merge left out.
    old_titles = old.get("all_titles", [])
    for name, load in loaders.items():
        found[name], worked = refresh(name, load, old_titles, today)
        if worked:
            updated[name] = stamp
        if name == "filmvandaag":
            dutch_ok = worked
    worldwide = [t for name in loaders if name != "filmvandaag" for t in found[name]]
    add_descriptions(found["filmvandaag"])
    proof = add_proof(worldwide, old.get("nl_proof", {}), today)
    return {
        "checked": stamp,
        "updated_by_source": updated,
        "titles": merge(found, dutch_ok, today),
        "nl_proof": proof,
        "all_titles": [t for name in loaders for t in found[name]],
    }


def main():
    try:
        old = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    new = update(old, LOADERS, datetime.now(timezone.utc))
    if not new["titles"]:
        sys.exit("No titles at all. The old file is kept.")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Saved {len(new['titles'])} titles.")


if __name__ == "__main__":
    main()

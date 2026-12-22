import contextlib
import io
import sys
import unittest
import unittest.mock
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import update

NOW = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)

ITEM = """<li class="item"><div class="image"><a href="{href}"><div>Film</div><img src="https://static.filmvandaag.nl/covers/{href}.jpg?v=1" alt="x"></a></div>
<div class="rating"><span title="3.769 stemmen"><img src="/imdb.png" alt="IMDb"> 5.1</span></div>
<div class="item-content"><h4><a class="title" href="{href}">{title}</a></h4>
<div><a href="/zoek?genre=1">komedie</a> • <a href="/zoek?q=x">Tyler Conklin</a></div><div>{extra}</div></div>
<div class="sub"><a href="{href}/online-kijken">Kijk op Prime Video</a> • Drie vrienden gaan op een spaweekend dat uit de hand loopt.</div></li>"""


def page(*items):
    return ('<h3 class="is-list-heading">Woensdag 6 januari 2027</h3><ul class="item-list">'
            + "".join(ITEM.format(href=h, title=t, extra=e) for h, t, e in items) + "</ul>")


def title(name, day, source, **values):
    return update.make_title(source, id=name, title=name, date=day, type="film",
                             nl="date" if source == "filmvandaag" else None, **values)


def fails(today):
    raise OSError("site is down")


def run(old, **loaders):
    with contextlib.redirect_stdout(io.StringIO()):
        with unittest.mock.patch.object(update, "fetch", side_effect=OSError("no internet in tests")), \
                unittest.mock.patch.object(update.time, "sleep"):
            return update.update(old, loaders, NOW)


def names(result):
    return [t["title"] for t in result["titles"]]


class FilmVandaagTest(unittest.TestCase):
    def test_film(self):
        [film] = update.parse_filmvandaag(page(("/film/123-spa-weekend", "Spa Weekend (2026)", "Nieuw!")))
        self.assertEqual((film["id"], film["title"], film["date"], film["rating"]),
                         ("film/123", "Spa Weekend", "2027-01-06", 5.1))
        self.assertEqual(film["genres"], ["komedie"])
        self.assertIn("/film/123", film["poster"])
        self.assertTrue(film["premiere"])
        self.assertEqual(film["about"], {"nl": "Drie vrienden gaan op een spaweekend dat uit de hand loopt."})
        self.assertEqual(film["year"], 2026)

    def test_long_text_is_cut_after_a_sentence(self):
        self.assertEqual(update.shorten("Word " * 20 + "end. " + "more " * 80), "Word " * 20 + "end.")
        self.assertLessEqual(len(update.shorten("word " * 200)), 301)
        self.assertIsNone(update.shorten(""))

    def test_series_premieres(self):
        cases = {
            "Seizoen 3": (3, None, True),
            "Seizoen 3, aflevering 1": (3, "1", True),
            "Seizoen 3, aflevering 1 t/m 3": (3, "1 to 3", True),
            "Seizoen 3, aflevering 4 en 5": (3, "4 and 5", False),
            "Seizoen 1, aflevering 11": (1, "11", False),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                [show] = update.parse_filmvandaag(page(("/serie/2-show", "Show (2024\u2060–)", text)))
                self.assertEqual(show["title"], "Show")
                self.assertEqual((show["season"], show["episodes"], show["premiere"]), expected)

    def test_new_design_still_works(self):
        html = page(("/film/1-tempete", "Tempête", ""), ("/serie/2-show", "Show (2024–)", "Seizoen 2"))
        for old, new in {"h3": "section", "h4": "b", "ul": "div", "li": "article", "class=": "data-x="}.items():
            html = html.replace(f"<{old}", f"<{new}").replace(f"</{old}>", f"</{new}>").replace(old, new)
        found = update.parse_filmvandaag(html)
        self.assertEqual([(t["title"], t["season"], t["date"]) for t in found],
                         [("Tempête", None, "2027-01-06"), ("Show", 2, "2027-01-06")])

    def test_loose_links_are_ignored(self):
        html = page(("/film/1-spa", "Spa (2026)", "")) + (
            '<p>21 december 2026</p><a href="/film/9-tip">Tip (2020)</a>')
        self.assertEqual([t["title"] for t in update.parse_filmvandaag(html)], ["Spa"])

    def test_date_styles(self):
        for text in ("Woensdag 6 januari 2027", "Vanaf vandaag (06-01-2027)", "2027-01-06", "January 6, 2027"):
            self.assertEqual(update.find_date(text), date(2027, 1, 6), text)
        self.assertIsNone(update.find_date("99-99-2027"))


class BackupSourcesTest(unittest.TestCase):
    def test_wikipedia(self):
        found = update.parse_wikipedia(
            "<table><tr><th>Title</th><th>Release date</th></tr>"
            "<tr><th><i><a>Road House 2</a></i><sup>[1]</sup></th><td>Action comedy</td><td>March 31, 2027</td></tr>"
            "<tr><th>Phoolan</th><td>Drama</td><td>TBA</td></tr></table>")
        self.assertEqual([(t["title"], t["date"], t["genres"]) for t in found],
                         [("Road House 2", "2027-03-31", ["action", "comedy"])])

    def test_tvmaze(self):
        def episode(name, number=1, season=1, channel="Prime Video", country=None):
            return {"airdate": "2027-03-01", "season": season, "number": number, "_embedded": {"show": {
                "id": name, "name": name, "summary": "<p><b>Tom</b> &amp; Jo.</p>", "url": "https://www.tvmaze.com/shows/9",
                "webChannel": {"name": channel, "country": country}}}}
        found = update.parse_tvmaze([
            episode("Start"), episode("Late", number=2), episode("Yearly", season=2027),
            episode("Other", channel="Netflix"), episode("Abroad", country={"code": "IN"})])
        self.assertEqual([(t["title"], t["season"], t["premiere"]) for t in found],
                         [("Start", 1, True), ("Late", 1, False), ("Yearly", None, True)])
        self.assertEqual(found[0]["about"], {"en": "Tom & Jo."})

    def test_tvmaze_joins_episodes_of_one_day(self):
        def episode(number):
            return {"airdate": "2026-12-23", "season": 3, "number": number, "_embedded": {"show": {
                "id": 1, "name": "Maxton Hall", "url": "", "webChannel": {"name": "Prime Video"}}}}
        [title] = update.parse_tvmaze([episode(6), episode(5)])
        self.assertEqual((title["episodes"], title["premiere"]), ("5 and 6", False))
        [title] = update.parse_tvmaze([episode(5), episode(6), episode(7)])
        self.assertEqual(title["episodes"], "5 to 7")


class ProofTest(unittest.TestCase):
    SITEMAP = ("<loc>https://www.filmvandaag.nl/film/1-voltron/online-kijken</loc>"
               "<loc>https://www.filmvandaag.nl/film/2-voltron-legends/online-kijken</loc>"
               "<loc>https://www.filmvandaag.nl/film/3-old-film/online-kijken</loc>")

    def check(self, name, page, **values):
        item = title(name, "2027-05-05", "wikipedia", **values)
        with unittest.mock.patch.object(update, "fetch", side_effect=[self.SITEMAP, page, "<p>" + "Een verhaal. " * 6 + "</p>"]) as fetch, \
                unittest.mock.patch.object(update.time, "sleep"):
            proof = update.add_proof([item], {}, NOW.date())
        # The answer is remembered: a second run downloads nothing.
        with unittest.mock.patch.object(update, "fetch", side_effect=AssertionError):
            update.add_proof([item], proof, NOW.date())
        return item, fetch.call_count

    def test_coming(self):
        item, _ = self.check("Voltron", "<p>De film is binnenkort te zien op <a>Amazon Prime Video</a></p>")
        self.assertEqual((item["nl"], item["link"]), ("coming", "https://www.filmvandaag.nl/film/1-voltron"))
        self.assertTrue(item["about"]["nl"].startswith("Een verhaal."))

    def test_other_service_or_no_page(self):
        item, _ = self.check("Old Film", "<p>is binnenkort te zien op Netflix</p><a>Prime Video</a>")
        self.assertIsNone(item["nl"])
        item, downloads = self.check("Unknown", "")
        self.assertEqual((item["nl"], downloads), (None, 1))

    def test_new_season_follows_older_seasons(self):
        page = "<p>Te zien op Prime Video (4 seizoenen)</p>"
        self.assertTrue(update.says_coming({"season": 5, "premiere": True}, page))
        self.assertTrue(update.says_coming({"season": 1, "premiere": False}, page))
        self.assertFalse(update.says_coming({"season": 1, "premiere": True}, page))


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.dutch = [title("Dutch 1", "2027-01-06", "filmvandaag"), title("Dutch 2", "2027-01-20", "filmvandaag")]
        self.world = [title("Dutch 1", "2027-01-06", "wikipedia"), title("Early", "2027-01-10", "wikipedia"),
                      title("Later", "2027-03-31", "wikipedia")]
        self.good = {"filmvandaag": lambda today: self.dutch, "wikipedia": lambda today: self.world}

    def test_worldwide_titles_only_after_the_dutch_dates(self):
        self.assertEqual(names(run({}, **self.good)), ["Dutch 1", "Dutch 2", "Later"])

    def test_running_series_are_added_once(self):
        dutch = [title("Beast Games", "2026-12-22", "filmvandaag", premiere=False)]
        world = [title("Beast Games", "2026-12-23", "tvmaze", premiere=False, season=3),
                 title("Maxton Hall", "2026-12-23", "tvmaze", premiere=False, season=3)]
        for item in dutch + world:
            item["type"] = "series"
        result = run({}, filmvandaag=lambda today: dutch, tvmaze=lambda today: world)
        self.assertEqual(names(result), ["Beast Games", "Maxton Hall"])

    def test_dutch_site_down(self):
        old = run({}, **self.good)
        result = run(old, filmvandaag=fails, wikipedia=self.good["wikipedia"])
        self.assertEqual(names(result), ["Dutch 1", "Early", "Dutch 2", "Later"])
        self.assertEqual(names(run({}, filmvandaag=fails, wikipedia=self.good["wikipedia"])),
                         ["Dutch 1", "Early", "Later"])

    def test_details_are_remembered(self):
        full = title("Show", "2026-12-21", "filmvandaag", season=2, about={"nl": "A story."})
        short = title("Show", "2026-12-21", "filmvandaag")
        result = run(run({}, filmvandaag=lambda today: [full]), filmvandaag=lambda today: [short])
        self.assertEqual((result["titles"][0]["season"], result["titles"][0]["about"]), (2, {"nl": "A story."}))

    def test_everything_down_keeps_the_list(self):
        old = run({}, **self.good)
        old["updated_by_source"] = {"filmvandaag": "before"}
        result = run(old, filmvandaag=fails, wikipedia=fails)
        self.assertIn("Dutch 2", names(result))
        self.assertIn("Later", names(result))
        self.assertEqual(result["updated_by_source"], {"filmvandaag": "before"})

    def test_broken_page_with_few_titles_is_not_trusted(self):
        many = [title(f"Film {n}", "2027-01-06", "filmvandaag") for n in range(10)]
        old = run({}, filmvandaag=lambda today: many, wikipedia=fails)
        result = run(old, filmvandaag=lambda today: many[:1], wikipedia=fails)
        self.assertEqual(len(result["titles"]), 10)


if __name__ == "__main__":
    unittest.main()

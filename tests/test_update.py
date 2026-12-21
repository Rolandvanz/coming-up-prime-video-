import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import update

ITEM = """<li class="item {cls}"><div class="image"><a href="{href}"><img src="https://static.filmvandaag.nl/x.jpg?v=1"></a></div>
<div class="rating"><span title="3.769 stemmen"><img> 5.1</span></div>
<div class="item-content"><h4><a class="title" href="{href}">{title}</a></h4>
<div><a href="/zoek?genre=1">komedie</a> • <a href="/zoek?q=x">Tyler Conklin</a></div><div>{extra}</div></div>
<div class="sub">text</div></li>"""


def page(*items):
    return ('<h3 class="is-list-heading">Woensdag 6 januari 2027</h3><h4>titels</h4><ul class="item-list">'
            + "".join(ITEM.format(cls=c, href=h, title=t, extra=e) for c, h, t, e in items) + "</ul>")


class UpdateTest(unittest.TestCase):
    def test_film(self):
        [film] = update.parse_filmvandaag(page(("is-movie", "/film/1-spa", "Spa (2026)", "Nieuw!")))
        self.assertEqual((film["id"], film["title"], film["date"], film["rating"]),
                         ("film/1", "Spa", "2027-01-06", 5.1))
        self.assertEqual(film["genres"], ["komedie"])
        self.assertTrue(film["premiere"])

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
                [show] = update.parse_filmvandaag(
                    page(("is-show", "/serie/2-x", "Show (2024\u2060–)", text)))
                self.assertEqual(show["title"], "Show")
                self.assertEqual((show["season"], show["episodes"], show["premiere"]), expected)

    def test_changed_page_gives_nothing(self):
        self.assertEqual(update.parse_filmvandaag("<html><p>hello</p></html>"), [])

    def test_tvmaze_filter_and_merge(self):
        def episode(name, number=1, channel="Prime Video", country=None):
            return {"airdate": "2027-03-01", "season": 1, "number": number, "_embedded": {"show": {
                "id": 9, "name": name, "url": "https://www.tvmaze.com/shows/9",
                "webChannel": {"name": channel, "country": country}}}}
        found = update.parse_tvmaze(
            [episode("Baywatch"), episode("New!"), episode("Late", number=2),
             episode("Other", channel="Netflix"), episode("Abroad", country={"code": "IN"})],
            date(2026, 12, 21))
        self.assertEqual([t["title"] for t in found], ["Baywatch", "New!"])
        dutch = [{"title": "Baywatch", "season": 1, "date": "2027-01-07"}]
        self.assertEqual([t["title"] for t in update.merge(dutch, found)], ["Baywatch", "New!"])


if __name__ == "__main__":
    unittest.main()

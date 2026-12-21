# Coming Up on Prime Video

A simple page that shows what is coming to Prime Video in the Netherlands.

- The list updates itself every morning. No AI and no code changes needed.
- **My list** keeps the titles you like. It is saved in your own browser.
- **Remind me** puts a reminder in Google Calendar.

## How it works

1. GitHub runs `scripts/update.py` every day (`.github/workflows/update.yml`).
2. The script reads the Dutch dates from [FilmVandaag.nl](https://www.filmvandaag.nl/video-on-demand/amazon-prime-video/binnenkort-op-amazon-prime-video) and later worldwide dates from [TVmaze](https://www.tvmaze.com/api).
3. It saves them in `site/data/titles.json`. The page in `site/` shows them.

If FilmVandaag changes its page, the old list stays and the GitHub run fails.
The page also warns when the list is 3 or more days old.

## Run it yourself

```
pip install -r requirements.txt
python -m unittest discover tests
python scripts/update.py
python -m http.server --directory site
```

TVmaze data is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
The font is Atkinson Hyperlegible, see `site/fonts/LICENSE`.

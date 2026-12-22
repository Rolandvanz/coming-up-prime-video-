# Coming Up on Prime Video

A simple page that shows what is coming to Prime Video in the Netherlands.

**Open the page: https://rolandvanz.github.io/coming-up-prime-video-/**

It is free. It updates itself every morning. It does not use AI.

## How to use it

- **NL / EN:** at the top. The page starts in Dutch in the Netherlands or with a Dutch browser, otherwise in English.
- **Dark / Light:** at the top. Until you choose, the page follows your phone or computer.
- **Films / Series:** show only films or only series.
- **Genres:** tap one or more genres you like. Tap "All genres" to go back.
- **New episodes of running series:** shows the next episode of series that are still running.
- **Only confirmed for the Netherlands:** this is on. Untick it to see titles that may not come here.
- **About:** a short text about the film or series. Some texts are only in Dutch.
- **My list:** press the star on titles you like.
- **Remind me:** puts a reminder in Google Calendar, on the day or 1 week before.
- **Catch up first:** shows when a new season has older seasons.
- Every phone or computer remembers its own choices and its own list.
- **On Android:** open the page in Chrome, tap ⋮, then **Add to Home screen**.

## How it works

1. Every morning GitHub starts a small job.
2. The job collects titles and dates from three websites.
3. It saves them in one list.
4. It puts the page with the new list online.

GitHub can sometimes start the job later than planned.

## Where the dates come from

| Source | What | For the Netherlands? |
|---|---|---|
| [FilmVandaag.nl](https://www.filmvandaag.nl/video-on-demand/amazon-prime-video/binnenkort-op-amazon-prime-video) | Films and series, about 5 weeks ahead | Yes |
| [Wikipedia](https://en.wikipedia.org/wiki/List_of_Amazon_Prime_Video_original_films) | Prime Video films, further ahead | Worldwide date |
| [TVmaze](https://www.tvmaze.com/api) | New seasons, and new episodes of running series | Worldwide date |

For every worldwide title, the job looks for proof on FilmVandaag that it comes to Prime Video in the Netherlands:

- **Proof, but no fixed Dutch date yet:** label "Coming to NL, date may differ". The date is the worldwide date.
- **No proof:** label "Not confirmed for NL". Hidden by the filter. The job looks again every 7 days.

## What happens when something breaks

| Problem | What the tool does |
|---|---|
| FilmVandaag gets a new design | It reads the text and links, not the design. Most changes are no problem. |
| One FilmVandaag page is gone | It also reads two other pages on that site. |
| FilmVandaag is gone | Known Dutch dates stay. Wikipedia and TVmaze fill in the rest. |
| A backup source is gone | The other sources still work. |
| The job stops completely | After 3 days the page shows a warning. |

GitHub stops daily jobs after 60 days without activity in a public project
([GitHub docs](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)).
This job saves a new list every day, and that is activity. It also switches itself on again on every run.

No tool can promise to work forever. A website can close, or GitHub can change its rules.

### If the page says the update has stopped

1. Open [Actions](https://github.com/Rolandvanz/coming-up-prime-video-/actions/workflows/update.yml).
2. If you see **Enable workflow**, press it.
3. Press **Run workflow**, then the green button.
4. Wait two minutes and open the page again.

Does it still fail? The red run in that list shows the error. Give that error text to someone who can code, or to an AI helper.

## How it was set up

Made in December 2026 with Claude.

1. This GitHub project was made **public**. Free GitHub accounts need that for a website.
2. In **Settings → Pages**, the **Source** was set to **GitHub Actions**.
3. The daily job is in `.github/workflows/update.yml`. It runs from the default branch.

There are no passwords, keys or paid services.

## The files

| File | What it does |
|---|---|
| `scripts/update.py` | Collects the titles |
| `site/` | The web page. All words are in `site/texts.js` |
| `site/data/titles.json` | The list, made new every day |
| `.github/workflows/update.yml` | The daily job |
| `tests/` | Checks for the code |

## For developers

Only Python 3.10 or newer is needed. There are no packages to install.

```
python3 -m unittest discover tests
python3 scripts/update.py
python3 -m http.server --directory site
```

To add a source, write a `load_...` function in `scripts/update.py` and add it to `LOADERS`.

Wikipedia and TVmaze data: [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Font: Atkinson Hyperlegible, see `site/fonts/LICENSE`.

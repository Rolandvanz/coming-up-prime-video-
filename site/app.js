"use strict";

const STORE = "coming-up-my-list";
const SETTINGS = "coming-up-settings";
const DAY = 24 * 60 * 60 * 1000;
const TODAY_LIMIT = 6;

const $ = (id) => document.getElementById(id);
const list = $("list");

let data = null;
let failed = false;
let filter = "all";
let allOfToday = false;
let mine = load(STORE);
const settings = { language: guessLanguage(), genres: [], onlyNl: true, running: true, ...load(SETTINGS) };
let text = TEXTS[settings.language];

// ---------- saved in this browser ----------

function load(key) {
  try {
    return JSON.parse(localStorage.getItem(key)) || {};
  } catch {
    return {};
  }
}

function save(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Storage is blocked: choices last until the page closes.
  }
}

// Dutch for a Dutch browser and for everyone in the Netherlands.
function guessLanguage() {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const dutch = navigator.languages.some((language) => language.startsWith("nl"));
  return dutch || zone === "Europe/Amsterdam" ? "nl" : "en";
}

// ---------- dates: plain days, so all sums are done in UTC ----------

const toDate = (day) => new Date(`${day}T00:00:00Z`);
const addDays = (day, count) => new Date(toDate(day).getTime() + count * DAY).toISOString().slice(0, 10);
const format = (day, options) =>
  new Intl.DateTimeFormat(text.locale, { timeZone: "UTC", ...options }).format(toDate(day));
const longDate = (day) => format(day, { weekday: "long", day: "numeric", month: "long" });
const shortDate = (day) => format(day, { day: "numeric", month: "short" });
const today = () => new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Amsterdam" }).format(new Date());

function groupName(day, now) {
  const weekday = (toDate(now).getUTCDay() + 6) % 7;
  const nextMonday = addDays(now, 7 - weekday);
  if (day === now) return text.today;
  if (day < nextMonday) return text.thisWeek;
  if (day < addDays(nextMonday, 7)) return text.nextWeek;
  const month = format(day, { month: "long", year: "numeric" });
  return month[0].toUpperCase() + month.slice(1);
}

// ---------- titles ----------

// The same title keeps the same key when another source takes over.
function listKey(item) {
  const page = item.link.match(/filmvandaag\.nl\/((?:film|serie)\/\d+)/);
  const id = page ? page[1] : item.id;
  return item.season ? `${id}/s${item.season}` : id;
}
const oldKey = (item) => (item.season ? `${item.id}/s${item.season}` : item.id);
const savedDay = (item) => mine[listKey(item)] || mine[oldKey(item)];

function toggleMine(item) {
  const add = !savedDay(item);
  delete mine[listKey(item)];
  delete mine[oldKey(item)];
  if (add) mine[listKey(item)] = item.date;
  save(STORE, mine);
}

function genreIndex(name) {
  return GENRES.findIndex((names) => names.some((other) => other.toLowerCase() === name.toLowerCase()));
}

// A saved genre is its Dutch name. Unknown genres keep their own name.
const genreKey = (name) => GENRES[genreIndex(name)]?.[0] ?? name;
const genreLabel = (key) => GENRES[genreIndex(key)]?.[settings.language === "nl" ? 0 : 1] ?? key;
const genreKeys = (item) => [...new Set(item.genres.filter((name) => name !== "adult").map(genreKey))];

// A running series gets one row: its next episode. Later days are listed in that row.
function joinEpisodes(items) {
  const rows = new Map();
  const result = [];
  for (const item of items) {
    const show = item.title.toLowerCase();
    if (item.type === "series" && !item.premiere && rows.has(show)) {
      rows.get(show).later.push(item.date);
      continue;
    }
    const row = { ...item, later: [] };
    if (item.type === "series") rows.set(show, row);
    result.push(row);
  }
  return result;
}

function visibleTitles() {
  const now = today();
  return joinEpisodes(data.titles.filter((item) => item.date >= now)).filter((item) => {
    // My list always shows what you picked yourself.
    if (filter === "mine") return savedDay(item);
    return (settings.running || item.premiere) &&
      (!settings.onlyNl || item.nl) &&
      (filter === "all" || item.type === filter) &&
      (!settings.genres.length || genreKeys(item).some((key) => settings.genres.includes(key)));
  });
}

// ---------- drawing ----------

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function poster(item) {
  // The name is behind the picture, so a slow or missing picture is never an empty box.
  const box = el("div", { className: "poster" }, el("span", { textContent: item.title }));
  box.setAttribute("aria-hidden", "true");
  if (!item.poster) return box;
  const image = el("img", { alt: "", decoding: "async", loading: "lazy" });
  let tries = 0;
  image.addEventListener("load", () => image.classList.add("loaded"));
  image.addEventListener("error", () => {
    tries += 1;
    if (tries > 3) return image.remove();
    setTimeout(() => { image.src = item.poster; }, tries * 1500);
  });
  image.src = item.poster;
  box.append(image);
  return box;
}

// Load the pictures further down once the page itself is ready.
function loadAllPosters() {
  const start = () => document.querySelectorAll(".poster img").forEach((image) => { image.loading = "eager"; });
  if (!navigator.connection?.saveData) setTimeout(start, 500);
}

function seasonText(item) {
  if (item.type === "film") return "";
  if (!item.season) return item.premiere ? "" : text.newEpisodes;
  return text.season(item.season) + (item.episodes ? `, ${text.episode(item.episodes)}` : "");
}

function about(item) {
  const language = item.about[settings.language] ? settings.language : Object.keys(item.about)[0];
  if (!language) return "";
  const site = new URL(item.link).hostname.replace("www.", "");
  const label = language === settings.language ? text.about : `${text.about} ${text.otherLanguage}`;
  return el("details", {},
    el("summary", { textContent: label }),
    el("p", { textContent: item.about[language], lang: language }),
    el("p", {}, el("a", { href: item.link, target: "_blank", rel: "noopener", textContent: text.readMore(site) })));
}

function card(item) {
  const facts = [
    item.type === "film" ? text.film : text.oneSeries,
    item.type === "film" && item.year,
    genreKeys(item).map(genreLabel).join(", "),
    item.rating && text.rating(item.rating),
  ].filter(Boolean).join(" · ");
  const body = el("div", {},
    el("h3", {}, el("a", { href: item.link, target: "_blank", rel: "noopener", textContent: item.title })));
  const line = (content, className = "") => content && body.append(el("p", { className, textContent: content }));

  line(seasonText(item));
  line(facts, "facts");
  if (item.later.length) line(text.later(item.later.slice(0, 3).map(shortDate).join(", ")), "facts");
  if (item.premiere && item.season > 1) line(text.catchUp(item.season - 1), "note");
  if (item.nl !== "date") line(item.nl === "coming" ? text.coming : text.unsure, "note");
  const saved = savedDay(item);
  if (item.premiere && saved && saved !== item.date) line(text.moved(longDate(saved)), "note");
  body.append(about(item));

  const star = el("button", { type: "button", className: "star" });
  const paintStar = () => {
    const on = Boolean(savedDay(item));
    star.textContent = `${on ? "★" : "☆"} ${text.star}`;
    star.setAttribute("aria-pressed", on);
  };
  paintStar();
  star.addEventListener("click", () => {
    toggleMine(item);
    if (filter === "mine") render();
    else paintStar();
  });
  const remind = el("button", { type: "button", textContent: text.remind });
  remind.addEventListener("click", () => openReminder(item));
  body.append(el("div", { className: "actions" }, star, remind));

  const day = el("div", { className: "day" },
    format(item.date, { weekday: "short" }),
    el("strong", { textContent: format(item.date, { day: "numeric" }) }),
    format(item.date, { month: "short" }));
  return el("li", { className: "title" }, day, poster(item), body);
}

function render() {
  if (!data) return;
  const now = today();
  const groups = new Map();
  for (const item of visibleTitles()) {
    const name = groupName(item.date, now);
    groups.set(name, [...(groups.get(name) || []), item]);
  }
  list.replaceChildren();
  if (!groups.size) {
    list.append(el("p", { className: "empty", textContent: filter === "mine" ? text.emptyMine : text.empty }));
  }
  for (const [name, items] of groups) {
    // Some days bring dozens of older films. Then show a few first.
    const short = name === text.today && !allOfToday && items.length > TODAY_LIMIT;
    const section = el("section", {},
      el("h2", { textContent: name }),
      el("ul", {}, ...(short ? items.slice(0, TODAY_LIMIT) : items).map(card)));
    if (short) {
      const more = el("button", { type: "button", className: "more", textContent: text.showAll(items.length) });
      more.addEventListener("click", () => {
        allOfToday = true;
        render();
      });
      section.append(more);
    }
    list.append(section);
  }
  loadAllPosters();
}

function renderGenres() {
  const keys = new Set([...(data?.titles || []).flatMap(genreKeys), ...settings.genres]);
  const sorted = [...keys].sort((a, b) => genreLabel(a).localeCompare(genreLabel(b)));
  const chip = (label, pressed, onClick) => {
    const button = el("button", { type: "button", textContent: label });
    button.setAttribute("aria-pressed", pressed);
    button.addEventListener("click", () => {
      onClick();
      save(SETTINGS, settings);
      renderGenres();
      render();
    });
    return button;
  };
  $("genres").replaceChildren(
    chip(text.clearGenres, !settings.genres.length, () => { settings.genres = []; }),
    ...sorted.map((key) => {
      const on = settings.genres.includes(key);
      return chip(genreLabel(key), on, () => {
        settings.genres = on ? settings.genres.filter((other) => other !== key) : [...settings.genres, key];
      });
    }));
  $("genre-title").textContent = `${text.genres}: ${settings.genres.map(genreLabel).join(", ") || text.allGenres}`;
}

function renderUpdated() {
  const age = (iso) => (iso ? Math.floor((Date.now() - new Date(iso)) / DAY) : Infinity);
  const line = $("updated");
  const dutch = data?.updated_by_source.filmvandaag;
  let old = failed;
  if (failed) line.textContent = text.failed;
  else if (!data) line.textContent = text.loading;
  else if (age(data.checked) >= 3) [old, line.textContent] = [true, text.stopped(age(data.checked))];
  else if (age(dutch) >= 3) [old, line.textContent] = [true, text.dutchOld];
  else {
    line.textContent = text.updated(new Intl.DateTimeFormat(text.locale, {
      timeZone: "Europe/Amsterdam", weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit",
    }).format(new Date(dutch)));
  }
  line.classList.toggle("old", old);
}

function renderTheme() {
  $("theme").textContent = document.documentElement.dataset.theme === "dark" ? text.light : text.dark;
}

function renderPage() {
  text = TEXTS[settings.language];
  document.documentElement.lang = settings.language;
  document.title = text.heading;
  document.querySelectorAll("[data-text]").forEach((node) => { node.textContent = text[node.dataset.text]; });
  document.querySelectorAll("[data-label]").forEach((node) => node.setAttribute("aria-label", text[node.dataset.label]));
  document.querySelectorAll("[data-language]").forEach((button) =>
    button.setAttribute("aria-pressed", button.dataset.language === settings.language));
  document.querySelectorAll("[data-filter]").forEach((button) =>
    button.setAttribute("aria-pressed", button.dataset.filter === filter));
  renderTheme();
  renderUpdated();
  renderGenres();
  render();
}

// ---------- reminder ----------

function calendarLink(item, day, title) {
  const compact = day.replaceAll("-", "");
  const url = new URL("https://calendar.google.com/calendar/render");
  url.search = new URLSearchParams({
    action: "TEMPLATE",
    text: title,
    dates: `${compact}T190000/${compact}T193000`,
    ctz: "Europe/Amsterdam",
    details: `${text.starts(item.title, longDate(item.date))}\n${item.link}`,
  });
  return url.href;
}

function openReminder(item) {
  const weekBefore = addDays(item.date, -7);
  $("reminder-title").textContent = item.title;
  $("remind-day").textContent = text.onDay(longDate(item.date));
  $("remind-day").href = calendarLink(item, item.date, text.outNow(item.title));
  $("remind-week").hidden = weekBefore < today();
  $("remind-week").textContent = text.weekBefore(longDate(weekBefore));
  $("remind-week").href = calendarLink(item, weekBefore, text.inOneWeek(item.title));
  $("reminder").showModal();
}

// ---------- buttons ----------

document.querySelectorAll("[data-language]").forEach((button) => {
  button.addEventListener("click", () => {
    settings.language = button.dataset.language;
    save(SETTINGS, settings);
    renderPage();
  });
});
document.querySelectorAll("[data-filter]").forEach((button) => {
  button.addEventListener("click", () => {
    filter = button.dataset.filter;
    renderPage();
  });
});
for (const [id, setting] of [["only-nl", "onlyNl"], ["running", "running"]]) {
  $(id).checked = settings[setting];
  $(id).addEventListener("change", () => {
    settings[setting] = $(id).checked;
    save(SETTINGS, settings);
    render();
  });
}
$("theme").addEventListener("click", () => {
  theme.switch();
  renderTheme();
});
theme.device.addEventListener("change", () => {
  if (!theme.chosen()) theme.apply();
  renderTheme();
});

renderPage();
fetch("data/titles.json", { cache: "no-cache" })
  .then((response) => {
    if (!response.ok) throw new Error(response.status);
    return response.json();
  })
  .then((result) => { data = result; })
  .catch(() => { failed = true; })
  .then(renderPage);

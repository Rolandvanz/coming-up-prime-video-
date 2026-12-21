"use strict";

const GENRES = {
  actie: "action", animatie: "animation", avontuur: "adventure", biografie: "biography",
  documentaire: "documentary", familie: "family", fantasy: "fantasy", geschiedenis: "history",
  historisch: "history", horror: "horror", komedie: "comedy", misdaad: "crime", muziek: "music",
  mysterie: "mystery", oorlog: "war", romantiek: "romance", spelshow: "game show",
};
const STORE = "coming-up-my-list";
const DAY = 24 * 60 * 60 * 1000;

const list = document.getElementById("list");
const updated = document.getElementById("updated");
const weekly = document.getElementById("weekly");
const onlyNl = document.getElementById("only-nl");
const dialog = document.getElementById("reminder");

let titles = [];
let filter = "all";
let mine = loadMine();

// My list is kept in this browser as { id: date when it was added }.
function loadMine() {
  try {
    return JSON.parse(localStorage.getItem(STORE)) || {};
  } catch {
    return {};
  }
}

function saveMine() {
  try {
    localStorage.setItem(STORE, JSON.stringify(mine));
  } catch {
    // Storage is blocked: the list still works until the page closes.
  }
}

// Dates are plain days, so all sums are done in UTC.
const toDate = (day) => new Date(`${day}T00:00:00Z`);
const toDay = (date) => date.toISOString().slice(0, 10);
const addDays = (day, count) => toDay(new Date(toDate(day).getTime() + count * DAY));
const format = (day, options) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options }).format(toDate(day));
const longDate = (day) => format(day, { weekday: "long", day: "numeric", month: "long" });
const today = () => new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Amsterdam" }).format(new Date());

const listKey = (item) => (item.season ? `${item.id}/s${item.season}` : item.id);

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function groupName(day, now) {
  const weekday = (toDate(now).getUTCDay() + 6) % 7;
  const nextMonday = addDays(now, 7 - weekday);
  if (day < nextMonday) return "This week";
  if (day < addDays(nextMonday, 7)) return "Next week";
  return format(day, { month: "long", year: "numeric" });
}

function seasonText(item) {
  if (!item.season) return "";
  if (!item.episodes) return `Season ${item.season}`;
  const plural = /\D/.test(item.episodes) ? "episodes" : "episode";
  return `Season ${item.season}, ${plural} ${item.episodes}`;
}

function calendarLink(item, day, text) {
  const compact = day.replaceAll("-", "");
  const url = new URL("https://calendar.google.com/calendar/render");
  url.search = new URLSearchParams({
    action: "TEMPLATE",
    text,
    dates: `${compact}T190000/${compact}T193000`,
    ctz: "Europe/Amsterdam",
    details: `${item.title} starts on ${longDate(item.date)}.\n${item.link}`,
  });
  return url.href;
}

function openReminder(item) {
  const weekBefore = addDays(item.date, -7);
  document.getElementById("reminder-title").textContent = item.title;

  const onDay = document.getElementById("remind-day");
  onDay.textContent = `On the day: ${longDate(item.date)}`;
  onDay.href = calendarLink(item, item.date, `Out now on Prime Video: ${item.title}`);

  const onWeek = document.getElementById("remind-week");
  onWeek.hidden = weekBefore < today();
  onWeek.textContent = `1 week before: ${longDate(weekBefore)}`;
  onWeek.href = calendarLink(item, weekBefore, `In 1 week on Prime Video: ${item.title}`);

  dialog.showModal();
}

function toggleMine(item) {
  const key = listKey(item);
  if (key in mine) delete mine[key];
  else mine[key] = item.date;
  saveMine();
}

function card(item) {
  const facts = [
    item.type === "film" ? "Film" : "Series",
    item.genres.map((genre) => GENRES[genre] || genre).join(", "),
    item.rating ? `Rating ${item.rating}` : "",
  ].filter(Boolean).join(" · ");

  const body = el("div", {},
    el("h3", {}, el("a", { href: item.link, target: "_blank", rel: "noopener", textContent: item.title })));
  if (item.season) body.append(el("p", { textContent: seasonText(item) }));
  body.append(el("p", { className: "facts", textContent: facts }));

  if (item.premiere && item.season > 1) {
    const earlier = item.season === 2 ? "season 1" : `seasons 1 to ${item.season - 1}`;
    body.append(el("p", { className: "note", textContent: `Catch up first: ${earlier}` }));
  }
  if (item.nl !== "date") {
    const text = item.nl === "coming" ? "Coming to NL, date may differ" : "Not confirmed for NL";
    body.append(el("p", { className: "note", textContent: text }));
  }
  const savedDate = mine[listKey(item)];
  if (item.premiere && savedDate && savedDate !== item.date) {
    body.append(el("p", { className: "note", textContent: `Date changed, was ${longDate(savedDate)}` }));
  }

  if (item.about) {
    const site = new URL(item.link).hostname.replace("www.", "");
    body.append(el("details", {},
      el("summary", { textContent: "About" }),
      el("p", { textContent: item.about, lang: item.about_language }),
      el("p", {}, el("a", { href: item.link, target: "_blank", rel: "noopener", textContent: `Read more on ${site}` }))));
  }

  const star = el("button", { type: "button", className: "star" });
  const paintStar = () => {
    const on = listKey(item) in mine;
    star.textContent = on ? "★ My list" : "☆ My list";
    star.setAttribute("aria-pressed", on);
  };
  paintStar();
  star.addEventListener("click", () => {
    toggleMine(item);
    if (filter === "mine") render();
    else document.querySelectorAll(".star").forEach((button) => button.dispatchEvent(new Event("repaint")));
  });
  star.addEventListener("repaint", paintStar);

  const remind = el("button", { type: "button", textContent: "Remind me" });
  remind.addEventListener("click", () => openReminder(item));
  body.append(el("div", { className: "actions" }, star, remind));

  const poster = el("img", { className: "poster", alt: "", loading: "lazy" });
  poster.addEventListener("error", () => poster.removeAttribute("src"), { once: true });
  if (item.poster) poster.src = item.poster;

  const day = el("div", { className: "day" },
    format(item.date, { weekday: "short" }),
    el("strong", { textContent: format(item.date, { day: "numeric" }) }),
    format(item.date, { month: "short" }));

  return el("li", { className: "title" }, day, poster, body);
}

function render() {
  const now = today();
  const shown = titles.filter((item) => {
    if (item.date < now || (!item.premiere && !weekly.checked)) return false;
    // My list always shows what you picked yourself.
    if (filter === "mine") return listKey(item) in mine;
    return (!onlyNl.checked || item.nl) &&
      (filter === "all" || item.type === filter);
  });

  list.replaceChildren();
  if (!shown.length) {
    const text = filter === "mine"
      ? "Nothing here yet. Press ☆ My list on a title you like."
      : "Nothing found.";
    list.append(el("p", { className: "empty", textContent: text }));
    return;
  }

  let group = "";
  let items;
  for (const item of shown) {
    const name = groupName(item.date, now);
    if (name !== group) {
      group = name;
      items = el("ul");
      list.append(el("section", {}, el("h2", { textContent: name }), items));
    }
    items.append(card(item));
  }
}

const ageInDays = (iso) => (iso ? Math.floor((Date.now() - new Date(iso)) / DAY) : Infinity);

function showUpdated(data) {
  const dutch = data.updated_by_source.filmvandaag;
  if (ageInDays(data.checked) >= 3) {
    updated.textContent = `This list is ${ageInDays(data.checked)} days old. The automatic update has stopped.`;
  } else if (ageInDays(dutch) >= 3) {
    updated.textContent = "The Dutch dates are not updating now. Known dates stay in the list.";
  } else {
    const day = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Europe/Amsterdam", weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit",
    }).format(new Date(dutch));
    updated.textContent = `Updated ${day}`;
    return;
  }
  updated.classList.add("old");
}

document.querySelectorAll("[data-filter]").forEach((button) => {
  button.addEventListener("click", () => {
    filter = button.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach((other) =>
      other.setAttribute("aria-pressed", other === button));
    render();
  });
});
weekly.addEventListener("change", render);
onlyNl.addEventListener("change", render);

fetch("data/titles.json", { cache: "no-cache" })
  .then((response) => {
    if (!response.ok) throw new Error(response.status);
    return response.json();
  })
  .then((data) => {
    titles = data.titles;
    showUpdated(data);
    render();
  })
  .catch(() => {
    updated.textContent = "The list could not be loaded. Please try again later.";
  });

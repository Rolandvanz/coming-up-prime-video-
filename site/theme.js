"use strict";

// Runs before the page is drawn, so the wrong colours never flash.
// Without a choice, the page follows the phone or computer.
const theme = {
  store: "coming-up-theme",
  device: matchMedia("(prefers-color-scheme: dark)"),

  chosen() {
    try {
      return localStorage.getItem(this.store);
    } catch {
      return null;
    }
  },

  apply(name = this.chosen() || (this.device.matches ? "dark" : "light")) {
    document.documentElement.dataset.theme = name;
    document.querySelector('meta[name="theme-color"]').content = name === "dark" ? "#14202b" : "#f7f3ea";
  },

  switch() {
    const name = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem(this.store, name);
    } catch {
      // Storage is blocked: the choice lasts until the page closes.
    }
    this.apply(name);
  },
};

theme.apply();

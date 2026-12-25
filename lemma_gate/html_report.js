(function () {
  "use strict";
  var root = document.documentElement;
  var KEY = "lemma-theme"; // the same as on lemmasilicon.dev

  function stored() {
    try { return window.localStorage.getItem(KEY); } catch (error) { return null; }
  }
  function theme(name) {
    root.setAttribute("data-theme", name);
    document.querySelector('meta[name="theme-color"]')
      .setAttribute("content", name === "light" ? "#F7F8FA" : "#0C1017");
    toggle.textContent = name === "light" ? "Dark theme" : "Light theme";
  }
  root.classList.add("js");
  var toggle = document.getElementById("theme");
  var light = window.matchMedia("(prefers-color-scheme: light)").matches;
  var first = stored();
  theme(first === "light" || first === "dark" ? first : light ? "light" : "dark");
  toggle.addEventListener("click", function () {
    var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
    theme(next);
    try { window.localStorage.setItem(KEY, next); } catch (error) { /* a file without storage */ }
  });

  // ------------------------------------------------------------------ Waveforms
  var CYCLE = 76, DIGIT = 6.7, LEAST = 0.25, MOST = 6;

  function Wave(figure) {
    this.figure = figure;
    this.scroll = figure.querySelector(".scroll");
    this.svg = figure.querySelector(".plot");
    this.group = figure.querySelector(".stretch");
    this.cursor = figure.querySelector(".w-cursor");
    this.readout = figure.querySelector(".readout");
    this.rows = JSON.parse(figure.querySelector(".values").textContent);
    this.cycles = Number(this.svg.dataset.cycles);
    this.start = Number(this.svg.dataset.first);
    this.height = Number(this.svg.getAttribute("height"));
    this.zoom = 1;
    this.held = this.firstDifference();
    this.listen();
    this.show(this.held);
    var room = this.scroll.clientWidth / (this.cycles * CYCLE);
    if (room > 1) this.scale(Math.min(room, 2)); // a short trace may use the width
    this.hold(this.held);
  }
  Wave.prototype.firstDifference = function () {
    for (var c = 0; c < this.cycles; c++) if (this.differs(c).length) return c;
    return this.cycles - 1;
  };
  Wave.prototype.differs = function (cycle) {
    var golden = {}, found = [];
    this.rows.forEach(function (row) {
      if (row.kind === "golden") golden[row.name] = row.values[cycle];
      if (row.kind === "other" && golden[row.name] !== row.values[cycle]) found.push(row.name);
    });
    return found;
  };
  Wave.prototype.show = function (cycle) {
    this.cursor.setAttribute("x", cycle * CYCLE);
    this.cursor.classList.add("on");
    var wrong = this.differs(cycle);
    var title = document.createElement("strong");
    title.textContent = (this.svg.dataset.unit || "Cycle") + " " + (this.start + cycle) +
      (wrong.length ? ": " + wrong.join(", ") + (wrong.length > 1 ? " differ" : " differs") : "");
    var list = document.createElement("ul");
    this.rows.forEach(function (row) {
      var item = document.createElement("li");
      var name = document.createElement("span"), value = document.createElement("b");
      name.textContent = row.name + (row.tag ? " (" + row.tag + ")" : "");
      value.textContent = row.values[cycle];
      if (row.kind === "other" && wrong.indexOf(row.name) >= 0) item.className = "differs";
      item.append(name, value);
      list.append(item);
    });
    this.readout.replaceChildren(title, list);
  };
  Wave.prototype.scale = function (zoom) {
    var middle = (this.held + 0.5) * CYCLE, before = middle * this.zoom - this.scroll.scrollLeft;
    this.zoom = zoom = Math.min(MOST, Math.max(LEAST, zoom));
    var width = this.cycles * CYCLE * zoom;
    this.svg.setAttribute("width", width);
    this.svg.setAttribute("viewBox", "0 0 " + width + " " + this.height);
    this.group.setAttribute("transform", "scale(" + zoom + " 1)");
    Array.prototype.forEach.call(this.svg.querySelectorAll("text"), function (text) {
      text.setAttribute("x", Number(text.dataset.x) * zoom);
      if (!text.dataset.full) return;
      var most = Math.floor((Number(text.dataset.room) * zoom - 14) / DIGIT);
      var full = text.dataset.full;
      text.textContent = full.length <= most ? full : most > 2 ? full.slice(0, most - 1) + "…" : "";
    });
    this.scroll.scrollLeft = middle * zoom - before;
  };
  Wave.prototype.fit = function () {
    this.scale(this.scroll.clientWidth / (this.cycles * CYCLE));
  };
  Wave.prototype.hold = function (cycle) {
    this.held = Math.min(this.cycles - 1, Math.max(0, cycle));
    this.show(this.held);
    var left = this.held * CYCLE * this.zoom, right = left + CYCLE * this.zoom;
    if (left < this.scroll.scrollLeft) this.scroll.scrollLeft = left;
    if (right > this.scroll.scrollLeft + this.scroll.clientWidth) {
      this.scroll.scrollLeft = right - this.scroll.clientWidth;
    }
  };
  Wave.prototype.listen = function () {
    var wave = this;
    function at(event) {
      var x = event.clientX - wave.svg.getBoundingClientRect().left;
      return Math.min(wave.cycles - 1, Math.max(0, Math.floor(x / (CYCLE * wave.zoom))));
    }
    this.svg.addEventListener("pointermove", function (event) { wave.show(at(event)); });
    this.svg.addEventListener("pointerleave", function () { wave.show(wave.held); });
    this.svg.addEventListener("click", function (event) { wave.hold(at(event)); });
    this.scroll.addEventListener("keydown", function (event) {
      var moves = { ArrowLeft: -1, ArrowRight: 1 };
      if (event.key in moves) wave.hold(wave.held + moves[event.key]);
      else if (event.key === "Home") wave.hold(0);
      else if (event.key === "End") wave.hold(wave.cycles - 1);
      else if (event.key === "+" || event.key === "=") wave.scale(wave.zoom * 1.4);
      else if (event.key === "-") wave.scale(wave.zoom / 1.4);
      else return;
      event.preventDefault();
    });
  };

  var figures = Array.prototype.slice.call(document.querySelectorAll("figure.trace"));
  if (figures.length) {
    var waves = [], current = 0, pick = document.getElementById("pick");
    var choose = function (number) {
      figures[current].classList.remove("current");
      current = (number + figures.length) % figures.length;
      figures[current].classList.add("current");
      pick.value = String(current);
      if (!waves[current]) waves[current] = new Wave(figures[current]);
    };
    pick.addEventListener("change", function () { choose(Number(pick.value)); });
    var on = function (id, act) { document.getElementById(id).addEventListener("click", act); };
    on("previous", function () { choose(current - 1); });
    on("next", function () { choose(current + 1); });
    on("zoom-in", function () { waves[current].scale(waves[current].zoom * 1.4); });
    on("zoom-out", function () { waves[current].scale(waves[current].zoom / 1.4); });
    on("zoom-fit", function () { waves[current].fit(); });
    var before = 1, was = "dark";
    window.addEventListener("beforeprint", function () {
      before = waves[current].zoom;
      was = root.getAttribute("data-theme");
      root.setAttribute("data-theme", "light");
      waves[current].fit();
    });
    window.addEventListener("afterprint", function () {
      waves[current].scale(before);
      root.setAttribute("data-theme", was);
    });
    choose(0);
  }

  // ------------------------------------------------------------- Rounds, tooltips
  var tip = document.getElementById("tip");
  Array.prototype.forEach.call(document.querySelectorAll("[data-tip]"), function (mark) {
    function open(x, y) {
      tip.textContent = mark.dataset.tip;
      tip.hidden = false;
      tip.style.left = Math.min(x + 14, window.innerWidth - tip.offsetWidth - 8) + "px";
      tip.style.top = Math.min(y + 14, window.innerHeight - tip.offsetHeight - 8) + "px";
    }
    function close() { tip.hidden = true; }
    mark.addEventListener("pointermove", function (event) { open(event.clientX, event.clientY); });
    mark.addEventListener("pointerleave", close);
    mark.addEventListener("focus", function () {
      var box = mark.getBoundingClientRect();
      open(box.left + box.width / 2, box.top);
    });
    mark.addEventListener("blur", close);
  });
})();

/* BusMaps.uk: finding a town by name (buses-data plan item 8, SC-01, SC-02, E-04; U-01 to U-03).
   One script for the home page, the A to Z and the council lookup. Nothing is fetched until a reader
   uses it: BM.load() adds towns/index.js (every town with a page, the biggest bus places first) and
   BM.loadPlaces() adds towns/places.js (the places those towns' buses reach), both plain scripts
   written by build_site.py, so the search works from disk too and a phone on a weak signal is not
   sent either of them with the page.

   A town is [name, slug, hasMaps, lat, lon, district?]; the district is there only for a name more
   than one listed place has. A place is [name, [towns whose maps name it], [towns without a map whose
   buses reach it]], as positions in TOWNS. */
var BM = (function () {
  "use strict";
  var me = typeof document !== "undefined" && document.currentScript;
  var up = me ? me.src.replace(/assets\/search\.js.*$/, "") : "";

  // Case, accents and apostrophes ignored, so "Kings Lynn" finds King's Lynn, and "Saint" read as "St".
  function norm(s) {
    return s.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f'\u2019]/g, "")
      .replace(/[^a-z0-9]+/g, " ").trim().replace(/\bsaint\b/g, "st");
  }
  function shown(t) { return t[0] + (t[5] ? ", " + t[5] : ""); }

  // How well a typed name fits: 0 the name itself, 1 it starts the name, 2 it starts a word of it,
  // 3 it is in the district, -1 not at all. The name always comes before the district (York was
  // eighth of eight when "East Riding of Yorkshire" counted the same).
  function rank(v, name, district) {
    var n = norm(name), d = district ? norm(district) : "";
    if (n === v || (d && n + " " + d === v)) return 0;
    if (n.indexOf(v) === 0 || (d && (n + " " + d).indexOf(v) === 0)) return 1;
    if (n.indexOf(" " + v) >= 0) return 2;
    if (d && (" " + d).indexOf(" " + v) >= 0) return 3;
    return -1;
  }
  // The rows that fit, best first; rows that fit equally keep the list's own order.
  function find(rows, v, get) {
    var by = [[], [], [], []];
    if (!v) return [];
    for (var i = 0; i < rows.length; i++) {
      var g = get(rows[i]), r = rank(v, g[0], g[1]);
      if (r >= 0) by[r].push(rows[i]);
    }
    return by[0].concat(by[1], by[2], by[3]);
  }

  // One letter added, missed, changed or swapped with its neighbour.
  function oneEdit(a, b) {
    if (a === b) return true;
    if (Math.abs(a.length - b.length) > 1) return false;
    var i = 0;
    while (i < a.length && a.charAt(i) === b.charAt(i)) i++;
    if (a.length === b.length) {
      return a.slice(i + 1) === b.slice(i + 1) ||
        (a.charAt(i) === b.charAt(i + 1) && a.charAt(i + 1) === b.charAt(i) && a.slice(i + 2) === b.slice(i + 2));
    }
    return a.length > b.length ? a.slice(i + 1) === b.slice(i) : a.slice(i) === b.slice(i + 1);
  }
  // Names one slip away, from five letters; spaces are ignored, so "westonsupermare" finds its town.
  function near(rows, v, get) {
    var q = v.replace(/ /g, "");
    if (q.length < 5) return [];
    return rows.filter(function (r) { return oneEdit(q, norm(get(r)[0]).replace(/ /g, "")); });
  }

  function postcode(s) { return /^[a-z]{1,2}[0-9][a-z0-9]?(\s*[0-9]([a-z]{1,2})?)?$/i.test(s.trim()); }

  var town = function (t) { return [t[0], t[5]]; }, place = function (p) { return [p[0]]; };
  // Everything a search says, as data, so a test can read it: `towns` (at most `max`) of `total`,
  // `places`, and `maybe`, the names one slip away when little else fits.
  function answer(typed, T, P, max) {
    var v = norm(typed), out = { towns: [], total: 0, places: [], maybe: [], postcode: false };
    if (v.length < 2) return out;
    if (postcode(typed)) { out.postcode = true; return out; }
    var hits = find(T, v, town);
    out.total = hits.length;
    out.towns = hits.slice(0, max);
    if (P && v.length > 2 && out.total < max) out.places = find(P, v, place).slice(0, 5);
    if (out.total < 4 && !out.places.length) {
      out.maybe = near(T, v, town).filter(function (t) { return hits.indexOf(t) < 0; }).slice(0, 5);
      if (!out.total && !out.maybe.length && P) out.places = near(P, v, place).slice(0, 5);
    }
    return out;
  }

  // What a screen reader is told once the typing stops, in place of the whole list after every letter (SC-18).
  function said(a) {
    function n(k, one, many) { return k + " " + (k === 1 ? one : many); }
    if (a.postcode) return "Type the name of your town, not its postcode.";
    var out = [];
    if (a.total) out.push(n(a.total, "town", "towns") + " found.");
    if (a.places.length) out.push(n(a.places.length, "place", "places") + " found on or near the maps.");
    if (!out.length) out.push("No town found.");
    if (a.maybe.length) out.push(n(a.maybe.length, "similar name", "similar names") + " listed.");
    return out.join(" ");
  }
  // say(text) into a role="status" element, after a pause so that only the last of a burst is read out.
  function sayer(el) {
    var timer;
    return function (text) {
      if (!el) return;
      clearTimeout(timer);
      el.textContent = "";
      if (text) timer = setTimeout(function () { el.textContent = text; }, 700);
    };
  }

  // The five towns nearest a point, and `more`: the nearest with a map that is not one of them, when
  // fewer than three of the five have one and it is within 40 miles (SC-16). `mi` is miles.
  function nearby(P, la, lo) {
    var R = 3958.8, rad = Math.PI / 180;
    var by = P.map(function (p) {
      var dl = (p.lat - la) * rad, dn = (p.lon - lo) * rad;
      var h = Math.sin(dl / 2) * Math.sin(dl / 2) + Math.cos(la * rad) * Math.cos(p.lat * rad) * Math.sin(dn / 2) * Math.sin(dn / 2);
      return { p: p, mi: 2 * R * Math.asin(Math.sqrt(h)) };
    }).sort(function (a, b) { return a.mi - b.mi; });
    var five = by.slice(0, 5), mapped = five.filter(function (o) { return o.p.d; }).length, more = null;
    if (mapped < 3) more = by.slice(5).filter(function (o) { return o.p.d && o.mi <= 40; })[0] || null;
    return { five: five, mapped: mapped, more: more };
  }

  var waiting = {};
  function script(name, file, then) {
    if (window[name]) { then(window[name]); return; }
    if (waiting[name]) { waiting[name].push(then); return; }
    waiting[name] = [then];
    var s = document.createElement("script");
    s.src = up + "towns/" + file;
    s.onload = function () { var w = waiting[name]; delete waiting[name]; w.forEach(function (f) { f(window[name] || []); }); };
    s.onerror = function () { delete waiting[name]; s.remove(); };   // asked again at the next key
    document.body.appendChild(s);
  }
  function load(then) { script("TOWNS", "index.js", then); }
  function loadPlaces(then) { script("PLACES", "places.js", then); }

  function link(t, text) {
    var a = document.createElement("a");
    a.href = up + t[1] + "/index.html"; a.textContent = text || shown(t);
    return a;
  }
  function note(li, text) {
    var s = document.createElement("span"); s.className = "nomap"; s.textContent = " " + text; li.appendChild(s);
  }

  // The search box: q the input, h the list under it, none the <template> of what to say when nothing fits,
  // found the hidden line that tells a screen reader how many there are.
  function box(q, h, none, found) {
    var T = null, P = null, max = 20, say = sayer(found);
    function row(cls) { var li = document.createElement("li"); if (cls) li.className = cls; h.appendChild(li); return li; }
    function townRow(t) { var li = row(); li.appendChild(link(t)); if (!t[2]) note(li, "no map yet"); }
    function placeRow(p) {
      var li = row("place"), on = p[1].length ? p[1] : p[2], some = on.slice(0, 3);
      li.appendChild(document.createTextNode(p[0] + (p[1].length ? ": on the maps of " : ": reached by the buses of ")));
      some.forEach(function (i, k) {
        if (k) li.appendChild(document.createTextNode(k === some.length - 1 && on.length <= 3 ? " and " : ", "));
        li.appendChild(link(T[i]));
      });
      if (on.length > 3) li.appendChild(document.createTextNode(" and " + (on.length - 3) + " more"));
    }
    function draw() {
      h.textContent = ""; say("");
      if (!T || norm(q.value).length < 2) return;
      var a = answer(q.value, T, P, max);
      say(said(a));
      if (a.postcode) { row("none").textContent = "Type the name of your town, not its postcode."; return; }
      if (!a.towns.length && !a.maybe.length && !a.places.length) {
        var li = row("none");
        li.appendChild(document.createTextNode("No town called “" + q.value.trim() + "”. "));
        if (none) li.appendChild(none.content.cloneNode(true));
        return;
      }
      a.towns.forEach(townRow);
      if (a.total > a.towns.length) row("none").textContent = "Showing " + a.towns.length + " of " + a.total + ". Keep typing, or see All towns, A to Z.";
      a.places.forEach(placeRow);
      if (a.maybe.length) { row("none").textContent = a.total ? "Or did you mean:" : "Did you mean:"; a.maybe.forEach(townRow); }
    }
    function go() {
      load(function (t) { T = t; draw(); });
      if (norm(q.value).length > 2) loadPlaces(function (p) { P = p; draw(); });
    }
    q.addEventListener("focus", function () { load(function (t) { T = t; }); });
    q.addEventListener("input", go);
    if (q.value) go();                                   // a browser that kept what was typed
    // Enter opens the first town listed; with none listed it does nothing.
    q.form.addEventListener("submit", function (e) {
      e.preventDefault();
      load(function (t) { T = t; draw(); var a = h.querySelector("a[href]"); if (a && norm(q.value).length > 1 && !a.closest(".none")) location.href = a.href; });
    });
  }

  return { up: up, norm: norm, shown: shown, rank: rank, find: find, near: near, answer: answer,
           said: said, sayer: sayer, nearby: nearby,
           load: load, loadPlaces: loadPlaces, link: link, note: note, box: box };
})();
if (typeof module !== "undefined") module.exports = BM;

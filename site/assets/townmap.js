/* BusMaps.uk home page: the map of towns, and "Towns near me".
   Reads the town index through BM.load (assets/search.js), fetched only when the map is about to be
   seen or the button is pressed (E-04), and the projection on the <svg>'s data- attributes, which
   build_site.py used to draw the outline. Every town is a <circle> whose radius is reset on each zoom so it keeps its size on
   screen. (One path of zero-length round caps would be two elements instead of thousands, but
   Chrome drew only a few hundred of the 7,101 that way, seen on 2 December 2026, so it is not
   used.) The dots are not links:
   the map is a picture for pointing at, and the search and the A to Z are the way in for a keyboard
   or a screen reader. A town with no map is a hollow ring drawn on top of the dots, so the map does not
   show England as more mapped than it is (SC-03). */
(function () {
  "use strict";
  var fig = document.getElementById("tm"), svg = document.getElementById("tm-svg");
  if (!fig || !svg || !window.BM || !svg.getScreenCTM) return;
  var NS = "http://www.w3.org/2000/svg";
  var K = +svg.getAttribute("data-k"), LON0 = +svg.getAttribute("data-lon0"), LAT1 = +svg.getAttribute("data-lat1");
  function px(lon) { return (lon - LON0) * K * 100; }
  function py(lat) { return (LAT1 - lat) * 100; }
  var gNo = document.getElementById("tm-no"), gYes = document.getElementById("tm-yes"), P = [], C = [], r0 = 3.5;
  function dots(T) {
    if (P.length) return;
    // A town with no point (none built, and none in the town list) is in the search but not on the map.
    P = T.filter(function (t) { return typeof t[3] === "number" && typeof t[4] === "number"; })
      .map(function (t) { return { n: BM.shown(t), s: t[1], d: t[2], lat: t[3], lon: t[4], x: px(t[4]), y: py(t[3]) }; });
    // One radius for every town at the full view, smaller the more there are: 3.5 px for a dozen, 1.3 px
    // for the whole of England's 3,384, which at 3.5 px was a solid green shape.
    r0 = Math.max(1.3, Math.min(3.5, 50 / Math.sqrt(P.length || 1)));
    P.forEach(function (p) {
      var c = document.createElementNS(NS, "circle");
      c.setAttribute("cx", p.x.toFixed(1)); c.setAttribute("cy", p.y.toFixed(1));
      (p.d ? gYes : gNo).appendChild(c); C.push(c);
    });
    setVB();
  }
  fig.hidden = false;

  var v0 = svg.getAttribute("viewBox").split(/\s+/).map(Number);
  var vb = v0.slice();
  var ring = document.getElementById("tm-ring"), me = document.getElementById("tm-me");
  var tip = document.getElementById("tm-tip");
  var reset = document.getElementById("tm-reset");

  function setVB() {
    svg.setAttribute("viewBox", vb.map(function (n) { return n.toFixed(2); }).join(" "));
    var zoomed = vb[2] < v0[2] - 0.01;
    svg.classList.toggle("zoomed", zoomed);
    reset.setAttribute("aria-disabled", zoomed ? "false" : "true");   // never `disabled`, as for "Towns near me" below
    var u = unit();
    me.setAttribute("r", 5 * u);
    // Dots grow a little as the map zooms, to 5 px on screen: a radius in screen pixels, times units per pixel.
    var r = (Math.min(Math.max(5, r0), r0 * Math.sqrt(v0[2] / vb[2])) * u).toFixed(3);
    for (var i = 0; i < C.length; i++) C[i].setAttribute("r", r);
    place();
  }
  function clamp() {
    vb[2] = Math.min(v0[2], Math.max(v0[2] / 60, vb[2]));
    vb[3] = vb[2] * v0[3] / v0[2];
    vb[0] = Math.min(v0[0] + v0[2] - vb[2] / 2, Math.max(v0[0] - vb[2] / 2, vb[0]));
    vb[1] = Math.min(v0[1] + v0[3] - vb[3] / 2, Math.max(v0[1] - vb[3] / 2, vb[1]));
    if (vb[2] >= v0[2]) vb = v0.slice();
  }
  function zoomAt(x, y, f) {
    vb[0] = x - (x - vb[0]) / f; vb[1] = y - (y - vb[1]) / f; vb[2] /= f; vb[3] /= f;
    clamp(); setVB();
  }
  function toSvg(cx, cy) {
    var m = svg.getScreenCTM().inverse();
    return { x: m.a * cx + m.c * cy + m.e, y: m.b * cx + m.d * cy + m.f };
  }
  function unit() { return 1 / svg.getScreenCTM().a; }   // svg units per screen pixel

  function nearest(x, y, maxPx) {
    var best = null, bd = Infinity, lim = maxPx * unit();
    for (var i = 0; i < P.length; i++) {
      var dx = P[i].x - x, dy = P[i].y - y, d = dx * dx + dy * dy;
      // A town with maps wins a near tie, so a dense area still leads to the maps.
      if (P[i].d) d *= 0.7;
      if (d < bd) { bd = d; best = P[i]; }
    }
    return best && Math.sqrt(bd) <= lim ? best : null;
  }

  // The tip stays while the pointer is on it, or on the way to it (WCAG 1.4.13, review A-09): the strip
  // between the dot and the tip keeps the town for 400 ms, and Escape puts the tip away until the
  // pointer reaches another town.
  var cur = null, pinned = false, gone = null, left = 0, overTip = false;
  function onTheWay(e) {
    if (!cur || tip.hidden) return false;
    var t = tip.getBoundingClientRect(), c = svg.getScreenCTM(), x = c.a * cur.x + c.e, y = c.d * cur.y + c.f;
    var inStrip = e.clientX > x - 14 && e.clientX < x + 14 && e.clientY > Math.min(t.top, y) - 4 && e.clientY < Math.max(t.bottom, y) + 4;
    if (Math.hypot(e.clientX - x, e.clientY - y) < 7) { left = Date.now(); return false; }
    return inStrip && Date.now() - left < 400;
  }
  function place() {
    if (!cur) return;
    var u = unit();
    ring.setAttribute("cx", cur.x); ring.setAttribute("cy", cur.y); ring.setAttribute("r", 7 * u);
    var c = svg.getScreenCTM(), r = fig.getBoundingClientRect();
    var sx = c.a * cur.x + c.e - r.left, sy = c.d * cur.y + c.f - r.top;
    tip.style.left = Math.max(4, Math.min(r.width - tip.offsetWidth - 4, sx - tip.offsetWidth / 2)) + "px";
    tip.style.top = (sy - tip.offsetHeight - 12 < 0 ? sy + 14 : sy - tip.offsetHeight - 12) + "px";
  }
  function show(p, pin) {
    cur = p; pinned = !!pin;
    if (!p) { ring.style.display = "none"; tip.hidden = true; return; }
    tip.href = p.s + "/index.html";
    tip.textContent = "";
    var b = document.createElement("strong"); b.textContent = p.n; tip.appendChild(b);
    tip.appendChild(document.createTextNode(p.d ? " · see the maps" : " · no map yet, see why"));
    tip.classList.toggle("pinned", pinned);
    tip.tabIndex = pinned ? 0 : -1;
    ring.style.display = ""; tip.hidden = false;
    place();
  }

  // The wheel scrolls the page, as it does everywhere else on it, unless Ctrl is held or the reader has
  // clicked the map; leaving the map gives the wheel back (SC-04, review A-08).
  var armed = false;

  // Pointers: drag pans once zoomed in, two fingers pinch, a click goes to the town, a tap picks it.
  var pts = {}, start = null, moved = 0, pinch = null;
  svg.addEventListener("pointerdown", function (e) {
    armed = true;
    pts[e.pointerId] = { x: e.clientX, y: e.clientY };
    if (Object.keys(pts).length === 1) { start = { x: e.clientX, y: e.clientY, vb: vb.slice() }; moved = 0; }
    if (svg.classList.contains("zoomed") || e.pointerType === "mouse") {
      try { svg.setPointerCapture(e.pointerId); } catch (err) { /* the pointer is already gone */ }
    }
  });
  svg.addEventListener("pointermove", function (e) {
    var ids = Object.keys(pts);
    if (!pts[e.pointerId]) {
      if (e.pointerType === "mouse" && !pinned && !onTheWay(e)) {
        var q = toSvg(e.clientX, e.clientY), n = nearest(q.x, q.y, 14);
        if (n !== gone) gone = null;
        if (n !== cur) { left = Date.now(); show(gone ? null : n); }
      }
      return;
    }
    var prev = pts[e.pointerId];
    moved += Math.abs(e.clientX - prev.x) + Math.abs(e.clientY - prev.y);
    pts[e.pointerId] = { x: e.clientX, y: e.clientY };
    if (ids.length === 2) {
      var a = pts[ids[0]], b = pts[ids[1]], dist = Math.hypot(a.x - b.x, a.y - b.y);
      var mid = toSvg((a.x + b.x) / 2, (a.y + b.y) / 2);
      if (pinch) zoomAt(mid.x, mid.y, dist / pinch);
      pinch = dist; moved += 10;
    } else if (ids.length === 1 && svg.classList.contains("zoomed")) {
      var u = unit();
      vb[0] -= (e.clientX - prev.x) * u; vb[1] -= (e.clientY - prev.y) * u;
      clamp(); setVB();
    }
  });
  function up(e) {
    var was = pts[e.pointerId];
    delete pts[e.pointerId];
    if (Object.keys(pts).length < 2) pinch = null;
    if (!was || e.type === "pointercancel" || moved > 8 || Object.keys(pts).length) return;
    var q = toSvg(e.clientX, e.clientY), p = nearest(q.x, q.y, e.pointerType === "mouse" ? 14 : 24);
    if (p && e.pointerType === "mouse") { location.href = p.s + "/index.html"; return; }
    show(p, true);
  }
  svg.addEventListener("pointerup", up);
  svg.addEventListener("pointercancel", up);
  function leave() { setTimeout(function () { if (!overTip && !pinned) show(null); }, 120); }
  svg.addEventListener("pointerleave", function (e) { armed = false; if (e.pointerType === "mouse" && !pinned) leave(); });
  tip.addEventListener("pointerenter", function () { overTip = true; });
  tip.addEventListener("pointerleave", function (e) { overTip = false; if (e.pointerType === "mouse" && !pinned) leave(); });
  svg.addEventListener("wheel", function (e) {
    if (!(e.ctrlKey || e.metaKey || armed)) return;
    if (!e.ctrlKey && !e.metaKey && e.deltaY > 0 && vb[2] >= v0[2]) return;   // nothing left to zoom out of
    e.preventDefault();
    var q = toSvg(e.clientX, e.clientY);
    zoomAt(q.x, q.y, e.deltaY < 0 ? 1.25 : 0.8);
  }, { passive: false });
  document.getElementById("tm-in").addEventListener("click", function () { zoomAt(vb[0] + vb[2] / 2, vb[1] + vb[3] / 2, 1.6); });
  document.getElementById("tm-out").addEventListener("click", function () { zoomAt(vb[0] + vb[2] / 2, vb[1] + vb[3] / 2, 1 / 1.6); });
  reset.addEventListener("click", function () { vb = v0.slice(); setVB(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && cur) { gone = cur; overTip = false; show(null); } });
  window.addEventListener("resize", setVB);

  // The dots, when the map is within a screen of being seen.
  function draw() { BM.load(dots); }
  if (window.IntersectionObserver) {
    var io = new IntersectionObserver(function (es) {
      if (es.some(function (x) { return x.isIntersecting; })) { io.disconnect(); draw(); }
    }, { rootMargin: "300px" });
    io.observe(fig);
  } else draw();

  // Towns near me: the browser's own location, used here and sent nowhere.
  var near = document.getElementById("near"), hits = document.getElementById("hits");
  var say = BM.sayer(document.getElementById("found"));
  if (near && navigator.geolocation) {
    near.hidden = false;
    // aria-disabled, never disabled, which would drop the keyboard's place on the page (review A-10); a
    // reader whose focus is still on the button is taken to the first town found.
    var busy = function (on) {
      near.setAttribute("aria-disabled", on ? "true" : "false");
      near.textContent = on ? "Finding where you are…" : "Towns near me";
    };
    near.addEventListener("click", function () {
      if (near.getAttribute("aria-disabled") === "true") return;
      busy(true);
      navigator.geolocation.getCurrentPosition(function (pos) { BM.load(function (T) {
        dots(T); busy(false);
        var la = pos.coords.latitude, lo = pos.coords.longitude, got = BM.nearby(P, la, lo), by = got.five;
        hits.innerHTML = "";
        function row(o, before) {
          var li = document.createElement("li"), a = document.createElement("a");
          if (before) li.appendChild(document.createTextNode(before));
          a.href = o.p.s + "/index.html"; a.textContent = o.p.n; li.appendChild(a);
          var s = document.createElement("span"); s.className = "nomap";
          s.textContent = " " + (o.mi < 1 ? "under a mile" : Math.round(o.mi) + (Math.round(o.mi) === 1 ? " mile" : " miles")) + (o.p.d ? "" : ", no map yet");
          li.appendChild(s); hits.appendChild(li);
        }
        by.forEach(function (o) { row(o); });
        // Five towns with no map between them helped nobody (SC-16).
        if (got.more) { row(got.more, (got.mapped ? "Next nearest" : "Nearest") + " with a map: "); by = by.concat(got.more); }
        if (by.length && by[0].mi <= 40) {
          var see = document.createElement("li"), to = document.createElement("a");
          to.href = "#tm"; to.textContent = "See them on the map"; see.appendChild(to); hits.appendChild(see);
        }
        say(by.length + (by.length === 1 ? " town" : " towns") + " near you listed.");
        if (by.length && by[0].mi > 40) {
          say("These maps cover England only, and none of these towns is close to you.");
          var li = document.createElement("li"); li.className = "nomap";
          li.textContent = "These maps cover England only, and none of these towns is close to you.";
          hits.appendChild(li);
        }
        // Frame you and the towns listed on the map.
        var mx = px(lo), my = py(la), xs = [mx], ys = [my];
        by.forEach(function (o) { xs.push(o.p.x); ys.push(o.p.y); });
        me.setAttribute("cx", mx); me.setAttribute("cy", my); me.style.display = "";
        var x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs), y0 = Math.min.apply(null, ys), y1 = Math.max.apply(null, ys);
        var w = Math.max((x1 - x0) * 1.5, (y1 - y0) * 1.5 * v0[2] / v0[3], v0[2] / 20);
        vb = [(x0 + x1) / 2 - w / 2, (y0 + y1) / 2 - w * v0[3] / v0[2] / 2, w, w * v0[3] / v0[2]];
        clamp(); setVB();
        var first = hits.querySelector("a");
        if (first && document.activeElement === near) first.focus();
      }); }, function (err) {
        busy(false);
        hits.innerHTML = "";
        var li = document.createElement("li");
        li.textContent = err.code === 1 ? "Your browser did not share your location. Search by name instead."
          : "Your location could not be found. Search by name instead.";
        hits.appendChild(li); say(li.textContent);
      }, { maximumAge: 600000, timeout: 15000 });
    });
  }
  setVB();
})();

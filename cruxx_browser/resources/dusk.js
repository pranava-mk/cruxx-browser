function (config) {
  // Dark pages for sites that stay light. The page is turned over with a CSS
  // filter. Pictures, video and canvas are turned back. A page that is dark
  // already is measured and left alone. Runs in the isolated world.
  var W = window;
  if (W.__cruxxDusk) { W.__cruxxDusk.update(config); return; }
  var CLASS = "__cruxx-dusk", sheet = null;
  var on = false, measured = null, timer = 0, watching = false, obs = null;
  var CSS = "html." + CLASS + " { filter: invert(1) hue-rotate(180deg) contrast(.85) !important;" +
    " background-color: #fff; }\n" +
    "html." + CLASS + " img, html." + CLASS + " video, html." + CLASS + " picture," +
    " html." + CLASS + " canvas, html." + CLASS + " embed, html." + CLASS + " object {" +
    " filter: contrast(1.1765) hue-rotate(180deg) invert(1) !important; }\n";

  function luminance(rgb) {
    var m = /rgba?\(([^)]+)\)/.exec(rgb);
    if (!m) return 1;
    var p = m[1].split(/[ ,\/]+/).map(parseFloat);
    if (p.length > 3 && p[3] === 0) return null;
    function lin(c) { c = c / 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }
    return 0.2126 * lin(p[0]) + 0.7152 * lin(p[1]) + 0.0722 * lin(p[2]);
  }
  // True if the page paints a dark ground of its own.
  function isDark() {
    var root = document.documentElement, body = document.body;
    var l = null;
    // The filter changes no computed colour, so the page can be read as it is.
    if (body) l = luminance(getComputedStyle(body).backgroundColor);
    if (l === null) l = luminance(getComputedStyle(root).backgroundColor);
    if (l === null) return false;
    return l < 0.35;
  }
  // The style element has no id. A page cannot find it by name. If the page
  // removes it, the next apply puts it back.
  function style() {
    if ((!sheet || !sheet.isConnected) && document.documentElement) {
      sheet = document.createElement("style");
      sheet.textContent = CSS;
      (document.head || document.documentElement).appendChild(sheet);
    }
  }
  function apply() {
    var root = document.documentElement;
    if (!root) return;
    var dark = on && measured === true;
    if (on && !dark) { style(); root.classList.add(CLASS); }
    else { root.classList.remove(CLASS); }
    // Our own class change is no news.
    if (obs) obs.takeRecords();
  }
  function measure() {
    if (!on) return;
    measured = isDark();
    apply();
  }
  function later() {
    if (timer) return;
    timer = setTimeout(function () { timer = 0; measure(); }, 250);
  }
  function watch() {
    if (watching || !document.documentElement) return;
    watching = true;
    // A page that changes its own theme sets a class or a style on html or body.
    obs = new MutationObserver(later);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style", "data-theme"] });
    document.addEventListener("DOMContentLoaded", measure);
    W.addEventListener("load", measure);
    if (W.matchMedia) {
      var mq = W.matchMedia("(prefers-color-scheme: dark)");
      if (mq.addEventListener) mq.addEventListener("change", later);
    }
  }
  W.__cruxxDusk = {
    update: function (cfg) {
      on = !!(cfg && cfg.on);
      if (on) {
        // Until the page is measured, it is taken for light.
        if (document.readyState !== "loading") measured = isDark();
        watch();
      }
      apply();
    }
  };
  W.__cruxxDusk.update(config);
}

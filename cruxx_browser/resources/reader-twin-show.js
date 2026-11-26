/* Copyright (c) 2026 Office Commun. MIT License.
 * Upstream: Sources/Search/Reader.swift:550-556 (Reader.show) shows the twin in the
 * page that the guess would have used. New code for this browser: our reader (reader.js)
 * has no "present" function, so this draws the twin the same way reader.js draws an
 * article (same theme object, same page). The HTML comes from markdown.py, which
 * escapes every text and rebuilds every tag. */
function (config) {
  "use strict";
  var doc = document, theme = config.theme;
  var css = "body{margin:0;background:" + theme.background + ";color:" + theme.foreground +
    ";font:18px/1.7 serif}main{max-width:70ch;margin:0 auto;padding:3rem 1.5rem}" +
    "a{color:" + theme.accent + "}img,video{max-width:100%;height:auto}" +
    "pre,code{background:" + theme.lighter_background + ";padding:.1em .3em;overflow:auto}" +
    "blockquote{border-left:3px solid " + theme.muted + ";margin-left:0;padding-left:1em;color:" + theme.light_foreground + "}" +
    "h1,h2,h3{line-height:1.25}.office-from{font:12px sans-serif;color:" + theme.muted +
    ";text-transform:uppercase;letter-spacing:.06em;margin:0 0 2rem}" +
    ".office-wide{overflow-x:auto}table{border-collapse:collapse}td,th{border:1px solid " +
    theme.muted + ";padding:.3em .6em}.office-part{font-weight:600}";
  while (doc.head.firstChild) doc.head.removeChild(doc.head.firstChild);
  while (doc.body.firstChild) doc.body.removeChild(doc.body.firstChild);
  var meta = doc.createElement("meta");
  meta.name = "viewport"; meta.content = "width=device-width, initial-scale=1";
  var style = doc.createElement("style");
  style.textContent = css;
  var t = doc.createElement("title");
  t.textContent = config.title || "";
  doc.head.appendChild(meta); doc.head.appendChild(style); doc.head.appendChild(t);
  var main = doc.createElement("main");
  var h1 = doc.createElement("h1");
  h1.textContent = config.title || "";
  var from = doc.createElement("p");
  from.className = "office-from";
  from.textContent = config.from || "";
  var wrap = doc.createElement("div");
  wrap.innerHTML = config.html;
  main.appendChild(h1); main.appendChild(from); main.appendChild(wrap);
  doc.body.removeAttribute("class");
  doc.body.removeAttribute("style");
  doc.body.appendChild(main);
  window.scrollTo(0, 0);
}

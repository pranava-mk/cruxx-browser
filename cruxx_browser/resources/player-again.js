/* Copyright (c) 2026 Office Commun. MIT License.
 * Upstream: Sources/Search/Player.swift:51-61 (Player.again, copied as it is).
 * Changed only for this browser: the wrapper "function () { ... }" (tab.py runs it
 * in the isolated world "cruxx", top frame only). */
function () {
  var held = window.__officeStilled || [];
  window.__officeStilled = null;
  held.forEach(function (el) {
    if (!el.paused || !el.isConnected) return;
    var played = el.play();
    if (played && played.catch) played.catch(function () {});
  });
  return held.length;
}

/* Copyright (c) 2026 Office Commun. MIT License.
 * Upstream: Sources/Search/Player.swift:36-47 (Player.still, copied as it is).
 * Changed only for this browser: the wrapper "function () { ... }" (tab.py runs it
 * in the isolated world "cruxx", top frame only). The pause runs when the user
 * presses it, and never before. */
function () {
  var held = [];
  document.querySelectorAll('audio, video').forEach(function (el) {
    if (el.paused) return;
    held.push(el);
    el.pause();
  });
  window.__officeStilled = held;
  return held.length;
}

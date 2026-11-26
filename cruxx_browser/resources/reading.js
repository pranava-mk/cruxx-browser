/* Copyright (c) 2026 Office Commun. MIT License.
 * Upstream: Sources/Search/Tab.swift:3883-3899 (ScrollRelay.script, copied as it
 * is). Changed only for this browser: the handler name "cruxxRead" (was
 * "officeScroll"); the wrapper "function (config) { ... }" (tab.py runs it in the
 * isolated world "cruxx", top frame only); and the flag "on", so that nothing is
 * sent while the setting is off. The page is told apart by "__cruxxRead" so that
 * a second run only changes the flag. Python checks the numbers again
 * (sidefold.reading_fraction). */
function (config) {
  var on = !!(config && config.on);
  if (window.__cruxxRead) { window.__cruxxRead.set(on); return; }
  (function () {
    var waiting = false;
    function tell() {
      if (!on) return;
      var root = document.documentElement;
      var y = window.scrollY || root.scrollTop || 0;
      var ceiling = Math.max(1, (root.scrollHeight || 0) - window.innerHeight);
      var screens = (root.scrollHeight || 0) / Math.max(1, window.innerHeight);
      window.webkit.messageHandlers.cruxxRead.postMessage({ y: y, max: ceiling, screens: screens });
    }
    window.__cruxxRead = { set: function (value) { on = !!value; tell(); } };
    window.addEventListener('scroll', function () {
      if (waiting) return;
      waiting = true;
      requestAnimationFrame(function () { waiting = false; tell(); });
    }, { passive: true });
    tell();
  })();
}

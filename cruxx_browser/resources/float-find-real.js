/* Copyright (c) 2026 Office Commun. MIT License.
 * Upstream: Sources/Search/Float.swift:1209-1223 (Isolate.real, filter copied as
 * it is, commit fb50400). Changed only for this browser: "heard" is the
 * fallback test of upstream (not muted, volume above 0), because the window
 * already asks WebKit if the tab plays sound; the filter runs inside the find
 * of float-find.js, in the isolated world, top frame only.
 *
 * Use: this is float-find.js for a video that floats on its own, from any
 * site. It marks only a video that somebody watches: heard, 10 s or longer,
 * 320x180 or bigger, and not a preview or a thumbnail in a link.
 */
(function () {
  function real(v) {
    var heard = !v.muted && v.volume > 0;
    if (!heard) return false;
    if (isFinite(v.duration) && v.duration > 0 && v.duration < 10) return false;
    var b = v.getBoundingClientRect();
    if (v.videoWidth > 0 && b.width > 0 && b.height > 0 && b.width * b.height < 320 * 180) return false;
    for (var up = v; up && up !== document.body && up !== document.documentElement; up = up.parentElement) {
      if (up !== v && up.tagName === 'A' && up.hasAttribute('href')) return false;
      var name = up.tagName + ' ' + (up.id || '') + ' ' + (typeof up.className === 'string' ? up.className : '');
      if (/(^|[\s_-])(preview|thumbnail)(?=$|[\s_-])/i.test(name) || /(^|[\s_-])(preview|thumbnail)[A-Z]/.test(name)) return false;
    }
    return true;
  }
  var old = document.querySelectorAll("video[data-cruxx-float]");
  for (var i = 0; i < old.length; i++) { old[i].removeAttribute("data-cruxx-float"); }
  var best = null, bestArea = 0;
  var videos = document.querySelectorAll("video");
  for (var j = 0; j < videos.length; j++) {
    var v = videos[j], r = v.getBoundingClientRect();
    var w = Math.min(r.right, window.innerWidth) - Math.max(r.left, 0);
    var h = Math.min(r.bottom, window.innerHeight) - Math.max(r.top, 0);
    if (w <= 0 || h <= 0) { continue; }
    if (getComputedStyle(v).visibility === "hidden") { continue; }
    if (v.paused || v.ended || v.readyState <= 2 || !real(v)) { continue; }
    if (w * h > bestArea) { best = v; bestArea = w * h; }
  }
  if (best) { best.setAttribute("data-cruxx-float", "1"); }
  return best !== null;
})()

/* Copyright (c) 2026 Office Commun. MIT License.
 * Upstream: Sources/Search/SiteStyles.swift:84-97 (SiteStyles.apply, copied as it
 * is). Changed only for this browser: the element id "cruxx-style" (was
 * "office-style"). Python runs it in the isolated world "cruxx", top frame only,
 * with the CSS as a JSON argument (sitestyles.script, sitestyles.live). The CSS is
 * text in a style element, never markup. */
function (css) {
  var sheet = document.getElementById('cruxx-style');
  if (!sheet) {
    if (!css) return;
    sheet = document.createElement('style');
    sheet.id = 'cruxx-style';
  }
  sheet.textContent = css;
  var last = function () { document.documentElement.appendChild(sheet); };
  last();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', last, { once: true });
}

function (config) {
  // Link clicks of the top frame. Runs in the isolated world "cruxx", in the
  // top frame only. Thus a click in an iframe never gets here. It never
  // starts a navigation of its own. It does one of three things:
  //  1. It removes click trackers from the link for this one click.
  //  2. It tells Python about a click that needs the browser (handler "cruxxClick").
  //  3. For an http link, it asks Python to open it. Python tries https first.
  // Python checks every message again.
  var W = window;
  if (W.__cruxxClick) { W.__cruxxClick.update(config); return; }
  var cfg = {};

  function post(message) {
    try {
      W.webkit.messageHandlers.cruxxClick.postMessage(JSON.stringify(message));
    } catch (e) { /* no handler: do nothing */ }
  }

  function nameOf(piece) {
    var raw = piece.split("=")[0].replace(/\+/g, " ");
    try { raw = decodeURIComponent(raw); } catch (e) { /* keep the raw name */ }
    return raw.toLowerCase();
  }

  function tracks(name, host) {
    var t = cfg.track;
    if (name.indexOf(t.prefix) === 0 || t.names.indexOf(name) >= 0) return true;
    var sites = t.sites[name];
    if (!sites) return false;
    return sites.some(function (s) { return host === s || host.slice(-s.length - 1) === "." + s; });
  }

  // Same rules as cleanlink.py.
  function clean(href) {
    var url;
    try { url = new URL(href); } catch (e) { return href; }
    if (url.protocol !== "http:" && url.protocol !== "https:") return href;
    var hash = "", base = href, cut = href.indexOf("#");
    if (cut >= 0) { hash = href.slice(cut); base = href.slice(0, cut); }
    var q = base.indexOf("?");
    if (q < 0 || q === base.length - 1) return href;
    var pieces = base.slice(q + 1).split("&");
    var names = pieces.map(nameOf);
    if (names.some(function (n) { return cfg.track.signatures.indexOf(n) >= 0; })) return href;
    var host = url.hostname.toLowerCase();
    var kept = pieces.filter(function (p, i) { return !tracks(names[i], host); });
    if (kept.length === pieces.length) return href;
    return base.slice(0, q) + (kept.length ? "?" + kept.join("&") : "") + hash;
  }

  // True for an http address that Python may try as https.
  function upgradable(href) {
    var url;
    try { url = new URL(href); } catch (e) { return false; }
    if (url.protocol !== "http:" || (url.port && url.port !== "80")) return false;
    var host = url.hostname.toLowerCase().replace(/^\[|\]$/g, "");
    if (!host || host.indexOf(".") < 0 || host.indexOf(":") >= 0) return false;
    if (/^[0-9.]+$/.test(host)) return false;
    return !/\.(localhost|test|local)$/.test(host);
  }

  function peekHeld(ev) {
    if (ev.metaKey) return false;
    var have = [ev.altKey, ev.shiftKey, ev.ctrlKey].join();
    var want = { "alt": "true,false,false", "shift": "false,true,false",
                 "alt+shift": "true,true,false", "alt+ctrl": "true,false,true" }[cfg.peek];
    return !!want && have === want;
  }

  function noHash(href) {
    var cut = href.indexOf("#");
    return cut < 0 ? href : href.slice(0, cut);
  }

  function onClick(ev) {
    if (ev.button !== 0 || !ev.target || !ev.target.closest) return;
    var a = ev.target.closest("a[href]");
    if (!a || a.hasAttribute("download")) return;
    var href = a.href;
    if (typeof href !== "string" || !/^https?:/i.test(href)) return;
    var target = (a.getAttribute("target") || "").toLowerCase();
    var base = document.querySelector("base[target]");
    if (!target && base) target = (base.getAttribute("target") || "").toLowerCase();
    var here = target === "" || target === "_self" || target === "_top" || target === "_parent";
    var shown = cfg.clean ? clean(href) : href;
    // Only a click of the user may ask for a new tab, a card or a load.
    if (ev.isTrusted && here && cfg.peek && peekHeld(ev)) {
      ev.preventDefault(); post({ k: "peek", u: shown }); return;
    }
    var mod = ev.altKey && !ev.shiftKey && !ev.ctrlKey && !ev.metaKey;
    if (ev.isTrusted && here && cfg.split && mod) {
      ev.preventDefault(); post({ k: "split", u: shown }); return;
    }
    if (ev.isTrusted && here && cfg.pin && noHash(href) !== noHash(W.location.href)) {
      ev.preventDefault(); post({ k: "pin", u: shown }); return;
    }
    var plain = !ev.altKey && !ev.shiftKey && !ev.ctrlKey && !ev.metaKey;
    if (ev.isTrusted && here && plain && cfg.https && upgradable(shown)
        && noHash(shown) !== noHash(W.location.href)) {
      ev.preventDefault(); post({ k: "nav", u: shown }); return;
    }
    if (shown !== href) {
      // Change the link for this click only. The page gets its link back.
      var old = a.getAttribute("href");
      a.setAttribute("href", shown);
      setTimeout(function () { if (old === null) a.removeAttribute("href"); else a.setAttribute("href", old); }, 0);
    }
    post({ k: "click", u: shown });
  }

  W.__cruxxClick = {
    update: function (c) { cfg = c || {}; }
  };
  cfg = config || {};
  W.addEventListener("click", onClick, true);
}

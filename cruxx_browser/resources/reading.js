function (config) {
  // How far the page is scrolled. Runs in the isolated world "cruxx", in the
  // top frame only. It sends one number from 0 to 1 (handler "cruxxRead"),
  // at most once in 100 ms. It runs only while the setting is on.
  // Python checks the number again.
  var W = window;
  if (W.__cruxxRead) { W.__cruxxRead.set(config && config.on); return; }
  var on = false, queued = false, last = 0;

  function fraction() {
    var d = document.documentElement, b = document.body;
    var total = Math.max(d ? d.scrollHeight : 0, b ? b.scrollHeight : 0);
    var room = total - W.innerHeight;
    if (!(room > 0)) return 0;
    var top = W.scrollY || (d ? d.scrollTop : 0) || 0;
    return Math.min(1, Math.max(0, top / room));
  }

  function send() {
    queued = false;
    last = Date.now();
    try {
      W.webkit.messageHandlers.cruxxRead.postMessage(fraction());
    } catch (e) { /* no handler: do nothing */ }
  }

  function onScroll() {
    if (!on || queued) return;
    queued = true;
    W.requestAnimationFrame(function () {
      var wait = 100 - (Date.now() - last);
      if (wait <= 0) send(); else setTimeout(send, wait);
    });
  }

  W.__cruxxRead = {
    set: function (value) {
      on = !!value;
      if (on) send();
    }
  };
  on = !!(config && config.on);
  W.addEventListener("scroll", onScroll, { passive: true, capture: true });
  if (on) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", send);
    } else {
      send();
    }
  }
}

"""The side panel with a website. One WebView, the context of the space.

Upstream: SidePanel.swift:105-175 (showSiteInPanel, toggleSitePanel,
sitePanelToTab, sitePanelFollowsSpace, closeSidePanel). It is an ordinary
page of the window's space, signed in where that space's tabs are, never a
private tab's. Links it opens in a new window go to a tab. The address is on
the panel's own line.
"""

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2  # noqa: E402

from . import motion, panelsites, security  # noqa: E402


class SitePanel(Gtk.Revealer):
    def __init__(self, win):
        super().__init__(transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT)
        self.win = win
        self.view = None
        self.space = None
        self._syncing = False
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.get_style_context().add_class("cruxx-panel")
        box.set_size_request(panelsites.WIDTH_START, -1)
        box.set_border_width(8)
        head = Gtk.Box(spacing=6)
        self.picker = Gtk.ComboBoxText()
        for name, _url in panelsites.OFFERED:
            self.picker.append(name, name)
        self.picker.append("", "Other")
        self.picker.connect("changed", self._on_pick)
        head.pack_start(self.picker, False, False, 0)
        self.address = Gtk.Label(xalign=0, ellipsize=3)
        self.address.get_style_context().add_class("muted")
        head.pack_start(self.address, True, True, 0)
        tab = Gtk.Button(label="Open as tab")
        tab.connect("clicked", lambda *_: self.to_tab())
        head.pack_end(tab, False, False, 0)
        box.pack_start(head, False, False, 0)
        self.holder = Gtk.Box()
        box.pack_start(self.holder, True, True, 0)
        self.add(box)
        self.box = box
        self.show_all()
        self.set_reveal_child(False)
        self.set_no_show_all(False)

    def is_open(self):
        return self.get_reveal_child()

    def current_url(self):
        if self.view is not None and self.view.get_uri():
            return self.view.get_uri()
        return ""

    def show_site(self, url):
        """Put URL in the panel. Return False if it may not go there.

        Upstream: Browser.showSiteInPanel. The same site shown closes it.
        """
        win = self.win
        if not win.store.settings["panel_sites"] or not panelsites.allowed(url) \
                or not security.loadable(url):
            return False
        if self.is_open() and self.view is not None and self.space is win.space \
                and url == self.current_url():
            self.close()
            return True
        self._load(url)
        # The slide honours reduce motion (upstream fold: out 0.26 s).
        self.set_transition_duration(motion.ms(motion.FOLD_OUT_MS))
        self.set_reveal_child(True)
        win.set_option("panel_site", url)
        return True

    def toggle(self):
        """Upstream: Browser.toggleSitePanel."""
        win = self.win
        if not win.store.settings["panel_sites"]:
            return False
        if self.is_open():
            self.close()
        else:
            self.show_site(panelsites.last_or_first(win.store.settings["panel_site"]))
        return True

    def _load(self, url):
        win = self.win
        if self.view is not None and self.space is not win.space:
            self._drop()
        if self.view is None:
            manager = WebKit2.UserContentManager()
            settings = WebKit2.Settings()
            security.apply_settings(settings, win.opts.dev, None)
            self.view = WebKit2.WebView(user_content_manager=manager, settings=settings,
                                        web_context=win.space_context(win.space))
            self.space = win.space
            self.view.connect("create", self._on_create)
            self.view.connect("decide-policy", self._on_policy)
            self.view.connect("notify::uri", self._on_uri)
            self.view.show()
            self.holder.pack_start(self.view, True, True, 0)
        self.view.load_uri(url)
        self._sync_picker(url)

    def _drop(self):
        if self.view is not None:
            self.view.destroy()
            self.view = None
            self.space = None

    def close(self):
        """Upstream: closeSidePanel. The page goes too."""
        self.set_transition_duration(motion.ms(motion.FOLD_IN_MS))
        self.set_reveal_child(False)
        self._drop()
        self.address.set_text("")

    def to_tab(self):
        """Upstream: sitePanelToTab. The page as a tab, and the panel closes."""
        url = self.current_url()
        if not url:
            return
        self.close()
        self.win.open_tab(url)

    def follow_space(self):
        """Upstream: sitePanelFollowsSpace. A new space loads the page in its context."""
        if self.is_open() and self.view is not None and self.space is not self.win.space:
            url = self.current_url() or panelsites.last_or_first("")
            self._load(url)

    def _sync_picker(self, url):
        self._syncing = True
        try:
            for name, site in panelsites.OFFERED:
                if url == site:
                    self.picker.set_active_id(name)
                    break
            else:
                self.picker.set_active_id("")
        finally:
            self._syncing = False
        self.address.set_text(url)

    def _on_pick(self, combo):
        if self._syncing:
            return
        url = dict(panelsites.OFFERED).get(combo.get_active_id() or "")
        if url:
            self._load(url)
            self.win.set_option("panel_site", url)

    def _on_uri(self, view, _pspec):
        uri = view.get_uri() or ""
        if uri:
            self.address.set_text(uri)

    def _on_create(self, view, action):
        # Links that open a new window go to a tab.
        uri = action.get_request().get_uri()
        if uri and security.loadable(uri):
            GLib.idle_add(self.win.open_tab, uri)
        return None

    def _on_policy(self, view, decision, kind):
        types = WebKit2.PolicyDecisionType
        if kind not in (types.NAVIGATION_ACTION, types.NEW_WINDOW_ACTION):
            return False
        uri = decision.get_navigation_action().get_request().get_uri()
        if kind == types.NEW_WINDOW_ACTION:
            decision.ignore()
            if uri and security.loadable(uri):
                GLib.idle_add(self.win.open_tab, uri)
            return True
        if security.scheme_decision(uri, True) != "allow":
            decision.ignore()
            return True
        return False

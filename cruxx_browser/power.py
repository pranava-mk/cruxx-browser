"""Power saver state, for "Save power on battery". Pure part, no Gtk.

The window asks UPower (OnBattery) and power-profiles-daemon (ActiveProfile)
over D-Bus. Both send a signal when the value changes. Nothing polls.
This module only turns the answers into one yes or no.
"""

POWER_SAVER = "power-saver"


def is_light(on_battery, profile):
    """Return True if motion should be simple: on battery, or in the power saver profile."""
    return bool(on_battery) or profile == POWER_SAVER


class Watch:
    """Follow the power state over D-Bus. Call CALLBACK when it changes.

    It reads UPower (OnBattery) and power-profiles-daemon (ActiveProfile).
    Each one is optional. A missing service counts as "no". It does not poll.
    """

    SERVICES = (
        ("org.freedesktop.UPower", "/org/freedesktop/UPower",
         "org.freedesktop.UPower", "OnBattery"),
        ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles",
         "net.hadess.PowerProfiles", "ActiveProfile"),
    )

    def __init__(self, callback):
        from gi.repository import Gio
        self._callback = callback
        self._proxies = []
        self.on_battery = False
        self.profile = ""
        for name, path, iface, prop in self.SERVICES:
            try:
                proxy = Gio.DBusProxy.new_for_bus_sync(
                    Gio.BusType.SYSTEM, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,
                    name, path, iface, None)
            except Exception:  # GLib.Error: no bus or no service
                continue
            if proxy.get_name_owner() is None:
                continue
            proxy.connect("g-properties-changed", self._changed, prop)
            self._proxies.append((proxy, prop))
        self._read()

    def _read(self):
        for proxy, prop in self._proxies:
            value = proxy.get_cached_property(prop)
            if value is None:
                continue
            if prop == "OnBattery":
                self.on_battery = bool(value.unpack())
            else:
                self.profile = str(value.unpack())

    def _changed(self, _proxy, _changed, _invalid, _prop):
        self._read()
        self._callback()

    @property
    def light(self):
        return is_light(self.on_battery, self.profile)

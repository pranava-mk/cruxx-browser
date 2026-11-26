"""Omarchy theme: parse colors.toml, build GTK CSS, watch for changes."""

import logging
import os
import re
import tomllib

from . import motion, spaces

log = logging.getLogger(__name__)

COLOR_KEYS = (
    "accent", "selection", "muted", "background", "dark_background",
    "lighter_background", "foreground", "light_foreground", "red",
)
FALLBACK = {
    "mode": "dark",
    "accent": "#7aa2f7",
    "selection": "#33467c",
    "muted": "#565f89",
    "background": "#1a1b26",
    "dark_background": "#16161e",
    "lighter_background": "#292e42",
    "foreground": "#c0caf5",
    "light_foreground": "#d5d6db",
    "red": "#f7768e",
}
# The light palette for the look "Light" when the Omarchy theme is dark.
LIGHT = {
    "mode": "light",
    "accent": "#2e7de9",
    "selection": "#b6bfe2",
    "muted": "#8990b3",
    "background": "#f4f4f6",
    "dark_background": "#e6e7ec",
    "lighter_background": "#ffffff",
    "foreground": "#2a2e3d",
    "light_foreground": "#1f2230",
    "red": "#d4343f",
}
LOOKS = ("system", "light", "dark")
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


def state_dir():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "omarchy", "current")


def colors_path():
    return os.path.join(state_dir(), "theme", "colors.toml")


def parse(text):
    """Parse TOML TEXT. Return a colour dict. Return FALLBACK if bad."""
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, TypeError):
        return dict(FALLBACK)
    result = dict(FALLBACK)
    for key in COLOR_KEYS:
        if key not in data:
            continue
        value = data[key]
        if not isinstance(value, str) or not _HEX.fullmatch(value):
            return dict(FALLBACK)
        result[key] = value
    mode = data.get("mode")
    result["mode"] = "light" if mode == "light" else "dark"
    return result


def load(path=None):
    """Read the theme file. Return FALLBACK if it is missing or bad."""
    try:
        with open(path or colors_path(), "r", encoding="utf-8") as handle:
            return parse(handle.read())
    except (OSError, UnicodeDecodeError):
        return dict(FALLBACK)


def apply_look(colors, look):
    """Return the palette for the setting LOOK ("system", "light" or "dark").

    "system" keeps the Omarchy palette. A forced look that is the same as the
    mode of the Omarchy theme keeps it too. Else a built-in palette replaces it.
    """
    if look == "light" and colors.get("mode") != "light":
        return dict(LIGHT)
    if look == "dark" and colors.get("mode") != "dark":
        return dict(FALLBACK)
    return colors


# The grey steps of the design. Each one is the text colour mixed into a
# ground colour: a SOLID colour, never a see-through one. Light and dark
# themes use the same amounts. See docs/design-notes.md for the upstream names.
# Upstream uses ink opacities. Here each opacity is a blend amount (D6).
# Each step has two forms: NAME (over the page colour) and NAME_f (over the
# frame colour of the column, the strip and the rail).
INK_STEPS = {
    "muted_ink": 0.55,
    "faint_ink": 0.30,
    "ink70": 0.70,
    "hairline": 0.11,
    "wash": 0.075,
    "hover": 0.045,
    "tile": 0.04,
    "pin_live": 0.10,
    "close": 0.07,
    "ring": 0.35,
}
# The frame is the page colour with 4 percent of the text colour.
FRAME_STEP = 0.04
# Red edge of a refused field: 0.35 of red (Omnibox.swift:164).
RED_EDGE = 0.35


def _channels(colour):
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def mix(fg, bg, amount):
    """Return AMOUNT (0 to 1) of FG over BG as a solid "#rrggbb" colour.

    FG and BG are "#rrggbb". AMOUNT 0 gives BG. AMOUNT 1 gives FG.
    This replaces every see-through colour: the result hides nothing.
    """
    amount = min(1.0, max(0.0, float(amount)))
    mixed = [round(f * amount + b * (1.0 - amount))
             for f, b in zip(_channels(fg), _channels(bg))]
    return "#%02x%02x%02x" % tuple(mixed)


def frame_of(c):
    """Return the frame colour of the colour dict C."""
    return mix(c["foreground"], c["background"], FRAME_STEP)


def steps(c):
    """Return the solid grey steps of the colour dict C, with the _f forms."""
    frame = frame_of(c)
    out = {"frame": frame}
    for name, amount in INK_STEPS.items():
        out[name] = mix(c["foreground"], c["background"], amount)
        out[name + "_f"] = mix(c["foreground"], frame, amount)
    out["red_edge"] = mix(c["red"], c["background"], RED_EDGE)
    return out


# The quick fade of the design: ease-out. See motion.py.
QUICK = "%dms ease-out" % motion.QUICK_MS


def css(c):
    """Return GTK CSS for colour dict C. All values are validated.

    Every colour is solid. Nothing shows through a surface.
    """
    values = dict(c)
    values.update(steps(c))
    values["quick"] = QUICK
    return _CSS.format(**values) + _space_css(values["frame"], c)


def _space_css(frame, c):
    """Return the CSS for the colours of the spaces.

    The window carries the class "space-N" for the colour N of the current
    space. The column and the strip then wear a little of that colour over
    their own. N = 0 has no rule: no wash. The tint classes colour the dot.
    """
    dark = c.get("mode") != "light"
    out = []
    for index in range(1, len(spaces.COLOURS)):
        colour = spaces.colour_hex(index)
        strength = spaces.wash_strength(index, dark)
        out.append(
            ".space-{i} .cruxx-sidebar, .space-{i} .cruxx-strip "
            "{{ background-color: {washed}; }}\n"
            ".tint-{i} {{ color: {colour}; }}\n"
            ".cruxx-spacedot.tint-{i}, .cruxx-spacebtn.tint-{i} "
            "{{ background-color: {t14}; }}\n"
            ".cruxx-spacedot.tint-{i}.hover {{ background-color: {t24}; }}\n"
            ".cruxx-spacebtn.tint-{i}.live {{ background-color: {t18}; }}\n"
            ".cruxx-swatch.swatch-{i} {{ background-color: {colour}; }}\n".format(
                i=index, colour=colour, washed=mix(colour, frame, strength),
                t14=mix(colour, frame, 0.14), t24=mix(colour, frame, 0.24),
                t18=mix(colour, frame, 0.18)))
    return "".join(out)


_CSS = """
/* The frame colour by name. The wash of a space blends over it (spacegrad.py). */
@define-color cruxx_frame {frame};
/* Fonts: no family is set here. All text uses the GTK system font.
   Sizes in px are the upstream point sizes. Weights: 400, 500, 600, 700. */
window, .background {{ background-color: {background}; color: {foreground}; font-size: 13px; }}
entry {{ background-color: {lighter_background}; color: {light_foreground};
  border: 1px solid {hairline}; border-radius: 9px; padding: 4px 8px; box-shadow: none;
  font-size: 12.5px; }}
entry:focus {{ border-color: {accent}; }}
button {{ background-image: none; background-color: transparent;
  color: {foreground}; border: 1px solid transparent; border-radius: 8px;
  box-shadow: none; text-shadow: none; }}
button:hover {{ background-color: {hover}; }}
button:active, button:checked {{ background-color: {wash}; }}
/* Focus ring: the upstream selection outline, ink 0.35, as a solid colour. */
button:focus {{ outline: 1px solid {ring}; outline-offset: -2px; -gtk-outline-radius: 8px; }}
.cruxx-panel {{ background-color: {frame}; border-left: 1px solid {hairline_f}; }}
.cruxx-panel list, .cruxx-panel row {{ background-color: transparent; color: {foreground}; }}
.cruxx-panel row {{ border-radius: 9px; padding: 2px 4px; }}
.cruxx-panel row:hover {{ background-color: {hover_f}; }}
.cruxx-panel row:selected, .cruxx-panel row:selected label {{
  background-color: {wash_f}; color: {foreground}; }}
.cruxx-panel row:focus {{ outline: 1px solid {ring}; outline-offset: -2px; -gtk-outline-radius: 9px; }}
infobar, infobar box {{ background-color: {lighter_background}; color: {light_foreground}; }}
infobar button {{ padding: 2px 10px; border-color: {hairline}; }}
.private label {{ font-style: italic; color: {accent}; }}
.muted {{ color: {muted_ink}; }}
.error {{ color: {red}; }}
progressbar progress {{ background-color: {accent}; }}
/* Popovers, menus and tooltips are opaque. Upstream menu font 13, row 6, panel 12. */
popover, popover.background, popover box, popover modelbutton {{ background-color: {background};
  color: {foreground}; }}
popover.background {{ border: 1px solid {hairline}; border-radius: 12px; }}
popover modelbutton:hover {{ background-color: {wash}; }}
menu, .menu, .context-menu {{ background-color: {background}; color: {foreground};
  border: 1px solid {hairline}; border-radius: 12px; padding: 4px; font-size: 13px; }}
menuitem {{ border-radius: 6px; padding: 5px 10px; font-size: 13px; }}
menuitem:hover {{ background-color: {wash}; }}
tooltip, tooltip.background {{ background-color: {background}; color: {foreground};
  border: 1px solid {hairline}; border-radius: 8px; font-size: 12px; }}
tooltip * {{ background-color: transparent; color: {foreground}; }}
undershoot, overshoot {{ background: none; }}
scrollbar slider {{ background-color: {muted_ink}; }}
scrollbar.overlay-indicator:hover trough {{ background-color: {frame}; }}

/* Column and strip */
.cruxx-sidebar, .cruxx-strip {{ background-color: {frame};
  transition: background-color {quick}; }}
.cruxx-divider {{ background-color: {hairline_f}; min-width: 1px; min-height: 1px; }}
/* A hover fill on a tab row is instant. Doors fade in QUICK (upstream). */
.cruxx-row, .cruxx-pin, .cruxx-new, .cruxx-door {{
  border-radius: 9px; background-color: transparent; }}
.cruxx-door {{ transition: background-color {quick}, color {quick}; }}
.cruxx-addr {{ background-color: {hover_f}; border: none; border-radius: 9px; box-shadow: none;
  padding: 0 10px; min-height: 26px; font-size: 12px; color: {foreground}; }}
.cruxx-row label, .cruxx-new label {{ transition: color {quick}; }}
.cruxx-row label, .cruxx-new label {{ font-size: 12.5px; color: {muted_ink}; }}
.cruxx-title {{ font-size: 12.5px; }}
.cruxx-row.hover {{ background-color: {hover_f}; }}
.cruxx-row.hover label {{ color: {ink70}; }}
.cruxx-row.live {{ background-color: {wash_f}; }}
.cruxx-row.live label {{ color: {foreground}; }}
.cruxx-row.private label {{ font-style: italic; }}
/* Pin folder heading: name medium (PinFolderViews.swift:93). */
.cruxx-folder .cruxx-title {{ font-weight: 500; }}
.cruxx-pin {{ background-color: {tile_f}; color: {muted_ink}; }}
.cruxx-pin.hover {{ background-color: {hover_f}; color: {ink70}; }}
.cruxx-pin.live {{ background-color: {pin_live_f}; color: {foreground}; }}
.cruxx-new {{ color: {faint_ink}; }}
.cruxx-new label {{ color: {faint_ink}; }}
.cruxx-new.hover {{ background-color: {hover_f}; color: {ink70}; }}
.cruxx-new.hover label {{ color: {ink70}; }}
/* The close cross keeps its slot. Only its opacity changes (a reveal). */
.cruxx-close {{ color: {muted_ink}; background-color: transparent; border-radius: 50%;
  min-width: 15px; min-height: 15px; opacity: 0;
  transition: opacity {quick}, background-color {quick}, color {quick}; }}
.cruxx-row.hover .cruxx-close {{ opacity: 1; background-color: {close_f}; }}
.cruxx-audio {{ color: {muted_ink}; transition: color {quick}; }}
.cruxx-audio:hover {{ color: {ink70}; }}
.cruxx-door {{ color: {muted_ink}; padding: 0; border: none; min-width: 26px;
  min-height: 26px; border-radius: 8px; }}
.cruxx-door:hover, .cruxx-door:checked {{ background-color: {hover_f}; color: {ink70}; }}
.cruxx-door:active {{ background-color: {wash_f}; color: {foreground}; }}
.cruxx-door:focus {{ outline: 1px solid {ring}; outline-offset: -2px; -gtk-outline-radius: 8px; }}
/* Little window header (Little.swift:548). */
.cruxx-little-host {{ font-size: 12.5px; font-weight: 500; color: {muted_ink}; }}
/* Pinned tiles lie flush with the rows. */
flowboxchild {{ padding: 0; margin: 0; border-radius: 9px; }}
scrolledwindow.cruxx-scroll, scrolledwindow.cruxx-scroll viewport {{ background-color: transparent; }}
.cruxx-scroll undershoot, .cruxx-scroll overshoot {{ background: none; }}

/* Split panes, split rows and spaces */
.cruxx-pane {{ border: 2px solid transparent; border-radius: 10px; }}
.cruxx-pane.focus {{ border-color: {accent}; }}
paned.cruxx-split > separator {{ background-color: {hairline}; min-width: 5px; min-height: 5px; }}
.cruxx-row.paired {{ border-left: 3px solid {hairline_f}; border-radius: 3px 9px 9px 3px; }}
.cruxx-row.paired.live {{ border-left-color: {accent}; }}
/* The drop zone has an outline and no fill: the page stays visible. */
.cruxx-dropzone {{ background-color: transparent; border: 2px dashed {accent};
  border-radius: 10px; }}
.cruxx-spacedot, .cruxx-spacebtn {{ border-radius: 8px; background-color: transparent;
  color: {muted_ink}; transition: background-color {quick}, color {quick}; }}
.cruxx-spacedot.hover, .cruxx-spacebtn.hover {{ background-color: {hover_f};
  color: {ink70}; }}
.cruxx-spacebtn {{ color: {muted_ink}; }}
.cruxx-spacebtn.live {{ background-color: {wash_f}; color: {foreground}; }}
.cruxx-spacedot label, .cruxx-spacebtn label {{ font-size: 12px; font-weight: 500; }}
.cruxx-player {{ border-radius: 9px; border: 1px solid {hairline_f};
  background-color: transparent; transition: background-color {quick}; }}
.cruxx-player.hover {{ background-color: {hover_f}; }}
.cruxx-player label {{ font-size: 12.5px; color: {muted_ink}; }}
.cruxx-player.hover label {{ color: {ink70}; }}
.cruxx-tile {{ border-radius: 14px; border: 1px solid {hairline}; background-color: transparent;
  padding: 0 10px; font-size: 12px; color: {muted_ink}; box-shadow: none; }}
.cruxx-tile:hover {{ background-color: {hover}; }}
.cruxx-keep {{ font-size: 11px; padding: 0 2px; min-height: 0; min-width: 0; color: {muted_ink}; }}
.cruxx-capsule {{ background-color: {background}; border: 1px solid {hairline};
  border-radius: 999px; padding: 5px 9px; font-size: 11.5px; font-weight: 500;
  color: {foreground}; box-shadow: 0 3px 10px alpha(black, 0.10); }}
.cruxx-bmbar {{ background-color: {frame}; border-bottom: 1px solid {hairline_f}; }}
.cruxx-sidebar .cruxx-bmbar {{ border-bottom: none; }}
.cruxx-bookmark {{ border-radius: 6px; padding: 2px 7px; min-height: 0; min-width: 0;
  background-color: transparent; transition: background-color {quick}; }}
.cruxx-bookmark:hover {{ background-color: {hover_f}; }}
.cruxx-bookmark label {{ font-size: 12px; color: {muted_ink}; }}
.cruxx-dlbutton {{ background-color: {background}; border: 1px solid {hairline};
  border-radius: 999px; padding: 4px 9px; min-height: 0; min-width: 0; color: {foreground};
  box-shadow: 0 3px 10px alpha(black, 0.10); transition: background-color {quick}; }}
.cruxx-dlbutton:hover {{ background-color: {hover}; }}
.cruxx-dlbutton label {{ font-size: 11.5px; font-weight: 500; }}
.cruxx-newpage {{ color: {faint_ink}; font-size: 12.5px; }}
.cruxx-swatch {{ min-width: 20px; min-height: 20px; border-radius: 50%;
  border: 2px solid transparent; }}
.cruxx-swatch.swatch-0 {{ background-color: {tile}; border-color: {hairline}; }}
.cruxx-swatch.picked {{ border-color: {foreground}; }}
.cruxx-iconpick {{ border-radius: 8px; padding: 0; min-width: 28px; min-height: 28px;
  color: {muted_ink}; }}
.cruxx-iconpick.picked {{ background-color: {wash}; color: {foreground}; }}

/* Floating things. The scrim is opaque: it hides the page behind a prompt. */
.cruxx-scrim {{ background-color: {background}; }}
/* The omnibox field and its list: radius 14 (Omnibox.swift:157-216). */
.cruxx-card {{ background-color: {background}; border: 1px solid {hairline};
  border-radius: 14px; box-shadow: 0 8px 24px alpha(black, 0.10); }}
/* The peek page: radius 12 (Peek.swift:240). */
.cruxx-card.cruxx-peek {{ border-radius: 12px; box-shadow: 0 18px 60px alpha(black, 0.45); }}
.cruxx-peek-head {{ padding: 4px 8px 4px 14px; border-bottom: 1px solid {hairline}; }}
/* The tab switcher panel: radius 12 (TabSwitcher.swift:471). */
.cruxx-card.cruxx-switchcard {{ border-radius: 12px; }}
.cruxx-pin.floating {{ box-shadow: inset 0 0 0 1px {accent}; }}
.cruxx-num {{ font-size: 10px; color: {accent}; min-width: 10px; font-feature-settings: "tnum"; }}
/* A sleeping tab: the Mark dims itself (Mark.set_dim). The title dims here. */
.cruxx-row.dim label {{ opacity: 0.45; }}
.cruxx-row.dim.hover label {{ opacity: 0.85; }}
.cruxx-float-mark {{ font-size: 10px; color: {accent}; }}
.cruxx-card.refused {{ border-color: {red_edge}; }}
.cruxx-field {{ padding: 14px 22px; }}
.cruxx-hint {{ font-size: 15.5px; color: {faint_ink}; }}
.cruxx-list {{ padding: 6px; }}
.cruxx-card selection, .cruxx-find selection {{ background-color: {accent}; color: {background}; }}
.cruxx-card entry, .cruxx-field entry {{ background: none; border: none; box-shadow: none;
  padding: 0; min-height: 22px; font-size: 15.5px; color: {foreground}; caret-color: {foreground}; }}
.cruxx-field entry:focus {{ border: none; box-shadow: none; }}
.cruxx-offer {{ border-radius: 9px; background-color: transparent;
  transition: background-color {quick}; }}
.cruxx-offer.hover {{ background-color: {hover}; }}
.cruxx-offer.picked {{ background-color: {wash}; }}
.cruxx-offer .cruxx-key {{ font-size: 13px; color: {foreground}; }}
.cruxx-offer .cruxx-sub {{ font-size: 12px; color: {muted_ink}; }}
.cruxx-offer .cruxx-sym {{ color: {muted_ink}; }}
.cruxx-note {{ font-size: 13px; color: {muted_ink}; }}
.cruxx-status {{ background-color: {background}; border: 1px solid {hairline};
  border-radius: 999px; padding: 0 11px; min-height: 24px; font-size: 12px;
  color: {foreground}; box-shadow: 0 3px 12px alpha(black, 0.10); }}
.cruxx-find {{ background-color: {background}; border: 1px solid {hairline};
  border-radius: 999px; padding: 8px 8px 8px 16px; box-shadow: 0 5px 18px alpha(black, 0.12); }}
.cruxx-find.missed {{ border-color: {red_edge}; }}
.cruxx-find entry {{ background: none; border: none; box-shadow: none; padding: 0;
  min-height: 16px; font-size: 12.5px; color: {foreground}; caret-color: {foreground}; }}
.cruxx-find .cruxx-count {{ font-size: 10px; font-weight: 500; color: {muted_ink};
  font-feature-settings: "tnum"; }}
.cruxx-find.missed .cruxx-count {{ color: {red}; }}
.cruxx-find button {{ padding: 0; min-width: 24px; min-height: 24px; border: none;
  border-radius: 12px; color: {muted_ink};
  transition: background-color {quick}, color {quick}; }}
.cruxx-settings {{ background-color: {background}; }}
.cruxx-rail {{ background-color: {frame}; }}
.cruxx-nav {{ background-color: transparent; padding: 0 8px 8px 8px; }}
.cruxx-nav row {{ border-radius: 8px; padding: 0 10px; min-height: 30px;
  background-color: transparent; color: {muted_ink};
  transition: background-color {quick}, color {quick}; }}
.cruxx-nav row label {{ font-size: 13px; }}
.cruxx-nav row.cruxx-navgap {{ min-height: 0; padding: 0; }}
.cruxx-nav row:hover {{ background-color: {hover_f}; }}
.cruxx-nav row:selected {{ background-color: {background}; }}
.cruxx-nav row:selected label {{ font-weight: 500; }}
.cruxx-nav row:selected label, .cruxx-nav row:selected image {{ color: {foreground}; }}
.cruxx-nav row:focus {{ outline: 1px solid {ring}; outline-offset: -2px; -gtk-outline-radius: 8px; }}
.cruxx-nav row.empty {{ opacity: 0.4; }}
.cruxx-railtitle {{ font-size: 13px; font-weight: 600; color: {foreground}; }}
.cruxx-findfield {{ background-color: {background}; color: {foreground};
  border: 1px solid {hairline}; border-radius: 8px; min-height: 18px;
  padding: 3px 8px; font-size: 12.5px; box-shadow: none; }}
.cruxx-findfield:focus {{ border-color: {accent}; }}
.cruxx-badge {{ background-color: {background}; color: {foreground}; border-radius: 999px;
  padding: 0 6px; font-size: 10.5px; font-weight: 500; min-height: 17px;
  font-feature-settings: "tnum"; }}
.cruxx-pagehead {{ font-size: 17px; font-weight: 600; color: {foreground}; }}
.cruxx-group {{ font-size: 10.5px; font-weight: 600; letter-spacing: 0.5px;
  color: {muted_ink}; }}
button.cruxx-grouplink {{ padding: 0; min-height: 0; border: none; }}
button.cruxx-grouplink:hover {{ background-color: transparent; }}
button.cruxx-grouplink:hover label, button.cruxx-grouplink:hover image {{ color: {foreground}; }}
/* The settings card: radius 11 (Plate.swift:119-122). */
.cruxx-setcard {{ background-color: {tile}; border: 1px solid {hairline}; border-radius: 11px; }}
.cruxx-setrow {{ padding: 10px 14px; border-top: 1px solid {hairline};
  transition: background-color {quick}; }}
.cruxx-setrow.first {{ border-top-color: transparent; }}
.cruxx-setrow.lit {{ background-color: {wash}; }}
.cruxx-setrow.off {{ opacity: 0.5; }}
.cruxx-rowtitle {{ font-size: 13px; color: {foreground}; }}
.cruxx-rowdetail {{ font-size: 11.5px; color: {muted_ink}; }}
.cruxx-pill {{ font-size: 11px; color: {muted_ink}; background-color: {tile};
  border: 1px solid {hairline}; border-radius: 999px; padding: 2px 9px; }}
.cruxx-empty {{ font-size: 13px; color: {muted_ink}; padding: 14px; }}
.cruxx-subtitle {{ font-size: 13px; font-weight: 600; color: {foreground};
  margin-top: 14px; }}
.cruxx-key {{ font-size: 12px; color: {foreground}; }}
.cruxx-formrow {{ padding: 9px 0; }}
.cruxx-action {{ padding: 3px 12px; background-color: {tile}; color: {foreground};
  border-radius: 8px; min-height: 22px; font-size: 11.5px; }}
.cruxx-action:hover {{ background-color: {hover}; }}
.cruxx-action:active {{ background-color: {wash}; }}
.cruxx-action:disabled {{ color: {faint_ink}; }}
.cruxx-pop {{ background-color: {background}; border: 1px solid {hairline};
  border-radius: 12px; }}
.cruxx-pop .cruxx-subtitle {{ margin-top: 0; }}
switch {{ background-color: {wash}; border: 1px solid {hairline}; color: {foreground};
  border-radius: 999px; }}
switch:checked {{ background-color: {accent}; }}
switch slider {{ background-color: {foreground}; border: none; border-radius: 999px; }}

/* Looks of the Appearance page. The window carries the class of each switch. */
.roomy .cruxx-row label {{ font-size: 14px; }}
.contrast .cruxx-row label, .contrast .cruxx-row.hover label, .contrast .cruxx-pin {{
  color: {foreground}; }}
/* Press: upstream gives a scale of 0.97. GTK3 CSS cannot scale a widget, so a
   pressed fill one blend step stronger shows the press. New code. */
.give .cruxx-row.pressed, .give .cruxx-pin.pressed, .give .cruxx-new.pressed {{
  background-color: {wash_f}; }}
.cruxx-badge-pin {{ background-color: {red}; color: #ffffff; border-radius: 999px;
  font-size: 9px; font-weight: 700; padding: 0 4px; min-height: 12px; min-width: 6px;
  margin: 0; font-feature-settings: "tnum"; }}
.cruxx-loadline, .cruxx-loadline trough {{ min-height: 2px; background: none; border: none; }}
.cruxx-loadline progress {{ min-height: 2px; background-color: {accent}; border: none;
  border-radius: 0; }}

/* Reduced motion: the window gets the class "reduced". No transition then. */
window.reduced, window.reduced * {{ transition: none; }}
"""


class Watcher:
    """Watch the Omarchy theme files. Call CALLBACK after a 300 ms pause."""

    def __init__(self, callback):
        from gi.repository import Gio
        self._callback = callback
        self._source = 0
        self._monitors = []
        base = state_dir()
        # The "theme" entry is a symlink that Omarchy replaces.
        # A watch on its parent directory sees the replacement.
        targets = ((os.path.join(base, "theme.name"), False), (base, True))
        for path, is_dir in targets:
            gfile = Gio.File.new_for_path(path)
            try:
                monitor = (gfile.monitor_directory if is_dir else gfile.monitor_file)(
                    Gio.FileMonitorFlags.NONE, None)
            except Exception as exc:  # GLib.Error when path is missing
                log.debug("theme watch failed: %s", exc)
                continue
            monitor.connect("changed", self._changed)
            self._monitors.append(monitor)

    def _changed(self, *_args):
        from gi.repository import GLib
        if self._source:
            GLib.source_remove(self._source)
        self._source = GLib.timeout_add(300, self._fire)

    def _fire(self):
        self._source = 0
        self._callback()
        return False

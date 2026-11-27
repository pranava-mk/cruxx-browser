"""Command-line entry point for cruxx browser."""

import argparse
import logging
import os
import sys


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def build_parser():
    parser = _Parser(prog="cruxx-browser", add_help=False,
                     description="A small, fast, quiet WebKit browser.")
    parser.add_argument("urls", nargs="*", help="addresses to open as tabs")
    parser.add_argument("--dev", action="store_true", help="enable the web inspector")
    parser.add_argument("--verbose", action="store_true", help="debug logging")
    # Omarchy's omarchy-launch-browser sends --incognito to most browsers.
    parser.add_argument("--private", "--incognito", "--private-window",
                        dest="private", action="store_true", help="open a private tab")
    parser.add_argument("--launcher", action="store_true",
                        help="raise the browser with a new tab and its address field "
                             "(bind this command to a key in your compositor)")
    parser.add_argument("--test-url", help=argparse.SUPPRESS)
    parser.add_argument("--test-sleep", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--test-action", choices=("wall", "peek", "peek-adopt", "float",
                                                  "float-back", "settings", "settings-find",
                                                  "settings-appearance", "settings-general", "settings-privacy",
                                                  "settings-spaces", "settings-keyboard",
                                                  "settings-about", "pwsave",
                                                  "pwfill", "pin-putdown", "pin-home",
                                                  "pin-everywhere", "swipe", "swipe-new",
                                                  "swipe-back", "swipe-top", "swipe-mid",
                                                  "space-signins", "space-look",
                                                  "tab-menu", "tab-mute", "tab-move",
                                                  "tab-split", "tab-close",
                                                  "blank-field", "address-commands",
                                                  "look-dusk", "look-misc", "browse-misc",
                                                  "bookmarks-bar", "downloads-button", "switcher", "keywords", "popups", "sidebar-variants", "toolbar-left", "space-routes", "little", "popup-window", "settings-pass-f", "settings-pass-h", "settings-pass-i", "settings-pass-j",
                                                  "settings-tabs", "settings-browsing",
                                                  "privacy-misc", "click-frames", "pass-m-b", "pass-m-a"),
                        help=argparse.SUPPRESS)
    # Write a PNG of the main window just before a test run ends.
    parser.add_argument("--test-shot", metavar="FILE", help=argparse.SUPPRESS)
    parser.add_argument("--test-vault", choices=("memory",), help=argparse.SUPPRESS)
    parser.add_argument("--test-hold", type=int, default=6, help=argparse.SUPPRESS)
    parser.add_argument("--test-exit-after-load", action="store_true",
                        help=argparse.SUPPRESS)
    return parser


def parse_args(argv):
    """Parse ARGV (without the program name). Raise ValueError if bad."""
    return build_parser().parse_args(list(argv))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if "-h" in argv or "--help" in argv:
        print(build_parser().format_help())
        return 0
    try:
        opts = parse_args(argv)
    except ValueError as exc:
        print("cruxx-browser: %s" % exc, file=sys.stderr)
        return 2
    logging.basicConfig(
        level=logging.DEBUG if opts.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s")
    from .app import CruxxApp
    # A test run never joins a running instance.
    app = CruxxApp(parse_args, unique=not (opts.test_url or opts.test_action or opts.test_shot))
    status = app.run(["cruxx-browser"] + argv)
    code = app.exit_code or status
    # The store is closed and the disk queue is empty. Python must not free the
    # WebKit objects now: that crashed in g_object_unref at exit (R-9).
    logging.shutdown()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code & 0xFF if isinstance(code, int) else 1)


if __name__ == "__main__":
    sys.exit(main())

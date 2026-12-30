#!/usr/bin/env python3
"""Start RetroHome (also the entry point of the release builds)."""
import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _log_to_file():
    """Windowed release builds have no console: keep a log next to the settings."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from retrohome.paths import config_dir
    path = config_dir() / "retrohome.log"
    # one session per file is plenty, and it would grow for ever otherwise
    log = open(path, "w", encoding="utf-8", buffering=1)        # noqa: SIM115 - open until we exit
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log


def self_test():
    """RetroHome --self-test: check that a finished build has everything it needs, then exit.

    Draws the first screen without opening a window and loads the browser parts if they're included."""
    import tempfile
    home = tempfile.mkdtemp()
    os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", RETROHOME_SERVER="off", HOME=home,
                      USERPROFILE=home, APPDATA=home, LOCALAPPDATA=home, XDG_CONFIG_HOME=home, XDG_CACHE_HOME=home)
    import certifi

    from retrohome import __version__
    from retrohome.paths import resource
    from retrohome.ui.app import App
    from retrohome.ui.screens.browser_host import browser_available
    fonts = ("OpenSans-Light", "OpenSans-Regular", "OpenSans-SemiBold",
             "Inter-Regular", "Inter-SemiBold", "Phosphor-Fill")
    for part in (certifi.where(), resource("assets", "icon.png"), resource("assets", "sounds", "pulse-rare.ogg"),
                 *(resource("assets", "fonts", f"{name}.ttf") for name in fonts)):
        assert os.path.isfile(part), f"missing from this build: {part}"
    app = App()
    app.start(splash=True)
    for _ in range(3):
        app.frame(0.02)
    app.tasks.shutdown()
    has_browser = browser_available()
    if has_browser:
        import retrohome.browser  # noqa: F401
    print(f"RetroHome {__version__} is complete" + ("" if has_browser else " (without the browser)"))


def main():
    _log_to_file()
    if "--self-test" in sys.argv:
        self_test()
        return
    if len(sys.argv) > 1 and sys.argv[1] == "--browser":
        # the built-in browser runs as a second copy of this program
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        from retrohome.browser import main as browser_main
        browser_main()
        return
    if len(sys.argv) > 1 and sys.argv[1] == "--popup":      # so do the achievement pop-ups
        from retrohome.popup import main as popup_main
        popup_main()
        return
    try:
        import pygame  # noqa: F401
    except ImportError:
        print("RetroHome needs pygame-ce:  python -m pip install pygame-ce")
        sys.exit(1)
    from retrohome.ui.app import main as app_main
    app_main()


if __name__ == "__main__":
    main()

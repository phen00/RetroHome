#!/usr/bin/env python3
"""Start RetroHome (also the entry point of the release builds)."""
import os
import sys

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _log_to_file():
    """Release builds have no console, or one nobody sees (Game Mode): keep a log next to the settings.

    It has everything up to the end, also when the end is a crash outside Python. The one from the time
    before is kept, because after a crash RetroHome is usually started again first."""
    import faulthandler

    from retrohome.paths import config_dir
    helper = len(sys.argv) > 1 and sys.argv[1].startswith("--")     # --popup, --browser, --self-test
    no_console = sys.stdout is None or sys.stderr is None
    if not no_console and (helper or not getattr(sys, "frozen", False) or sys.stdout.isatty()):
        return
    path = config_dir() / "retrohome.log"
    if not helper:
        try:
            os.replace(path, path.with_name("retrohome-previous.log"))
        except OSError:
            pass                    # the first start
    log = open(path, "a" if helper else "w", encoding="utf-8", buffering=1)     # noqa: SIM115 - until we exit
    if no_console:
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    else:
        os.dup2(log.fileno(), 1)    # what libraries say on their way down goes there, too
        os.dup2(log.fileno(), 2)
        sys.stdout.reconfigure(line_buffering=True)
    faulthandler.enable(log)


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

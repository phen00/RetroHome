"""Tiny HTTP helpers (stdlib only)."""
import json
import os
import ssl
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import __version__

UA = f"RetroHome/{__version__} (+emulator frontend)"

# Where Linux distributions keep their trusted certificates (SteamOS/Arch, Debian/Ubuntu, Fedora, ...)
SYSTEM_CA_FILES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
                   "/etc/ssl/cert.pem", "/etc/ssl/ca-bundle.pem", "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem")


def make_context() -> ssl.SSLContext:
    """HTTPS context that works in the release builds too.

    A PyInstaller build carries the OpenSSL of the machine that built it, which looks for
    certificates where *that* machine kept them - on a Steam Deck there's nothing there, so every
    HTTPS request failed with CERTIFICATE_VERIFY_FAILED. Add certifi's bundle (shipped with the
    build) and the system's own bundle so verification always has something to check against.
    """
    ctx = ssl.create_default_context()
    extra = []
    try:
        import certifi
        extra.append(certifi.where())
    except ImportError:
        pass
    extra += [p for p in SYSTEM_CA_FILES if os.path.isfile(p)]
    if os.environ.get("SSL_CERT_FILE"):
        extra.append(os.environ["SSL_CERT_FILE"])
    for path in extra:
        try:
            ctx.load_verify_locations(cafile=path)
        except (OSError, ssl.SSLError):
            pass
    return ctx


SSL_CONTEXT = make_context()

RETRY_CODES = (429, 502, 503, 504)      # "slow down" and passing server trouble
RETRIES = 3
MAX_WAIT = 20.0


class HttpError(OSError):
    def __init__(self, code, msg="", retry_after=None):
        super().__init__(f"HTTP {code} {msg}".strip())
        self.code = code
        self.retry_after = retry_after      # seconds the server asked us to wait, if it said


def _get_once(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CONTEXT) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        after = e.headers.get("Retry-After", "") if e.headers else ""
        raise HttpError(e.code, e.reason, float(after) if after.isdigit() else None) from None


def get(url: str, timeout: float = 20) -> bytes:
    """Fetch a URL (call from a worker thread). A busy or rate-limiting server gets a few more tries,
    each after a longer pause."""
    for attempt in range(RETRIES + 1):
        try:
            return _get_once(url, timeout)
        except HttpError as e:
            if e.code not in RETRY_CODES or attempt == RETRIES:
                raise
            time.sleep(min(MAX_WAIT, e.retry_after if e.retry_after is not None else 2 ** attempt))
    raise AssertionError("unreachable")


def get_json(url: str, timeout: float = 30):
    return json.loads(get(url, timeout).decode("utf-8", "replace"))


IMAGE_MAGIC = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"RIFF")


def download_image(url: str, dest: Path, timeout: float = 20) -> bool:
    """Download an image to dest atomically. Returns False on 404 / non-image."""
    try:
        data = get(url, timeout)
    except HttpError as e:
        if e.code in (403, 404, 410):
            return False
        raise
    if not data.startswith(IMAGE_MAGIC):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, suffix=".part")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, dest)
    return True

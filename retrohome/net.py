"""Tiny HTTP helpers (stdlib only)."""
import hashlib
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


def _get_once(url: str, timeout: float, headers=None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for name, value in (headers or {}).items():
        req.add_unredirected_header(name, value)        # a key must not follow a redirect to another site
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CONTEXT) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        after = e.headers.get("Retry-After", "") if e.headers else ""
        raise HttpError(e.code, e.reason, float(after) if after.isdigit() else None) from None


def get(url: str, timeout: float = 20, headers=None) -> bytes:
    """Fetch a URL (call from a worker thread). A busy or rate-limiting server gets a few more tries,
    each after a longer pause."""
    for attempt in range(RETRIES + 1):
        try:
            return _get_once(url, timeout, headers) if headers else _get_once(url, timeout)
        except HttpError as e:
            if e.code not in RETRY_CODES or attempt == RETRIES:
                raise
            time.sleep(min(MAX_WAIT, e.retry_after if e.retry_after is not None else 2 ** attempt))
    raise AssertionError("unreachable")


def get_json(url: str, timeout: float = 30):
    return json.loads(get(url, timeout).decode("utf-8", "replace"))


class Cancelled(OSError):
    """The player stopped a download."""


def head(url: str, timeout: float = 20) -> dict:
    """Just the headers of a file (lowercase names), to see whether it changed."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CONTEXT) as r:
        return {k.lower(): v for k, v in r.headers.items()}


def download(url: str, dest: Path, progress=None, cancel=None, digest="") -> dict:
    """Stream a big file to dest and return its headers. The file only appears once it's complete, and
    only if it matches `digest` ("sha256:...") when the server published one."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=SSL_CONTEXT) as r, open(part, "wb") as f:
            if url.startswith("https:") and not r.geturl().startswith("https:"):
                raise OSError("the server switched to an insecure connection")
            headers = {k.lower(): v for k, v in r.headers.items()}
            total, got, checksum = int(headers.get("content-length") or 0), 0, hashlib.sha256()
            while chunk := r.read(1 << 18):
                if cancel and cancel():
                    raise Cancelled("Cancelled")
                f.write(chunk)
                checksum.update(chunk)
                got += len(chunk)
                if progress:
                    progress(got, total)
        if total and got != total:
            raise OSError("the download was cut off")
        if digest.startswith("sha256:") and digest[7:].lower() != checksum.hexdigest():
            raise OSError("the download was damaged")
        os.replace(part, dest)
        return headers
    finally:
        part.unlink(missing_ok=True)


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

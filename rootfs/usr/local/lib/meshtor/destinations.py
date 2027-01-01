"""Accept only web destinations that the local MeshTor gateway can carry."""
import base64
from hashlib import sha3_256
import ipaddress
import re
import socket
from urllib.parse import urlsplit

HOME = "http://127.0.0.1:9173/"
AHMIA = ("http", "juhanurmihxlp77nkq76byazcldy2hlmovfu2epvl5ankdibsot4csyd.onion")


def portal_address(uri):
    # The library and peer directory use same-document fragment links.
    return bool(uri) and uri.partition("#")[0] == HOME


def onion_host(host):
    """A v3 address can have additional labels before the service ID."""
    if not host.endswith(".onion"):
        return False
    key = host.split(".")[-2]
    if not re.fullmatch("[a-z2-7]{56}", key):
        return False
    data = base64.b32decode(key.upper())
    return data[-1] == 3 and data[32:34] == sha3_256(
        b".onion checksum" + data[:32] + data[-1:]).digest()[:2]


def address(text, *, typed=False):
    text = text.strip()
    if not text or len(text) > 8192 or "\\" in text or any(c.isspace() or not c.isprintable() for c in text):
        raise ValueError("Enter an HTTPS or .onion address.")
    if typed and "://" not in text:
        suffix = text.split("/", 1)[0].split(":", 1)[0].lower()
        text = ("http://" if suffix.endswith(".onion") else "https://") + text
    parts = urlsplit(text)
    host = parts.hostname or ""
    if (parts.scheme not in ("https", "http") or not host.isascii()
            or len(host) > 253 or "." not in host or parts.username is not None
            or host.split(".")[-1] in ("localhost", "local", "internal", "mesh", "home", "arpa", "lan", "invalid", "test")
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in host.split("."))):
        raise ValueError("Use a website hostname. Open .mesh names inside Internets.")
    if parts.port not in (None, 443 if parts.scheme == "https" else 80):
        raise ValueError("Use the standard web port.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("Enter a hostname, not an IP address.")
    if host.endswith(".onion"):
        if not onion_host(host):
            raise ValueError("Check the full v3 onion address.")
    elif parts.scheme != "https" or not re.fullmatch("[a-z][a-z0-9-]*", host.split(".")[-1]):
        raise ValueError("Use HTTPS for public websites.")
    return text


def site_key(uri):
    """Include the scheme and exact hostname. Ports are canonical in address()."""
    parts = urlsplit(address(uri))
    return parts.scheme, parts.hostname


def viewport(width, height):
    """Use common, centered CSS sizes without clipping a very small window."""
    def bucket(n, step):
        return n if n < step else n - n % step
    return bucket(width, 200), bucket(height, 100)


GARRETT = "agent.garrettstimpson.ca"
DASH = "dash.cloudflare.com"
WIDGET = "https://challenges.cloudflare.com"
# A consent form can redirect here. The account window intercepts the
# navigation before WebKit connects. The proxy never allows loopback.
ACCOUNT_PORT = 8787
RETURNS = {
    GARRETT: f"http://127.0.0.1:{ACCOUNT_PORT}/api/v1/oauth/garrett/callback",
    DASH: f"http://localhost:{ACCOUNT_PORT}/api/v1/oauth/cloudflare/callback",
}


def verification_frame(uri, *, temporary=False):
    """Exact origin only. Never grant the widget top-level navigation privileges."""
    # WebKit can create a local child document before loading the widget.
    # Do not accept other about: pages, fragments, query strings or data: URLs.
    if temporary and uri in ("about:blank", "about:srcdoc"):
        return True
    try:
        return uri.startswith(WIDGET + "/") and address(uri) == uri
    except (ValueError, TypeError, AttributeError):
        return False


def site_policy(scripts, reading=False, third_party=False, *, account=None, origin=None):
    # Garrett's private forms and QR code need no third-party widget or page scripts.
    if account is not None and (account not in (GARRETT, DASH) or scripts != (account == DASH)
                                or third_party or reading):
        raise ValueError("Invalid account policy")
    if reading:
        if scripts:
            raise ValueError("Text mode cannot run scripts")
        return ("default-src 'none'; script-src 'none'; style-src 'none'; font-src 'none'; "
                "img-src 'none'; connect-src 'none'; frame-src 'none'; media-src 'none'; "
                "worker-src 'none'; object-src 'none'; form-action 'none'; base-uri 'self'")

    # An additional engine-enforced CSP, independent of the site's own headers.
    sources = "'self' https:" if scripts and third_party else "'self'"
    forms = "'self'"
    frames = "'none'"
    if account is not None:
        if scripts:
            sources += " " + WIDGET
        forms += " " + RETURNS[account]
    if scripts and (account is not None or third_party):
        frames = WIDGET + " about:"
    script = sources + " 'unsafe-inline'" if scripts else "'none'"
    media = sources + " blob:" if scripts else "'none'"
    connect = sources if scripts else "'none'"
    if account == DASH:
        connect += " https://api.cloudflare.com"
    # The publisher supplies its origin check as an embedded CSS link. Scope
    # the stylesheet allowance to those exact origins in ordinary site views.
    # Leave other sites, script sources, text mode and account windows alone.
    styles = ""
    if account is None and origin in (AHMIA, ("https", "ahmia.fi")):
        styles = f"style-src-elem {sources} 'unsafe-inline' data:; "
    return (
        f"default-src 'none'; base-uri 'self'; form-action {forms}; "
        f"frame-src {frames}; worker-src 'none'; object-src 'none'; font-src 'none'; "
        f"img-src {sources} data:; style-src {sources} 'unsafe-inline'; "
        f"{styles}script-src {script}; media-src {media}; connect-src {connect}"
    )


def site_route(generation, host, scripts, first_port=None, *, account=False, confirm=False):
    """Run off the GTK thread. No system proxy or shared SOCKS fallback."""
    if not re.fullmatch("[a-f0-9]{24}", generation) or site_key("https://" + host)[1] != host:
        raise ValueError("Invalid browser session")
    if first_port is not None and (type(first_port) is not int or
                                   not (first_port == 443 or first_port == 80 and onion_host(host))):
        raise ValueError("Invalid first destination")
    early = "" if first_port is None else " " + str(first_port)
    if confirm:
        if first_port != 443 or account or onion_host(host):
            raise ValueError("Only public HTTPS retries use confirmed mode")
        early += " confirm"
    mode = "scripts" if scripts else "strict"
    if account:
        if host not in (GARRETT, DASH) or scripts or first_port is not None:
            raise ValueError("Invalid account route")
        mode = "account"
    owner = socket.socket(socket.AF_UNIX)
    try:
        owner.settimeout(1)
        owner.connect("/run/meshtor/control")
        owner.sendall(f"WEBX\n{generation} {mode} {host}{early}\n".encode("ascii"))
        reply = bytearray()
        while len(reply) < 6:
            part = owner.recv(1)
            if not part:
                break
            reply.extend(part)
            if part == b"\n":
                break
        if not re.fullmatch(rb"[1-9][0-9]{3,4}\n", reply) or not 1024 <= int(reply) <= 65535:
            raise ConnectionError("Browser route unavailable")
        owner.setblocking(False)
        return owner, f"socks5://127.0.0.1:{int(reply)}"
    except Exception:
        owner.close()
        raise

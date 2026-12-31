"""What stays out of the store: the text of secret-like files, and files the user leaves out.

Names decide, never contents. A secret inside any other file is not found.
"""

import fnmatch
import hashlib
import hmac
import re
import unicodedata
from functools import lru_cache

UNREADABLE = "unreadable"  # stands in for the hash of a file that cannot be read
IGNORE = ".agentboardignore"
KEYED = "keyed:"
NOT_STORED = "Not stored, because the file looks like a secret. Only the fact that it changed is recorded."


def composed(path):
    """macOS may spell the same name with separate accents."""
    return unicodedata.normalize("NFC", path)


def names(*patterns):
    return re.compile("|".join(map(fnmatch.translate, patterns)))


KEYS = names(
    "*.pem", "*.key", "*.p12", "*.pfx", "*.ppk", "*.jks", "*.keystore", "*.kdbx",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "id_ecdsa_sk", "id_ed25519_sk",
    ".netrc", "_netrc", ".npmrc", ".pypirc", ".pgpass", ".htpasswd", ".git-credentials",
)  # fmt: skip
SETTINGS = names(
    ".env", ".env.*", ".envrc", "*.env", "credentials", "credentials*.json", "secrets.*",
    "service-account*.json", "service_account*.json",
)  # fmt: skip
TEMPLATE = re.compile(r"\.(example|sample|template|dist)(\.(json|ya?ml|toml|ini|py|txt))?$")


@lru_cache(65536)
def secret(path):
    """Whether the name of this file suggests that it holds secrets."""
    name = path.rsplit("/", 1)[-1].lower()
    return bool(KEYS.match(name) or SETTINGS.match(name) and not TEMPLATE.search(name))


def keyed(path, digest, key):
    """The hash to keep for a file. A plain hash of a short secret can be guessed, so
    secret-like files get one that also needs the store's key. It is made from the
    plain hash, so hashes stored by older versions can be converted."""
    if not digest or not secret(path) or digest == UNREADABLE or digest.startswith(KEYED):
        return digest
    return KEYED + hmac.new(key, digest.encode(), hashlib.sha256).hexdigest()


def private(tree, key):
    """A stored tree as this version would have stored it."""
    return {
        path: dict(hash=keyed(path, entry["hash"], key), mode=entry["mode"])
        if secret(path) else entry
        for path, entry in tree.items()
    }  # fmt: skip


def cut(tree):
    """Drop source text. The ignore file stays, because it says what was left out."""
    return {
        path: dict(hash=entry["hash"], mode=entry["mode"], removed=True)
        if "text" in entry and path != IGNORE else entry
        for path, entry in tree.items()
    }  # fmt: skip


# A small subset of the gitignore format, described in README.md.


@lru_cache(256)
def rules(text):
    """A test for paths, or None without patterns. Unsupported syntax is refused, because
    guessing could store a file the user wanted to leave out."""
    found = []
    for number, line in enumerate(composed(text).removeprefix("\ufeff").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!") or set(line) & set("[]\\"):
            raise ValueError(f"{IGNORE} line {number}: !, [ ] and \\ are not supported")
        name = line.strip("/")
        if not name:
            raise ValueError(f"{IGNORE} line {number}: name a file or folder")
        body = "".join(
            {"**/": "(?:.*/)?", "/**": "/.*", "*": "[^/]*", "?": "[^/]"}.get(part)
            or ("[^/]*" if part.startswith("*") else re.escape(part))
            for part in re.findall(r"(?:(?<=/)|^)\*\*/|/\*\*$|\*+|\?|[^*?/]+|/", name)
        )
        anywhere = "" if "/" in line.rstrip("/") else "(?:.*/)?"
        found.append(anywhere + body + ("/.*" if line.endswith("/") else "(?:/.*)?"))
    pattern = re.compile("|".join(found), re.DOTALL)
    return (lambda path: path != IGNORE and bool(pattern.fullmatch(composed(path)))) if found else None


def left_out(tree, path):
    """Whether the ignore file inside this tree covers the path."""
    try:
        found = rules((tree or {}).get(IGNORE, {}).get("text") or "")
    except ValueError:  # A commit can hold a file that was never used for a snapshot.
        return False
    return bool(found and found(path))


def aligned(before, after):
    """Two trees without the files either side leaves out. A file is not deleted or
    new only because a pattern was added or removed. Also count the visible files
    this hides."""
    hidden = {p for p in before.keys() | after.keys() if left_out(before, p) or left_out(after, p)}
    if not hidden:
        return before, after, 0
    kept = [{p: e for p, e in tree.items() if p not in hidden} for tree in (before, after)]
    return *kept, len(hidden & after.keys())

import secrets
from fnmatch import fnmatch

from .config import ApiKey


def authenticate(headers, keys: list[ApiKey]) -> ApiKey | None:
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    else:
        token = headers.get("x-api-key", "").strip()
    if not token:
        return None
    for k in keys:
        if k.key and secrets.compare_digest(k.key.encode(), token.encode()):
            return k
    return None


def allowed(patterns: list[str], name: str) -> bool:
    return any(fnmatch(name, p) for p in patterns)

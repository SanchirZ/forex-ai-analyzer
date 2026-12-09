"""Files on the repository's `data` branch (journal.json, admin/status.json), read by the backend.

The page used to fetch them straight from raw.githubusercontent.com, which only works while the
repository is public and lets anyone read them. Now the backend reads them and hands them out
behind the same checks as the signals (main.py: /journal, /admin/status).

Render environment variables:

    DATA_REPO   owner/name of the repository with the `data` branch (default SanchirZ/forex-ai-analyzer)
    DATA_TOKEN  a fine-grained GitHub token with read-only "Contents" access to DATA_REPO. Needed
                once the repository is private; without it the public raw URL is used.
"""
import os
import threading
import time

import requests

TTL = 60                         # seconds a file is reused before it is read again
_cache = {}
_lock = threading.Lock()


class Missing(Exception):
    """The file does not exist (yet) on the data branch."""


def repo():
    return os.getenv("DATA_REPO", "SanchirZ/forex-ai-analyzer").strip()


def _fetch(path):
    token = os.getenv("DATA_TOKEN", "").strip()
    if token:
        r = requests.get(f"https://api.github.com/repos/{repo()}/contents/{path}", params={"ref": "data"},
                         headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json",
                                  "X-GitHub-Api-Version": "2022-11-28"}, timeout=15)
    else:
        r = requests.get(f"https://raw.githubusercontent.com/{repo()}/data/{path}", timeout=15)
    if r.status_code == 404:
        raise Missing(path)
    r.raise_for_status()
    return r.json()


def get(path):
    """The parsed JSON file, at most TTL seconds old. Raises Missing, or the request error."""
    now = time.time()
    with _lock:
        hit = _cache.get(path)
        if hit and now - hit[0] < TTL:
            return hit[1]
    data = _fetch(path)
    with _lock:
        _cache[path] = (now, data)
    return data


def clear():
    with _lock:
        _cache.clear()

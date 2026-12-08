"""Publish the training dashboard as a static page on GitHub Pages (branch ``gh-pages``).

The branch only ever holds the latest page, as one commit that is replaced on each publish,
so it never grows. Git's own saved GitHub login is used for the push.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import urllib.error
from pathlib import Path

from .github import API, GitHubError, Release

BRANCH = "gh-pages"


def _git(cwd: Path, *args: str) -> None:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if done.returncode != 0:
        raise GitHubError(f"git {args[0]} failed: {(done.stderr or done.stdout).strip()[:300]}")


def publish(page: Path, repo: str) -> None:
    if not page.exists():
        raise GitHubError(f"{page} does not exist yet; is training (and its dashboard) running?")
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        shutil.copyfile(page, tmp / "index.html")
        (tmp / ".nojekyll").write_text("")
        _git(tmp, "init", "-q", "-b", BRANCH)
        _git(tmp, "add", "-A")
        _git(tmp, "-c", "user.name=cotrain", "-c", "user.email=cotrain@users.noreply.github.com",
             "commit", "-q", "-m", "Update training dashboard")
        _git(tmp, "push", "-q", "--force", f"https://github.com/{repo}.git", f"HEAD:{BRANCH}")


def enable_pages(release: Release, repo: str) -> str:
    """Turn on Pages for the branch (needs admin rights; harmless if already on)."""
    owner, name = repo.split("/")
    url = f"https://{owner}.github.io/{name}/"
    body = json.dumps({"source": {"branch": BRANCH, "path": "/"}}).encode()
    try:
        release._request("POST", f"{API}/repos/{repo}/pages", data=body,
                         headers={"Content-Type": "application/json"}, retries=1).close()
    except GitHubError as exc:
        if "409" not in str(exc) and "422" not in str(exc):
            return (f"{url} (could not switch Pages on automatically: {exc}. In the repository go to "
                    f"Settings > Pages and choose branch '{BRANCH}', folder '/ (root)'.)")
    except urllib.error.URLError:
        pass
    return url


def run(page: Path, repo: str, release: Release, every_minutes: float | None) -> None:
    first = True
    while True:
        publish(page, repo)
        if first:
            print(f"dashboard published: {enable_pages(release, repo)}", flush=True)
            first = False
        else:
            print(f"{time.strftime('%H:%M')} dashboard updated", flush=True)
        if every_minutes is None:
            return
        time.sleep(every_minutes * 60)

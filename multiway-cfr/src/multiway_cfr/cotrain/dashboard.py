"""Publish the training dashboard where GitHub Pages already serves the repository.

Pages for this repository is served from ``main`` (the advisor lives there too), so the page is
committed to ``main`` as the single file ``multiway-cfr/dashboard/index.html``:
https://<owner>.github.io/<repo>/multiway-cfr/dashboard/ . Each publish is one small normal
commit (no force-push, nothing else touched); with ``--every`` use an hour or more to keep the
history quiet. Git's own saved GitHub login is used. A protected ``main`` will refuse the push
and the message says so.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .github import GitHubError

PAGE_PATH = Path("multiway-cfr/dashboard/index.html")
BRANCH = "main"


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if check and done.returncode != 0:
        raise GitHubError(f"git {args[0]} failed: {(done.stderr or done.stdout).strip()[:300]}")
    return done


def page_url(repo: str) -> str:
    owner, name = repo.split("/")
    return f"https://{owner}.github.io/{name}/{PAGE_PATH.parent.as_posix()}/"


def publish(page: Path, repo: str) -> bool:
    """Commit ``page`` to main; returns False when nothing changed."""
    if not page.exists():
        raise GitHubError(f"{page} does not exist yet; is training (and its dashboard) running?")
    url = f"https://github.com/{repo}.git"
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name) / "repo"
        done = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", BRANCH, url, str(tmp)],
                              capture_output=True, text=True)
        if done.returncode != 0:
            raise GitHubError(f"could not clone {repo}: {done.stderr.strip()[:300]}")
        target = tmp / PAGE_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(page, target)
        _git(tmp, "add", str(PAGE_PATH))
        if _git(tmp, "diff", "--cached", "--quiet", check=False).returncode == 0:
            return False
        _git(tmp, "-c", "user.name=cotrain", "-c", "user.email=cotrain@users.noreply.github.com",
             "commit", "-q", "-m", "Update training dashboard")
        pushed = _git(tmp, "push", "-q", "origin", f"HEAD:{BRANCH}", check=False)
        if pushed.returncode != 0:
            raise GitHubError("could not push the dashboard to main (is main protected, or are you not a "
                              f"collaborator?): {pushed.stderr.strip()[:200]}")
    return True


def run(page: Path, repo: str, every_minutes: float | None) -> None:
    while True:
        try:
            changed = publish(page, repo)
            print(f"{time.strftime('%H:%M')} dashboard {'updated' if changed else 'unchanged'}: "
                  f"{page_url(repo)}", flush=True)
        except GitHubError as exc:
            if every_minutes is None:
                raise
            print(f"{time.strftime('%H:%M')} dashboard not published, will retry: {exc}", flush=True)
        if every_minutes is None:
            return
        time.sleep(every_minutes * 60)

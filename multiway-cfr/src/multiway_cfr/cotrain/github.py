"""Minimal GitHub Releases client (standard library only).

Shared files live as assets of one release. Credentials are found without extra setup:
an environment variable, the ``gh`` login, or the login git already uses for GitHub.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"
TOKEN_HELP = """No GitHub login found. Do ONE of these, then run the command again:
  - install GitHub CLI (https://cli.github.com) and run:  gh auth login
  - or create a token at https://github.com/settings/tokens (classic, tick "repo") and set the
    environment variable GITHUB_TOKEN to it
You also need to be a collaborator on the repository (ask Jervis to invite you)."""


class GitHubError(RuntimeError):
    pass


def find_token() -> str:
    for name in ("COTRAIN_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    attempts = (["gh", "auth", "token"],
                ["git", "credential", "fill"])
    for cmd in attempts:
        if shutil.which(cmd[0]) is None:
            continue
        stdin = "protocol=https\nhost=github.com\n\n" if cmd[0] == "git" else None
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        try:
            out = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=60, env=env)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if out.returncode != 0:
            continue
        if cmd[0] == "gh" and out.stdout.strip():
            return out.stdout.strip()
        for line in out.stdout.splitlines():
            if line.startswith("password=") and line[9:]:
                return line[9:]
    raise GitHubError(TOKEN_HELP)


class _DropAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """Downloads redirect to storage that rejects our GitHub token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.remove_header("Authorization")
        return new


_OPENER = urllib.request.build_opener(_DropAuthOnRedirect)


class Release:
    """One release whose assets hold the shared checkpoints."""

    def __init__(self, repo: str, tag: str, token: str) -> None:
        self.repo, self.tag, self.token = repo, tag, token
        self._info: dict | None = None

    def _request(self, method: str, url: str, *, data=None, headers=None, retries: int = 3):
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "multiway-cfr-cotrain", **(headers or {})}
        for attempt in range(retries):
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                return _OPENER.open(req, timeout=300)
            except urllib.error.HTTPError as exc:
                if exc.code in (500, 502, 503, 504) and attempt < retries - 1:
                    time.sleep(2 ** attempt * 3)
                    continue
                detail = exc.read().decode("utf-8", "replace")[:300]
                raise GitHubError(f"GitHub said {exc.code} for {method} {url}: {detail}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt < retries - 1:
                    time.sleep(2 ** attempt * 3)
                    continue
                raise GitHubError(f"could not reach GitHub: {exc}") from exc

    def _json(self, method: str, url: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        with self._request(method, url, data=data, headers={"Content-Type": "application/json"}) as resp:
            raw = resp.read()
        return json.loads(raw) if raw else None

    def ensure(self, create: bool = False) -> dict:
        """The release, created on demand when ``create`` is set."""
        try:
            self._info = self._json("GET", f"{API}/repos/{self.repo}/releases/tags/{self.tag}")
        except GitHubError as exc:
            if "404" not in str(exc):
                raise
            if not create:
                raise GitHubError("co-training has not been started yet: run "
                                  "`python cotrain.py init` once on the machine with the checkpoint") from exc
            self._info = self._json("POST", f"{API}/repos/{self.repo}/releases", {
                "tag_name": self.tag, "name": "Co-training data", "draft": False, "prerelease": True,
                "body": "Shared checkpoints for multiway-cfr co-training. Managed by cotrain.py; "
                        "do not edit by hand."})
        return self._info

    def _all_assets(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        page = 1
        while True:
            chunk = self._json("GET", f"{API}/repos/{self.repo}/releases/{self.ensure()['id']}"
                                      f"/assets?per_page=100&page={page}")
            out.update({a["name"]: a for a in chunk})
            if len(chunk) < 100:
                return out
            page += 1

    def assets(self) -> dict[str, dict]:
        """Finished uploads only (a cut-off upload leaves an unusable half-asset)."""
        return {n: a for n, a in self._all_assets().items() if a.get("state", "uploaded") == "uploaded"}

    def download(self, asset: dict, dest: Path) -> None:
        """Download and verify (size, and SHA-256 when GitHub reports one)."""
        tmp = dest.with_suffix(dest.suffix + ".part")
        digest = hashlib.sha256()
        with self._request("GET", asset["url"], headers={"Accept": "application/octet-stream"}) as resp, \
                tmp.open("wb") as out:
            while chunk := resp.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
        expected = (asset.get("digest") or "").removeprefix("sha256:")
        if tmp.stat().st_size != asset["size"] or (expected and digest.hexdigest() != expected):
            tmp.unlink()
            raise GitHubError(f"download of {asset['name']} is damaged or incomplete; run the command again")
        tmp.replace(dest)

    def upload(self, path: Path, name: str, label: str = "") -> None:
        """Upload ``path`` as ``name`` (optionally tagged with ``label``).

        Raises ``AlreadyExists`` if that name is taken."""
        release_id = self.ensure(create=True)["id"]
        leftover = self._all_assets().get(name)
        if leftover is not None and leftover.get("state", "uploaded") != "uploaded":
            self.delete(leftover)  # debris of an earlier cut-off upload
        url = f"{UPLOADS}/repos/{self.repo}/releases/{release_id}/assets?name={name}" + (f"&label={label}" if label else "")
        try:
            with path.open("rb") as f:
                self._request("POST", url, data=f, retries=1, headers={
                    "Content-Type": "application/octet-stream", "Content-Length": str(path.stat().st_size)}).close()
        except GitHubError as exc:
            if "422" in str(exc) and "already_exists" in str(exc):
                raise AlreadyExists(name) from exc
            raise

    def rename(self, asset: dict, new_name: str) -> None:
        try:
            self._json("PATCH", asset["url"], {"name": new_name})
        except GitHubError as exc:
            if "404" not in str(exc):  # already moved by someone else
                raise

    def delete(self, asset: dict) -> None:
        """Delete an asset; one that is already gone counts as deleted."""
        try:
            self._request("DELETE", asset["url"]).close()
        except GitHubError as exc:
            if "404" not in str(exc):
                raise


class AlreadyExists(GitHubError):
    pass

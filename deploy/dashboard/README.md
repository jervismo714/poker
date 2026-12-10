# Dashboard publisher (Oracle VM `poker-train`)

GitHub's own `schedule:` trigger barely fires, so the hosted dashboard is rebuilt by a systemd timer on the VM.
`.github/workflows/dashboard.yml` stays as a weak backup (and still runs on pushes to the dashboard code).

- `scripts/publish_dashboard.sh` builds the page, commits `dashboard/` to `main`, and always writes
  `dashboard/last-publish.json` (`ts`, `status`, `detail`). The page reads that file and shows a warning when it is
  over 20 minutes old or the last run errored, so a broken publisher is visible.
- `poker-dashboard.timer` runs `poker-dashboard.service` every 10 minutes (and 2 minutes after boot).

## Install (once, on the VM)

    git clone https://github.com/jervismo714/poker ~/poker-publish
    # push access: a fine-grained PAT (Contents: read/write on this repo) in the remote URL
    git -C ~/poker-publish remote set-url origin https://x-access-token:TOKEN@github.com/jervismo714/poker
    echo "GITHUB_TOKEN=TOKEN" | sudo tee /etc/poker-dashboard.env >/dev/null && sudo chmod 600 /etc/poker-dashboard.env
    sudo cp deploy/dashboard/poker-dashboard.* /etc/systemd/system/
    sudo systemctl daemon-reload && sudo systemctl enable --now poker-dashboard.timer
    sudo systemctl start poker-dashboard.service     # publish right now

Check: `systemctl list-timers poker-dashboard.timer`, `journalctl -u poker-dashboard -n 30`.
The token never goes in the repo.

The token gives write access to the repo, and the VM runs whatever `monitor.py` and the script are on `main`.
A heartbeat commit lands on `main` every 10 minutes (about 144 a day, `dashboard/` only).

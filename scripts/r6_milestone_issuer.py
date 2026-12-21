"""Protected GitHub-hosted owner release of one independently verified R6 milestone."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

REPO = "jervismo714/poker"
EVENT = "r6-verified-aggregate"
STAGE = "all_seats_1m_verified"
STOCK_SHA = "d3b841713df0efecff3ca8d96cd62aa69c667f6abad6825a6a6c7322d16548b3"
RECEIVER_SHA = "c83dce2a8f8c418e9a615700dac8fb987b4a6cde9961b8f263134289818ade28"
HEX = re.compile(r"[a-f0-9]{64}")
TOKEN_CAP = 8192
ID = re.compile(r"[1-9][0-9]{0,19}")
B64_FILES = {"profile": 4096, "receipt": 4096, "receipt_sig": 64, "private_case": 8192,
             "observer_public_pem": 512, "issuer_public_pem": 512}


def require(ok):
    if not ok:
        raise ValueError("milestone preflight denied")


def digest(b):
    return hashlib.sha256(b).hexdigest()


def parse(b):
    def distinct(pairs):
        d = dict(pairs)
        require(len(d) == len(pairs))
        return d
    return json.loads(b.decode("utf-8"), object_pairs_hook=distinct)


def decoded(s, max_bytes):
    require(isinstance(s, str) and len(s) <= 4 * ((max_bytes + 2) // 3))
    b = base64.b64decode(s, validate=True)
    require(0 < len(b) <= max_bytes)
    return b


def valid_installation_token(token, app_id):
    # Fail closed on bearer header shape/size only. GitHub authenticates these
    # opaque tokens; do not decode or attempt to validate the JWT contents.
    if not isinstance(token, str) or not isinstance(app_id, str) or not ID.fullmatch(app_id) or len(token) > TOKEN_CAP:
        return False
    return re.fullmatch(
        r"ghs_(?:[A-Za-z0-9]{20,255}|" + app_id + r"_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)", token
    ) is not None


def admitted(e, operation, repo):
    require(e["GITHUB_ACTIONS"] == "true" and e["GITHUB_SERVER_URL"] == "https://github.com"
            and e["RUNNER_ENVIRONMENT"] == "github-hosted" and e["RUNNER_OS"] == "Linux"
            and sys.platform == "linux" and e.get("RUNNER_DEBUG", "0") != "1"
            and e["GITHUB_REPOSITORY"] == REPO and e["GITHUB_REF"] == "refs/heads/main"
            and e["GITHUB_EVENT_NAME"] == "workflow_dispatch" and e["GITHUB_RUN_ATTEMPT"] == "1"
            and e["GITHUB_WORKFLOW_REF"] == REPO + "/.github/workflows/r6-milestone-issuer.yml@refs/heads/main"
            and re.fullmatch(r"[a-f0-9]{40}", e["GITHUB_SHA"]) and e["GITHUB_WORKFLOW_SHA"] == e["GITHUB_SHA"]
            and ID.fullmatch(e["GITHUB_RUN_ID"]) and e["R6_PHASE"] in ("prepare", "dispatch")
            and e["R6_RUN_PERMIT"] == f'{e["GITHUB_RUN_ID"]}:{e["GITHUB_SHA"]}:{e["R6_PHASE"]}'
            and (operation == "preflight" or e["R6_PHASE"] == "dispatch"))
    require(repo == Path(e["GITHUB_WORKSPACE"]).resolve(strict=True))
    for field in ("R6_PROFILE_SHA256", "R6_RECEIPT_SHA256", "R6_VERIFIER_SHA256"):
        require(HEX.fullmatch(e[field]))
    require(ID.fullmatch(e["R6_BOT_USER_ID"]))
    if e["R6_PHASE"] == "dispatch":
        require(HEX.fullmatch(e["R6_EXPECT_PACKET_SHA256"])
                and ID.fullmatch(e["R6_APP_INSTALLATION_ID"]) and ID.fullmatch(e["R6_APP_ID"])
                and re.fullmatch(r"[A-Za-z0-9_.-]{8,128}", e["R6_APP_CLIENT_ID"])
                and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,99}", e["R6_APP_SLUG"]))
    if operation == "dispatch":
        require(e["R6_ACTUAL_INSTALLATION_ID"] == e["R6_APP_INSTALLATION_ID"]
                and e["R6_ACTUAL_APP_SLUG"] == e["R6_APP_SLUG"]
                and valid_installation_token(e["R6_EPHEMERAL_APP_TOKEN"], e["R6_APP_ID"]))


def bound_receiver(repo):
    p = repo / "multiway-cfr/scripts/r6_publish_verified.py"
    require(p == p.resolve(strict=True) and digest(p.read_bytes()) == RECEIVER_SHA)
    spec = importlib.util.spec_from_file_location("approved_r6_receiver", p)
    receiver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(receiver)
    return receiver


def local_inputs(e):
    stock = decoded(e["R6_PRIVATE_STOCK_SENDER_B64"], 24_576)
    require(digest(stock) == STOCK_SHA)
    b = parse(decoded(e["R6_PRIVATE_PROOF_BUNDLE_B64"], 29_000))
    require(isinstance(b, dict) and set(b) == set(B64_FILES))
    files = {k: decoded(b[k], limit) for k, limit in B64_FILES.items()}
    require(len(files["receipt_sig"]) == 64 and digest(files["profile"]) == e["R6_PROFILE_SHA256"]
            and digest(files["receipt"]) == e["R6_RECEIPT_SHA256"])
    p = parse(files["profile"])
    require(p["mode"] == "approved-offtrainer" and p["repository"] == REPO
            and p["approved_event"] == STAGE and p["receiver_source_sha256"] == RECEIVER_SHA
            and p["verifier_source_sha256"] == e["R6_VERIFIER_SHA256"]
            and type(p["sender_id"]) is int and p["sender_id"] == int(e["R6_BOT_USER_ID"])
            and p["observer_public_key_sha256"] == digest(files["observer_public_pem"])
            and p["publisher_public_key_sha256"] == digest(files["issuer_public_pem"]))
    key = e["R6_PRIVATE_ISSUER_KEY"].encode("ascii")
    require(0 < len(key) <= 8192)
    return {**files, "stock.py": stock, "issuer_key": key}


def check_packet(e, receiver, repo, packet, issuer_pem):
    require(isinstance(packet, dict) and set(packet) == {"event_type", "client_payload"}
            and packet["event_type"] == EVENT)
    pem = issuer_pem.decode("ascii")
    trust = {"POKER_R6_INGRESS_ENABLED": "1", "POKER_R6_SENDER_ID": e["R6_BOT_USER_ID"],
             "POKER_R6_SIGNING_PUBLIC_KEY": pem, "POKER_R6_SIGNING_PUBLIC_KEY_SHA256": digest(issuer_pem),
             "POKER_R6_VERIFIER_SHA256": e["R6_VERIFIER_SHA256"]}
    # Receiver authentication is genuinely performed on GitHub ingress separately;
    # this constructed sender identity is only an offline parser/signature preflight.
    event = {"repository": {"full_name": REPO}, "action": EVENT,
             "sender": {"type": "Bot", "id": int(e["R6_BOT_USER_ID"])}, "client_payload": packet["client_payload"]}
    kind, data = receiver.verify_event(receiver.canonical(event), trust, int(time.time()))
    body = receiver.json_read(receiver.decoded(packet["client_payload"]["body"], 2048), 2048)
    require(kind == "milestone" and data["stage"] == STAGE
            and body["independent_receipt_sha256"] == e["R6_RECEIPT_SHA256"])
    published = receiver.state_read(repo / receiver.STATE)["milestone"]
    require(not published or (published["stage"] != STAGE and published["at"] < data["at"]))
    fingerprint = digest(receiver.canonical(packet))
    if e["R6_PHASE"] == "dispatch":
        require(fingerprint == e["R6_EXPECT_PACKET_SHA256"] and all(e.get(k) == v for k, v in trust.items()))
    return fingerprint


def stock_call(args, tmp):
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(tmp), "TMPDIR": str(tmp)}
    return subprocess.run([sys.executable, "-B", str(tmp / "stock.py"), *args], cwd=tmp, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=45)


def run(operation, repo, e):
    admitted(e, operation, repo)
    head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    require(head == e["GITHUB_SHA"])
    receiver = bound_receiver(repo)
    files = local_inputs(e)
    base = Path(e["RUNNER_TEMP"])
    require(base == base.resolve(strict=True) and base.is_dir())
    with tempfile.TemporaryDirectory(dir=base, prefix="protected-r6-issuer-") as work:
        tmp = Path(work)
        try:
            for name, data in files.items():
                with (tmp / name).open("xb") as f:
                    f.write(data)
            outbox = tmp / "outbox"
            outbox.mkdir(mode=0o700)
            args = ["--profile", str(tmp / "profile"), "--expect-profile", e["R6_PROFILE_SHA256"],
                    "--receipt", str(tmp / "receipt"), "--receipt-sig", str(tmp / "receipt_sig"),
                    "--private-case", str(tmp / "private_case"), "--observer-public-key",
                    str(tmp / "observer_public_pem"), "--publisher-key", str(tmp / "issuer_key"),
                    "--outbox", str(outbox)]
            prepared = stock_call(["--prepare", *args], tmp)
            require(prepared.returncode == 0)
            state = parse((outbox / (e["R6_RECEIPT_SHA256"] + ".json")).read_bytes())
            require(state["state"] == "prepared" and state["attempts"] == 0
                    and state["profile_sha256"] == e["R6_PROFILE_SHA256"])
            fp = check_packet(e, receiver, repo, state["payload"], files["issuer_public_pem"])
            if operation == "preflight":
                print("Verified local milestone; aggregate envelope SHA256:", fp)
                print("Approved public issuer key SHA256:", digest(files["issuer_public_pem"]))
                return 0
            token_path = tmp / "installation-token"
            with token_path.open("x", encoding="ascii") as f:
                f.write(e["R6_EPHEMERAL_APP_TOKEN"])
            try:
                sent = stock_call(["--dispatch", *args, "--token-file", str(token_path),
                                   "--expect-app-id", e["R6_APP_ID"]], tmp)
                if sent.returncode == 0 and sent.stdout.rstrip() == "queued-not-public; public dashboard not verified":
                    print("GitHub confirmed enqueue only; public dashboard not verified.")
                    return 0
            except (OSError, subprocess.SubprocessError):
                pass
            print("Dispatch not confirmed. Do not rerun; independently check GitHub ingress and Pages.")
            return 3
        finally:
            # All owner-only files and the outbox remain within the TemporaryDirectory.
            # No artifact, environment output or retry switch exposes them.
            (tmp / "installation-token").unlink(missing_ok=True)


def main():
    os.umask(0o077)
    require(len(sys.argv) == 2 and sys.argv[1] in ("preflight", "dispatch"))
    e = dict(os.environ)
    repo = Path(__file__).resolve().parents[1]
    return run(sys.argv[1], repo, e)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError, RecursionError):
        raise SystemExit("Protected milestone refused; no publication verified.")

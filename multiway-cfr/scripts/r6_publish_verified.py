"""Inbound verifier for the aggregate-only published poker dashboard."""
import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from datetime import datetime, timezone

REPO = "jervismo714/poker"
EVENT = "r6-verified-aggregate"
SCHEMA = "r6-dashboard-verified-event-v1"
STATE = "dashboard/r6-verified.json"
HANDOFF = "handoff.md"
HISTORY = "exploit6-r6-history.json"
PROTOCOL = "r6-native-corrected-paired-v1"
LINEAGE = "r6a-fresh-v1"
MILESTONES = {
    "training_verified": "最近一次核實：R6-A 正在訓練",
    "checkpoint_ready": "最近一次核實：有新訓練快照，未有新評分",
    "all_seats_1m_verified": "最近一次核實：六個座位嘅已保存訓練次數都達到一百萬。",
}
HEX = re.compile(r"[a-f0-9]{64}\Z")
START = 1797597741
MAX_FILE = 524288


def must(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    result = dict(pairs)
    must(len(result) == len(pairs), "duplicate JSON field")
    return result


def json_read(blob, limit=MAX_FILE):
    must(0 < len(blob) <= limit, "bad JSON length")
    return json.loads(blob.decode("utf-8"), object_pairs_hook=unique)


def canonical(body):
    return json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def fields(obj, names):
    must(isinstance(obj, dict) and set(obj) == set(names.split()), "unexpected fields")


def hex64(s):
    return isinstance(s,str) and HEX.fullmatch(s) is not None


def int_range(n, lo, hi):
    return type(n) is int and lo <= n <= hi


def score_rules(r):
    fields(r, "version at model_sha256 mean_x100 se_x1000000 hands")
    must(int_range(r["version"],2,100000) and int_range(r["at"],START,4102444800)
         and hex64(r["model_sha256"]) and int_range(r["mean_x100"],-100000,100000)
         and int_range(r["se_x1000000"],0,1000000000) and type(r["hands"]) is int and r["hands"] == 10000,
         "invalid aggregate score")


def milestone_rules(r):
    fields(r, "at stage")
    must(int_range(r["at"],START,4102444800) and isinstance(r["stage"],str)
         and r["stage"] in MILESTONES, "invalid aggregate milestone")


def decoded(v, size):
    must(isinstance(v,str) and len(v)<=4*((size+2)//3), "invalid envelope length")
    return base64.b64decode(v, validate=True)


def verify_event(event, env, now):
    must(env.get("POKER_R6_INGRESS_ENABLED") == "1", "ingress disabled")
    k=env.get("POKER_R6_SIGNING_PUBLIC_KEY",""); kh=env.get("POKER_R6_SIGNING_PUBLIC_KEY_SHA256","")
    v=env.get("POKER_R6_VERIFIER_SHA256","")
    s=env.get("POKER_R6_SENDER_ID","")
    must(bool(re.fullmatch(r"[1-9][0-9]{0,19}",s)) and hex64(v) and hex64(kh)
         and 90<len(k)<180 and k.startswith("-----BEGIN PUBLIC KEY-----")
         and sha256(k.encode("ascii")).hexdigest()==kh,"unconfigured pinned signer")
    x=json_read(event,32768)
    must(x.get("repository",{}).get("full_name")==REPO and x.get("action")==EVENT
         and type(x.get("sender",{}).get("id")) is int and x["sender"]["id"]==int(s)
         and x["sender"].get("type")=="Bot","unapproved dispatch source")
    p=x.get("client_payload")
    fields(p,"body signature")
    body=decoded(p["body"],2048)
    sig=decoded(p["signature"],64)
    b=json_read(body,2048)
    must(len(sig)==64 and canonical(b)==body,"noncanonical proof envelope")
    fields(b,"schema audience kind issued_at verifier_sha256 independent_receipt_sha256 protocol proof_kind data")
    must(b["schema"]==SCHEMA and b["audience"]==REPO and b["protocol"]==PROTOCOL
         and b["verifier_sha256"]==v and hex64(b["independent_receipt_sha256"])
         and int_range(b["issued_at"],now-86400,now+300), "not current verified aggregate")
    # Standard OpenSSL Ed25519 verification only. The private certificate never goes to GitHub or the trainer.
    with tempfile.TemporaryDirectory(prefix="r6-attestation-") as d:
        d=Path(d)
        for n,value in (("key",k.encode("ascii")),("body",body),("sig",sig)):
            (d/n).write_bytes(value)
        call=subprocess.run(["openssl","pkeyutl","-verify","-pubin","-rawin","-inkey",str(d/"key"),
                             "-in",str(d/"body"),"-sigfile",str(d/"sig")],
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=8)
        must(call.returncode==0,"invalid independent signature")
    if b["kind"]=="rules_score":
        must(b["proof_kind"]=="trainer-stopped-closed-coherent-checkpoint-fresh-10000-recomputed", "not a completed checkpoint score receipt")
        score_rules(b["data"])
    elif b["kind"]=="milestone":
        milestone_rules(b["data"])
        proof=("independently-verified-six-persisted-seats-at-least-1m"
               if b["data"]["stage"]=="all_seats_1m_verified" else "independently-verified-status-snapshot")
        must(b["proof_kind"]==proof,"not an attested milestone")
    else:
        raise ValueError("unsupported score or milestone kind")
    must(b["data"]["at"]<=b["issued_at"] and b["data"]["at"]>=b["issued_at"]-86400,
         "invalid proof timestamp order")
    return b["kind"],b["data"]


def state_read(path):
    if not path.exists() and not path.is_symlink():
        return {"scores":[],"milestone":None}
    must(path.is_file() and not path.is_symlink() and path.stat().st_size<=MAX_FILE,"unsafe public state")
    s=json_read(path.read_bytes())
    fields(s,"scores milestone")
    must(isinstance(s["scores"],list) and len(s["scores"])<=1024,"bad score history")
    hashes=set()
    last=START-1
    for i,r in enumerate(s["scores"],2):
        score_rules(r)
        must(r["version"]==i and r["at"]>last and r["model_sha256"] not in hashes,"invalid monotonic score history")
        last=r["at"];hashes.add(r["model_sha256"])
    if s["milestone"] is not None:
        milestone_rules(s["milestone"])
    return s


def update(path, kind, report):
    s=state_read(path)
    if kind=="rules_score":
        rows=s["scores"]
        for row in rows:
            if report["version"]==row["version"]:
                must(report==row,"version already immutable")
                return False
        must(report["version"]==len(rows)+2 and len(rows)<1024
             and (not rows or report["at"]>rows[-1]["at"])
             and all(report["model_sha256"]!=r["model_sha256"] for r in rows),
             "stale, duplicate policy, or missing earlier version")
        rows.append(report)
    else:
        old=s["milestone"]
        if old==report:
            return False
        must(not old or report["at"]>old["at"],"stale/conflicting verified snapshot")
        s["milestone"]=report
    with tempfile.NamedTemporaryFile(mode="wb",dir=path.parent,prefix=".r6-verified.",delete=False) as new:
        scratch=Path(new.name)
        try:
            new.write(canonical(s)+b"\n");new.flush();os.fsync(new.fileno())
            scratch.replace(path)
        finally:
            scratch.unlink(missing_ok=True)
    return True


def append_handoff(path, report):
    day=datetime.fromtimestamp(report["at"],timezone.utc).date().isoformat()
    note=(f"\n### {day}: Independently verified 6人-R6-V{report['version']} Rules+EV aggregate\n\n"
          f"- Published a simulated {report['hands']:,}-deal aggregate for a completed checkpoint. "
          "No promotion, model artifact, or live play.\n"
          "- Verification: approved independent fresh-score attestation; "
          "[training dashboard](https://jervismo714.github.io/poker/dashboard/#r6-training-status).\n"
          "- Rollback: pause ingress and revert the affected aggregate and this note together; preserve the Release archive.\n")
    with path.open("a",encoding="utf-8") as f:
        f.write(note)


def score_row(r):
    return {"at":r["at"],"version":r["version"],"model_sha256":r["model_sha256"],
            "mean":r["mean_x100"]/100,"se":r["se_x1000000"]/1000000,"hands":r["hands"],
            "settings":{"players":6},"training_lineage":LINEAGE,"dashboard_verified":True,
            "score_protocol":PROTOCOL,"promoted":False}


def append_scores(existing, s):
    """Existing release rows win conflicts; do not render auto rows if the archive V1 is absent."""
    if not any(r["version"]==1 for r in existing):
        return existing
    keys={r["version"] for r in existing}
    hashes={r["model_sha256"] for r in existing}
    last=max(r["at"] for r in existing)
    return existing+[score_row(r) for r in s["scores"] if r["version"] not in keys
                     and r["model_sha256"] not in hashes and r["at"]>last]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--event",type=Path)
    p.add_argument("--repo-root",type=Path)
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    if not a.apply:
        must(a.event is None and a.repo_root is None,"stage does not accept work paths")
        print("staged only; no publication")
        return
    must(a.event is not None and a.repo_root is not None,"explicit private event and checkout required")
    root=a.repo_root.resolve(strict=True)
    target=root/STATE
    must(target.parent.resolve(strict=True)==target.parent and not target.is_symlink(),"unsafe output path")
    with a.event.open("rb") as f:
        event=f.read(32769)
    kind,report=verify_event(event,os.environ,int(time.time()))
    h=root/HANDOFF
    if kind=="rules_score":
        must(h.is_file() and not h.is_symlink(),"unsafe handoff path")
    changed=update(target,kind,report)
    if changed and kind=="rules_score":
        append_handoff(h,report)
    print("verified state appended" if changed else "verified state unchanged")


if __name__=="__main__":
    try:
        main()
    except (ValueError,TypeError,AttributeError,KeyError,UnicodeError,OSError,RecursionError,subprocess.SubprocessError):
        raise SystemExit("aggregate ingress denied; no publication")

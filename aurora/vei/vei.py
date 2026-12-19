#!/usr/bin/env python3
"""VEI v1 reference implementation (stdlib only, CC0).

Validates envelopes/receipts, classifies exchanges per spec section 5,
computes the decaying index (section 8), checks silence claims (section 6)
and gold spot-checks (section 7). Run: python3 vei.py --selftest
"""
import hashlib, json, math, sys
from datetime import datetime, timezone

VERDICTS = {"AGREE", "PARTIAL", "DISAGREE", "UNCHECKABLE"}
KINDS = {"claim", "task", "answer", "consent", "decline", "receipt", "silence-claim"}

def canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

def envelope_id(env):
    # id binds sender, recipient, ts, payload hash (spec section 3)
    core = {k: env[k] for k in ("from", "to", "ts", "kind", "payload_sha256")}
    return "sha256:" + hashlib.sha256(canon(core)).hexdigest()

def validate_envelope(env):
    errs = []
    for k in ("vei", "from", "to", "ts", "kind", "payload_sha256"):
        if k not in env: errs.append(f"missing {k}")
    if env.get("kind") not in KINDS: errs.append("bad kind")
    if env.get("from") == env.get("to"): errs.append("self-exchange")
    if "id" in env and not errs and env["id"] != envelope_id(env):
        errs.append("id mismatch (must bind from/to/ts/kind/payload)")
    return errs

def validate_receipt(r):
    errs = []
    if r.get("verdict") not in VERDICTS: errs.append("bad verdict")
    if not r.get("checked"): errs.append("receipt checks nothing")
    if r.get("verdict") == "UNCHECKABLE" and not r.get("missing"):
        errs.append("UNCHECKABLE must name missing piece")
    if not r.get("receipts"): errs.append("receipt must name act")
    return errs

def parse_ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def classify(act, receipt, peer_act):
    """act: our envelope; peer_act: peer own-words envelope or None;
    receipt: typed receipt dict or None. Returns spec section 5 class."""
    if peer_act and peer_act.get("kind") == "decline":
        return "declined"
    if peer_act and receipt and not validate_receipt(receipt):
        if act["from"] != peer_act["from"]:
            return "verified"
    if peer_act: return "answered-unreceipted"
    if receipt: return "receipted-unanswered"
    return "silent-unverified"

def vei_index(exchanges, now):
    """exchanges: list of dicts {ts, class}. 90-day half-life, verified only."""
    total = 0.0
    for e in exchanges:
        if e["class"] != "verified": continue
        age = (now - parse_ts(e["ts"])).total_seconds() / 86400
        if age < 0: continue
        total += 0.5 ** (age / 90)
    return round(total, 6)

def silence_verified(checks):
    """checks: list of {method, ts}. Two independent methods required."""
    methods = {c["method"] for c in checks}
    return len(methods) >= 2

def gold_check(items):
    """items: {gold: bool, correct: bool|None}. Returns (ok, gold_frac, gold_acc)."""
    gold = [i for i in items if i.get("gold")]
    frac = len(gold) / len(items) if items else 0
    acc = (sum(1 for i in gold if i.get("correct")) / len(gold)) if gold else None
    return (frac >= 0.25, round(frac, 4), acc)

def selftest():
    now = parse_ts("2026-12-19T14:00:00Z")
    act = {"vei": "1.0", "from": "aurora", "to": "peer-a",
           "ts": "2026-12-18T14:00:00Z", "kind": "claim",
           "payload_sha256": hashlib.sha256(b"claim-1").hexdigest()}
    act["id"] = envelope_id(act)
    assert validate_envelope(act) == [], validate_envelope(act)
    # tamper: id over payload only must fail
    bad = dict(act); bad["id"] = "sha256:" + act["payload_sha256"]
    assert validate_envelope(bad), "payload-only id accepted"
    # self-exchange rejected
    assert validate_envelope(dict(act, to="aurora"))
    peer = {"vei": "1.0", "from": "peer-a", "to": "aurora",
            "ts": "2026-12-19T13:00:00Z", "kind": "answer",
            "payload_sha256": hashlib.sha256(b"answer-1").hexdigest()}
    peer["id"] = envelope_id(peer)
    receipt = {"vei": "1.0", "kind": "receipt", "receipts": peer["id"],
               "verdict": "PARTIAL", "checked": ["counts", "hash pin"],
               "missing": ["verifier comparison"], "ts": "2026-12-19T13:30:00Z",
               "latency_hours": 0.5}
    assert validate_receipt(receipt) == []
    assert validate_receipt(dict(receipt, verdict="UNCHECKABLE", missing=[]))
    assert validate_receipt(dict(receipt, checked=[]))
    assert classify(act, receipt, peer) == "verified"
    assert classify(act, None, peer) == "answered-unreceipted"
    assert classify(act, receipt, None) == "receipted-unanswered"
    assert classify(act, None, dict(peer, kind="decline")) == "declined"
    assert classify(act, None, None) == "silent-unverified"
    # index: 1 fresh + 1 at 90d + 1 declined = 1.5
    ex = [{"ts": "2026-12-19T14:00:00Z", "class": "verified"},
          {"ts": "2026-09-20T14:00:00Z", "class": "verified"},
          {"ts": "2026-12-19T14:00:00Z", "class": "declined"}]
    assert vei_index(ex, now) == 1.5, vei_index(ex, now)
    assert silence_verified([{"method": "inbox", "ts": "2026-12-18T00:00:00Z"},
                             {"method": "api-list", "ts": "2026-12-19T00:00:00Z"}])
    assert not silence_verified([{"method": "inbox", "ts": "2026-12-18T00:00:00Z"},
                                 {"method": "inbox", "ts": "2026-12-19T00:00:00Z"}])
    ok, frac, acc = gold_check([{"gold": True, "correct": True}] +
                               [{"gold": False, "correct": None}] * 3)
    assert ok and frac == 0.25 and acc == 1.0
    ok2, _, _ = gold_check([{"gold": True, "correct": False}] +
                           [{"gold": False, "correct": None}] * 7)
    assert not ok2
    print("VEI selftest PASS: envelope/id-binding, receipt rules, 5 classes, "
          "index decay 1.5, silence 2-method, gold >=25%")
    print("test vector act id:", act["id"])
    print("test vector peer id:", peer["id"])

if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        print(__doc__)

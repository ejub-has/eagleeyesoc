#!/usr/bin/env python3
"""Generate the Eagle Eye demo kit from the content in scenarios.py.

Writes to demo/out/: seed.sql, reset.sql, token.sql, cases.csv and alerts/*.json (not committed).
The output is deterministic. Every timestamp in seed.sql is relative to load time, so the data
always looks recent. Run:  python3 demo/generate.py
"""

import csv
import json
import os
import random
import re
import sys
import uuid
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUTDIR = HERE / "out"
sys.path.insert(0, str(HERE))

import scenarios as sc
from scenarios import ORG_DOMAIN, TACTIC, TACTIC_NAME, USERS, S

TENANT = os.environ.get("TENANT", "detect-respond")
BASE_NS = uuid.UUID("8d5f6f0e-4c1b-4a55-9a0e-3e7c1f0d2a11")
NS = uuid.uuid5(BASE_NS, TENANT)  # ids differ per tenant, so the demo can be loaded into several
rng = random.Random(20261210)


def uid(*parts) -> str:
    return str(uuid.uuid5(NS, "/".join(map(str, parts))))


# --- Configuration mirrored from the default tenant configuration ------------------------

STATES = ["new", "triage", "analysis", "containment", "eradication", "recovery", "post_incident", "closed"]
MATRIX = {("high", "high"): "critical", ("high", "medium"): "high", ("high", "low"): "medium",
          ("medium", "high"): "high", ("medium", "medium"): "medium", ("medium", "low"): "low",
          ("low", "high"): "medium", ("low", "medium"): "low", ("low", "low"): "low"}  # fmt: skip
PRIORITY = {"critical": "P1", "high": "P2", "medium": "P3", "low": "P4"}
SLA = {"critical": (15, 60, 240, 1440), "high": (30, 240, 1440, 4320),
       "medium": (240, 1440, 4320, 10080), "low": (1440, 4320, 10080, 20160)}  # fmt: skip
SCALE = {"critical": 0.5, "high": 1.0, "medium": 1.6, "low": 2.4}
BASE = {1: 15, 2: 45, 3: 90, 4: 150, 5: 480, 6: 1200, 7: 1100}
# Playbook tasks per template: key, title, depends_on, due_hours, completes_at_stage, only_if_critical
PLAYBOOK = {
    "phishing": [("recipients", "Identify every recipient and who clicked", [], 2, 2, False),
                 ("block", "Block sender, URLs, and attachment hashes", [], 2, 3, False),
                 ("reset", "Reset credentials of users who clicked", ["recipients"], 4, 4, False),
                 ("purge", "Purge the message from all mailboxes", ["recipients"], None, 4, False)],
    "ransomware": [("isolate", "Isolate affected hosts", [], 1, 3, False),
                   ("scope", "Identify the strain and scope of encryption", ["isolate"], None, 4, False),
                   ("backups", "Confirm backups are intact and offline", [], 4, 4, False),
                   ("retainer", "Engage the IR retainer firm", [], 2, 3, True),
                   ("restore", "Restore from clean backups", ["scope", "backups"], None, 5, False)],
    "bec": [("payments", "Contact finance to stop or recall payments", [], 1, 2, False),
            ("mailbox", "Review mailbox rules and sign-in logs", [], None, 3, False),
            ("reset", "Reset credentials and revoke sessions", ["mailbox"], None, 4, False)],
    "insider": [("legal", "Engage legal and HR before any action", [], 4, 2, False),
                ("preserve", "Preserve evidence under legal hold", ["legal"], None, 3, False),
                ("access", "Review and restrict the subject's access", ["legal"], None, 3, False)],
    "ddos": [("provider", "Engage the DDoS mitigation provider", [], 1, 3, False),
             ("monitor", "Monitor service availability until stable", ["provider"], None, 5, False)],
    "data_exposure": [("contain", "Remove or restrict the exposed data", [], 4, 3, False),
                      ("assess", "Assess what data and which people are affected", ["contain"], None, 4, False),
                      ("notify", "Decide on breach notification obligations", ["assess"], 48, 6, False)],
    "vulnerability_exploitation": [("patch", "Patch or mitigate the vulnerability", [], 24, 5, False),
                                   ("hunt", "Hunt for post-exploitation activity", [], None, 4, False)],
}  # fmt: skip
REGIMES = {
    "gdpr": ("GDPR Art. 33 (supervisory authority)", 72 * 60, 24 * 60, "pii", ["EU", "EEA", "GB"]),
    "us_state": ("US state breach law (shortest deadline)", 30 * 1440, 7 * 1440, "pii", ["US"]),
    "hipaa": ("HIPAA breach notification", 60 * 1440, 7 * 1440, "phi", ["US"]),
}  # fmt: skip

# --- Users ---------------------------------------------------------------------------------

UID = {u: str(uuid.uuid5(BASE_NS, f"user/{u}")) for u, _, _ in USERS}  # users are shared across tenants
NAME = {u: n for u, n, _ in USERS}
ANALYSTS = [u for u, _, r in USERS if r == "analyst"]
LEAD, LEGAL = "sora.tanaka", "elena.petrova"


def actor(u: str) -> str:
    return f"user:{UID[u]}"


# --- Plan: which cases to create ------------------------------------------------------------
# (family, subtype, kind, options). Options: star (featured case), major (declare a major
# incident), age (minutes since opened), fixed (keep the subtype's severity), dup (key of the
# case this duplicates), material (materiality decision), hold/priv (legal hold, privileged),
# override, started_ago (regulatory clock start, minutes ago), unacked.

PLAN: list[tuple[str, str, str, dict]] = [
    ("A", "ransom_active", "closed_tp", {"major": "Encryption of a production file server; 3 hosts affected", "material": True, "fixed": True, "star": "ransom_closed"}),
    ("A", "ransom_active", "containment", {"major": "Active encryption on a file server; 2 hosts contained", "fixed": True, "age": 215, "star": "ransom_open", "owner": LEAD}),
    ("A", "cobalt", "closed_tp", {}), ("A", "cobalt", "closed_tp", {}),
    ("A", "cobalt", "analysis", {"age": 300, "fixed": True, "star": "cobalt_wait"}),
    ("A", "infostealer", "closed_tp", {}), ("A", "infostealer", "triage", {}),
    ("A", "miner", "closed_tp", {}), ("A", "rdp_lateral", "recovery", {}),
    ("A", "lolbin_ps", "closed_fp", {}), ("A", "lolbin_ps", "closed_fp", {}), ("A", "lolbin_ps", "closed_benign", {}),
    ("A", "psexec_admin", "closed_benign", {}), ("A", "psexec_admin", "closed_fp", {}),
    ("A", "lsass_backup", "closed_fp", {}), ("A", "lsass_backup", "closed_fp", {}),
    ("A", "av_test", "closed_benign", {}), ("A", "av_test", "closed_benign", {}),
    ("A", "lolbin_ps", "closed_fp", {}), ("A", "psexec_admin", "closed_fp", {}), ("A", "lsass_backup", "closed_fp", {}),
    ("A", "cobalt", "closed_dup", {"dup": "A03"}),
    ("A", "lolbin_ps", "new", {}), ("A", "psexec_admin", "new", {"unacked": True}),
    ("A", "cobalt", "triage", {}), ("A", "infostealer", "analysis", {}),
    ("B", "credphish", "closed_tp", {}), ("B", "credphish", "closed_tp", {}), ("B", "credphish", "closed_tp", {}),
    ("B", "credphish", "closed_tp", {}), ("B", "credphish", "closed_dup", {"dup": "B01"}),
    ("B", "attach", "closed_tp", {}), ("B", "attach", "closed_tp", {}), ("B", "qr", "closed_tp", {}),
    ("B", "spearexec", "closed_tp", {"override": ("critical", "Targets a member of the executive team")}),
    ("B", "oauth", "closed_tp", {}),
    ("B", "newsletter", "closed_fp", {}), ("B", "newsletter", "closed_fp", {}), ("B", "newsletter", "closed_fp", {}),
    ("B", "newsletter", "closed_benign", {}),
    ("B", "credphish", "new", {"unacked": True, "star": "phish_campaign"}), ("B", "credphish", "triage", {}),
    ("B", "attach", "triage", {}), ("B", "qr", "analysis", {}), ("B", "oauth", "analysis", {}),
    ("B", "spearexec", "containment", {}), ("B", "credphish", "eradication", {}), ("B", "attach", "post_incident", {}),
    ("C", "spray", "closed_tp", {}), ("C", "spray", "closed_tp", {}), ("C", "mailrule", "closed_tp", {}),
    ("C", "mailrule", "closed_tp", {}), ("C", "vendor_bec", "closed_tp", {"fixed": True}),
    ("C", "vendor_bec", "closed_tp", {}), ("C", "mfa_fatigue", "closed_tp", {}), ("C", "ato_phish", "closed_tp", {}),
    ("C", "travel", "closed_fp", {}), ("C", "travel", "closed_fp", {}), ("C", "travel", "closed_benign", {}),
    ("C", "spray", "new", {"age": 40, "unacked": True, "star": "spray_wait", "fixed": True}),
    ("C", "travel", "triage", {}), ("C", "spray", "analysis", {"age": 420}),
    ("C", "mfa_fatigue", "analysis", {}), ("C", "vendor_bec", "containment", {"age": 900, "star": "bec_open", "fixed": True}),
    ("C", "mailrule", "eradication", {}), ("C", "ato_phish", "recovery", {}),
    ("D", "vpn_exploit", "closed_tp", {}), ("D", "webshell", "closed_tp", {}), ("D", "rce_app", "closed_tp", {}),
    ("D", "scanner_fp", "closed_fp", {}), ("D", "scanner_fp", "closed_fp", {}),
    ("D", "noise_scan", "closed_benign", {}), ("D", "noise_scan", "closed_benign", {}),
    ("D", "vpn_exploit", "new", {}), ("D", "rce_app", "triage", {}), ("D", "webshell", "analysis", {}),
    ("D", "vpn_exploit", "containment", {}), ("D", "rce_app", "eradication", {}),
    ("E", "blob_public", "closed_tp", {"major": "Customer exports publicly readable for 4 days", "material": False}),
    ("E", "phi_laptop", "closed_tp", {}), ("E", "secret_leak", "closed_tp", {}),
    ("E", "misdirected_email", "closed_tp", {"material": False}), ("E", "dlp_upload", "closed_fp", {}),
    ("E", "secret_leak", "triage", {}),
    ("E", "misdirected_email", "analysis", {"age": 3700, "started_ago": 3300, "star": "gdpr_warn", "fixed": True}),
    ("E", "dlp_upload", "containment", {"age": 38880}), ("E", "blob_public", "post_incident", {}),
    ("E", "secret_leak", "post_incident", {}),
    ("F", "departing_download", "closed_tp", {"hold": True, "priv": True}), ("F", "usb_exfil", "closed_tp", {"priv": True}),
    ("F", "priv_misuse", "closed_fp", {}),
    ("F", "departing_download", "triage", {"hold": True, "priv": True, "star": "insider_hold", "age": 1500}),
    ("F", "priv_misuse", "analysis", {}), ("F", "usb_exfil", "containment", {"priv": True}),
    ("G", "volumetric", "closed_tp", {}), ("G", "volumetric", "closed_tp", {}), ("G", "l7", "closed_tp", {}),
    ("G", "l7", "closed_tp", {}), ("G", "traffic_spike", "closed_benign", {}), ("G", "l7", "containment", {}),
]  # fmt: skip

KIND_RES = {"closed_tp": "true_positive", "closed_fp": "false_positive", "closed_benign": "benign",
            "closed_dup": "duplicate"}  # fmt: skip
FAMILY_NAME = {"A": "Endpoint", "B": "Phishing", "C": "Account compromise", "D": "Vulnerability",
               "E": "Data exposure", "F": "Insider", "G": "DDoS"}  # fmt: skip

BYKEY: dict[str, dict] = {}
CAMPS = sc.make_campaigns(rng)
CAMP_N: dict[str, int] = {}
CAMP_WHEN: dict[tuple, float] = {}


def cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def norm(kind: str, value: str) -> str:
    if kind in ("domain", "email"):
        return value.lower().rstrip(".")
    if kind in ("md5", "sha1", "sha256"):
        return value.lower()
    return value.upper() if kind == "cve" else value


def defang(kind: str, value: str) -> str:
    if kind in ("domain", "ipv4"):
        return value.replace(".", "[.]")
    if kind == "url":
        return re.sub(r"^http", "hxxp", value).replace(".", "[.]")
    if kind == "email":
        local, _, dom = value.partition("@")
        return f"{local}[@]{dom.replace('.', '[.]')}"
    return value


# --- Alert payloads --------------------------------------------------------------------------

RISK = {"spray": "passwordSpray", "travel": "unlikelyTravel", "mfa_fatigue": "userReportedSuspiciousActivity",
        "ato_phish": "anomalousToken"}  # fmt: skip


def payload(sub: str, c: dict, title: str, sev: str, i: int, key: str) -> dict:
    s = S[sub]
    src = s["src"]
    tech = s["tech"][0] if s["tech"] else None
    main_host = c["srv"] if "{srv}" in s["title"] else c["host"]
    if src == "crowdstrike":
        return {"detection_id": f"ldt:{uid(key, 'det', i).replace('-', '')[:16]}:{4294967296 + i}", "title": title,
                "severity": s.get("sev", "Medium") if i == 0 else "High", "host": main_host, "user": c["user"],
                "tactic": TACTIC_NAME[TACTIC[tech]] if tech else "", "technique": tech or "",
                "filename": c["file"], "sha256": c["sha"], "remote_ip": c["ip"],
                "console_link": "https://falcon.example.test/activity-v2/detections"}
    if src == "elastic":
        rule = uid("rule", sub)
        return {"title": title, "alert_id": uid(key, "elastic", i), "rule_id": rule,
                "severity": s.get("sev", "Medium").lower(), "reason": s["desc"].format(**c)[:180],
                "host": main_host, "user": c["user"], "source_ip": c["ip"], "destination_ip": c["ip2"],
                "technique": tech or "", "cve": c["cve"],
                "rule_url": f"https://kibana.example.test/app/security/rules/id/{rule}"}
    if src == "entra_id_protection":
        risk = RISK[sub] if i == 0 else "maliciousIPAddress"
        return {"id": uid(key, "risk", i), "title": title, "riskEventType": risk,
                "riskLevel": "high" if s.get("sev") in ("Critical", "High") else "medium", "riskState": "atRisk",
                "source": "IdentityProtection", "activity": "signin", "ipAddress": c["ip"],
                "userPrincipalName": c["upn"], "userDisplayName": c["name"],
                "location": {"city": c["city"], "countryOrRegion": c["country"]}}
    if src == "email":
        body = {"title": title, "message_id": f"<{uid(key, 'msg', i)}@{c['dom']}>", "subject": c["subject"],
                "from": c["sender"], "reply_to": c["sender"], "to": [c["upn"], f"{c['other'].lower().replace(' ', '.')}@{ORG_DOMAIN}"],
                "urls": [c["url"]], "reported_by": c["upn"], "gateway_verdict": "delivered"}
        if sub == "attach":
            body["attachments"] = [{"name": c["file"], "sha256": c["sha"]}]
        return body
    if src == "m365_audit":
        if sub == "mailrule":
            return {"title": title, "operation": "New-InboxRule", "workload": "Exchange", "user": c["upn"],
                    "client_ip": c["ip"], "parameters": {"ForwardTo": f"accounts@{c['dom']}", "DeleteMessage": "False",
                                                         "SubjectOrBodyContainsWords": "invoice;payment"}}
        return {"title": title, "operation": "Consent to application", "workload": "AzureActiveDirectory",
                "user": c["upn"], "client_ip": c["ip"], "app_name": "DocView Pro", "scopes": ["Mail.Read", "Files.Read.All"]}
    if src == "cloud_audit":
        return {"title": title, "resource": c["bucket"], "operation": "Set container access level", "caller_ip": c["ip"],
                "public_access": True, "subscription": "hbk-prod"}
    if src == "dlp":
        insider = s["fam"] == "F"
        return {"title": title, "user": c["upn"], "policy": "Insider risk: bulk data movement" if insider else "Customer data egress",
                "destination": "USB mass storage" if sub == "usb_exfil" else c["dom"], "files": c["files"], "size_mb": c["gb"] * 1024}
    if src == "secret_scanning":
        return {"title": title, "repo": c["repo"], "secret_type": "cloud_access_key", "commit": c["sha"][:12], "pusher": c["user"]}
    if src in ("netflow", "cdn_waf"):
        return {"title": title, "target": c["app"], "peak_gbps": c["k"], "peak_rps": c["k"] * 100,
                "top_asns": ["AS64500", "AS64501", "AS64502"]}
    return {"title": title}


# --- Case construction -------------------------------------------------------------------------


def build(fam: str, n: int, sub: str, kind: str, opts: dict) -> dict:
    s = S[sub]
    key = f"{fam}{n:02d}"
    camps = CAMPS.get(sub)
    camp = None
    if camps:
        camp = camps[CAMP_N.get(sub, 0) % len(camps)]
        CAMP_N[sub] = CAMP_N.get(sub, 0) + 1
        CAMP_WHEN.setdefault((sub, camp["name"]), rng.uniform(8, 80))
    parent = BYKEY.get(opts.get("dup", ""))
    if parent:
        camp, c = parent["camp"], dict(parent["c"])
    else:
        c = sc.base_context(rng, camp)
        for k, v in s.get("set", {}).items():
            c[k] = v.format(**c)
    closed = kind.startswith("closed")
    state = "closed" if closed else kind
    sidx = STATES.index(state)
    res = KIND_RES.get(kind)
    fp_type = bool(s.get("fp"))
    tp = (kind == "closed_tp") or (not closed and not fp_type)

    imp, urg = s["imp"], s["urg"]
    if not opts.get("fixed") and not fp_type and rng.random() < 0.4:
        urg = {"high": "medium", "medium": rng.choice(["low", "high"]), "low": "medium"}[urg]
    sev = MATRIX[(imp, urg)]
    override = opts.get("override")
    sev_final = override[0] if override else sev
    owner = opts.get("owner") or rng.choice(ANALYSTS)
    if sev_final == "critical" and rng.random() < 0.5:
        owner = LEAD
    if state == "new" and not opts.get("owner") and rng.random() < 0.5:
        owner = None

    # Stage times, minutes after the case opened.
    path = list(range(8)) if tp else [0, 1, 2, 7]
    t = {0: 0.0}
    for prev, k in pairwise(path):
        base = BASE[k] if (tp or k < 7) else rng.uniform(30, 600)
        t[k] = t[prev] + max(2, round(base * SCALE[sev_final] * rng.uniform(0.6, 1.6)))
    if 2 in t and rng.random() < 0.15:  # slow triage: misses the triage target
        shift = round(SLA[sev_final][1] * rng.uniform(1.1, 1.8)) - t[2]
        for k in path[2:]:
            t[k] += max(0, shift)
    if 4 in t and tp and rng.random() < 0.15:  # slow containment: misses the contain target
        shift = round(SLA[sev_final][2] * rng.uniform(1.1, 1.5)) - t[4]
        for k in path[path.index(4):]:
            t[k] += max(0, shift)
    if rng.random() < 0.12 and sidx != 0:  # a late acknowledgement
        shift = round(SLA[sev_final][0] * rng.uniform(1.3, 2.6)) - t[1]
        for k in path[1:]:
            t[k] += max(0, shift)
    target_ack = SLA[sev_final][0]

    # Age of the case and, for closed cases, when it closed.
    if closed:
        t7 = t[7]
        if camp:
            created_ago = CAMP_WHEN[(sub, camp["name"])] * 1440 + rng.uniform(0, 3 * 1440)
        else:
            created_ago = rng.uniform(120, 84 * 1440 - t7) + t7
        created_ago = min(max(created_ago, t7 + 120 + rng.uniform(0, 400)), 89 * 1440)
    else:
        if "age" in opts:
            created_ago = opts["age"]
        elif sidx == 0:
            created_ago = target_ack * rng.choice([rng.uniform(0.15, 0.7), rng.uniform(0.15, 0.7), rng.uniform(0.8, 0.95), rng.uniform(1.3, 4)])
        else:
            nxt = path[path.index(sidx) + 1] if path.index(sidx) + 1 < len(path) else 7
            resid = BASE.get(nxt, 240) * SCALE[sev_final] * rng.uniform(0.2, 0.95)
            if rng.random() < 0.2:
                resid *= rng.uniform(2.5, 6)
            created_ago = t[sidx] + max(10, resid)
    if parent:  # a duplicate opens after the case it duplicates
        created_ago = max(min(created_ago, parent["created_ago"] - 60), t[7] + 30)
    created_ago = round(created_ago)

    # Milestones, minutes after opening (None = not reached).
    acked = state != "new" or (not opts.get("unacked") and rng.random() < 0.5)
    if sidx >= 1:
        ack = max(1, round(t[1] * rng.uniform(0.35, 0.9)))
    elif acked:
        ack = max(1, round(min(target_ack * rng.uniform(0.1, 0.8), created_ago - 1)))
    else:
        ack = None
    triaged = t[2] if (closed or sidx >= 2) else None
    contained = (t[4] if tp else t[7]) if (closed or sidx >= 4) else None
    closed_rel = t[7] if closed else None

    fmt = lambda text: cap(text.format(**c))
    title = fmt(s["title"])
    alert_title = s["alert"].format(**c)
    desc = fmt(s["desc"])
    if fp_type:
        desc += " " + cap(s["fp_reason"].format(**c)) if closed else ""
    techs = sorted(set(s["tech"]))
    tactics = sorted({TACTIC[x] for x in techs})
    tags = ["demo"] + (["featured", f"star:{opts['star']}"] if opts.get("star") else []) + \
        ([f"campaign:{camp['name']}"] if camp and not fp_type else []) + list(s.get("tags", []))
    regulated, regions = list(s.get("regulated", [])), list(s.get("regions", []))
    if opts.get("material") and sub == "ransom_active":
        regions = ["US"]
    restricted = fam == "F"
    case = {
        "key": key, "fam": fam, "sub": sub, "kind": kind, "state": state, "sidx": sidx, "resolution": res, "tp": tp,
        "fp_type": fp_type, "closed": closed, "template": s["template"], "impact": imp, "urgency": urg,
        "severity": sev_final, "priority": PRIORITY[sev_final], "override": override, "owner": owner, "source": s["src"],
        "tlp": "red" if fam == "F" else ("green" if sub == "newsletter" else "amber"),
        "pap": "red" if fam == "F" else ("green" if sub == "newsletter" else "amber"),
        "restricted": restricted, "regulated": regulated, "regions": regions, "bu": [s.get("bu", "Corporate")],
        "techniques": techs, "tactics": tactics, "tags": tags, "title": title, "description": desc, "c": c, "camp": camp,
        "created_ago": created_ago, "t": t, "path": path, "ack": ack, "triaged": triaged, "contained": contained,
        "closed_rel": closed_rel, "opts": opts, "major": opts.get("major"), "hold": bool(opts.get("hold")),
        "priv": bool(opts.get("priv")), "alerts": [], "notes": [], "events": [], "comments": [], "tasks": [],
        "evidence": [], "obs": [], "assets": [], "clocks": [], "disclosures": [], "decisions": [], "pir": None,
        "pir_actions": [], "runs": [], "last_activity": 0,
    }
    case["s"] = s
    case["alert_title"] = alert_title
    return case


def ago(case: dict, rel: float) -> float:
    """Minutes before load time of an instant rel minutes after the case opened."""
    return case["created_ago"] - rel


def fill_content(case: dict) -> None:
    """Alerts, assets, observables, timeline, notes, comments, evidence, tasks and PIR."""
    s, c, key = case["s"], case["c"], case["key"]
    t, path, closed, sidx, tp = case["t"], case["path"], case["closed"], case["sidx"], case["tp"]
    owner = case["owner"] or rng.choice(ANALYSTS)
    other = rng.choice([a for a in ANALYSTS if a != owner])
    horizon = case["closed_rel"] if closed else case["created_ago"]  # latest sensible instant

    reason = s["fp_reason"].format(**c) if s.get("fp_reason") else "the alerts match activity already tracked in the parent case"

    # Alerts
    if s["src"] != "manual":
        titles = [case["alert_title"]]
        if tp:
            titles += rng.sample(s.get("more", []), k=rng.randint(0, len(s.get("more", []))))
        group = c["host"] if s["src"] == "crowdstrike" else (c["upn"] if s["src"] in ("entra_id_protection", "m365_audit") else c.get("ip"))
        for i, ttl in enumerate(titles):
            rel = 0 if i == 0 else min(round(rng.uniform(3, 90)), max(3, int(horizon * 0.5)))
            case["alerts"].append({"i": i, "id": uid(key, "alert", i), "source": s["src"], "ext": f"demo-{key}-{i}", "group": group,
                                   "title": ttl, "rel": rel, "payload": payload(case["sub"], c, ttl, s.get("sev", "Medium"), i, key)})
    # Assets and observables
    seen = set()
    for kind, field in s.get("assets", []):
        if (kind, c[field]) not in seen:
            seen.add((kind, c[field]))
            case["assets"].append((kind, c[field]))
    for kind, field in s.get("obs", []):
        value = norm(kind, c[field])
        if (kind, value) not in {(k, v) for k, v in case["obs"]}:
            case["obs"].append((kind, value))
    iocs = ", ".join(f"`{defang(k, v)}`" for k, v in case["obs"][:3])
    assets_inline = ", ".join(f"`{v}`" for _, v in case["assets"][:3]) or "n/a"

    # Timeline
    def ev(rel, source, text, milestone=None, by=None):
        rel = min(rel, horizon - 1) if horizon > 1 else 0
        case["events"].append({"rel": max(rel, -100000), "source": source, "text": text, "milestone": milestone, "by": by or owner})
        case["last_activity"] = max(case["last_activity"], rel)

    src_label = s["src"].replace("_", "-")
    if tp and case["fam"] != "G":
        lag = rng.choice([90, 240, 600, 1500, 2800]) if case["sub"] != "ransom_active" else rng.choice([480, 1800, 4000])
        ev(-lag, "analyst", "Earliest known attacker activity, reconstructed during analysis", "first_compromise")
    ev(0, src_label, f"Detection: {case['alert_title']}" if case["alert_title"] else "Case opened from a service desk report", "detection")
    for a in case["alerts"][1:]:
        ev(a["rel"], src_label, f"Alert received: {a['title']}")
    if case["major"]:
        ev(t[1] + 6, "analyst", f"Major incident declared: {case['major']}", None, LEAD)
        case["major_rel"] = t[1] + 6
    if sidx >= 1 or closed:
        ev(t[1], "analyst", f"Triage: {s['triage'].format(**c)}")
    if tp:
        stages = {2: ("Analysis", "analysis"), 3: ("Containment", "contain"), 4: ("Eradication", "eradicate"),
                  5: ("Recovery", "recover")}
        for k, (label, field) in stages.items():
            if (closed or sidx >= k) and k in t:
                ev(t[k] + rng.randint(1, 25), "analyst", f"{label}: {s[field].format(**c)}",
                   {3: "containment", 4: "eradication"}.get(k))
        if closed or sidx >= 6:
            ev(t[6], "analyst", "Post-incident review scheduled")
    elif closed or sidx >= 2:
        ev(t[2], "analyst", f"Review: {reason}")
    if closed:
        word = {"true_positive": "true positive", "false_positive": "false positive", "benign": "benign", "duplicate": "duplicate"}[case["resolution"]]
        ev(t[7], "analyst", f"Case closed as {word}")

    # Notes
    def note(rel, body, by=None, priv=False, revise=False):
        rel = min(rel, horizon - 1) if horizon > 1 else 0
        case["notes"].append({"rel": rel, "body": body, "by": by or owner, "priv": priv, "revise": revise, "i": len(case["notes"])})
        case["last_activity"] = max(case["last_activity"], rel)

    if sidx >= 1 or closed:
        triage_note = f"## Triage\n- **Alert:** {case['alert_title'] or 'Reported by the service desk'} (`{src_label}`)\n- **Affected:** {assets_inline}\n- **Finding:** {s['triage'].format(**c)}"
        if iocs:
            triage_note += f"\n- **Indicators:** {iocs}"
        note(t[1] + 3, triage_note, revise=rng.random() < 0.25)
    if tp and (closed or sidx >= 2):
        note(t[2] + 10, f"## Analysis\n{cap(s['analysis'].format(**c))}.\n\n**Next steps**\n1. Contain the affected assets\n2. Confirm scope with the owning team\n3. Record indicators and update blocklists")
    if not tp and (closed or sidx >= 2):
        note(t[2] + 5, f"## Review\n{cap(reason)}\n\nNo containment is required.")
    if closed:
        label = {"true_positive": "True positive", "false_positive": "False positive", "benign": "Benign", "duplicate": "Duplicate"}[case["resolution"]]
        text = (s["resolution"] if tp else s.get("resolution_fp" if case["resolution"] != "benign" else "resolution_benign", s.get("fp_reason", ""))).format(**c)
        if case["resolution"] == "duplicate":
            text = "Duplicate of case #{{num:" + case["opts"]["dup"] + "}}. Alerts and indicators were already tracked there."
        note(t[7] - 1, f"## Resolution\n{text}\n\n**Disposition:** {label}")
    if case["fam"] == "F" and (closed or sidx >= 1):
        note(t[1] + 30, "## Privileged: prepared at the direction of counsel\nHR and Legal reviewed the evidence summary. Do not forward outside the response team.", by=LEGAL if LEGAL in UID else owner, priv=True)

    # Comments
    pool = ["Pulled the relevant logs and attached them under evidence.", f"@{other} can you review the next step before I proceed?",
            "Confirmed with the user; nothing further observed.", "Blocklist change is live; please verify from your side."] if tp else \
           ["Matches known automation; I will request a detection exception.", "Closing unless anyone objects.", "Owner confirmed the activity by chat."]
    if case["fam"] == "F":
        pool = ["Legal confirmed the preservation scope.", "HR will join the call at 15:00."]
    for i in range((2 if case["opts"].get("star") else rng.randint(0, 2)) if sidx >= 1 or closed else 0):
        who = owner if i == 0 else other
        rel = t[min(max(path[min(i + 1, len(path) - 1)], 1), 7)] + rng.randint(2, 30) if path else 10
        case["comments"].append({"rel": min(rel, horizon - 1), "by": who, "body": rng.choice(pool)})

    # Tasks from the template playbook
    existing = {}
    for pos, (tkey, ttl, deps, due_h, stage, crit) in enumerate(PLAYBOOK[case["template"]]):
        if crit and case["severity"] != "critical":
            continue
        tid = uid(key, "task", tkey)
        if closed:
            status = "done" if tp else "waived"
        elif sidx > stage:
            status = "done"
        elif sidx == stage:
            status = "in_progress"
        else:
            status = "open"
        done_rel = None
        if status == "done":
            done_rel = min(t.get(stage, t.get(7, 0)) + rng.randint(5, 60), horizon - 1) if tp else horizon - 1
        elif status == "waived":
            done_rel = t[7] - 1
        task = {"id": tid, "key": tkey, "title": ttl, "status": status, "deps": [existing[d] for d in deps if d in existing],
                "due_rel": due_h * 60 if due_h else None, "pos": pos, "done_rel": done_rel,
                "assignee": owner if status in ("in_progress", "done") or rng.random() < 0.5 else None,
                "waive": "Not applicable: the alert was not a true incident." if status == "waived" else None, "desc": "", "checklist": []}
        existing[tkey] = tid
        case["tasks"].append(task)

    # Evidence references (true positives that reached analysis)
    if tp and (closed or sidx >= 2) and (rng.random() < 0.75 or case["opts"].get("star")):
        names = {"A": [(f"{c['host']}-edr-triage.zip", "EDR triage package collected through Falcon RTR", "Falcon RTR session archive")],
                 "B": [(f"mail-trace-{key}.csv", "Message trace for all recipients", "Exchange message trace export")],
                 "C": [(f"signin-logs-{c['user']}.json", "Entra sign-in logs for the user", "Entra sign-in log export")],
                 "D": [(f"access-log-{c['srv']}.log", "Web access logs around the exploit", "Log archive, retained 90 days")],
                 "E": [(f"access-log-{c['bucket']}.csv", "Storage access logs", "Storage diagnostic logs")],
                 "F": [(f"share-audit-{c['user']}.csv", "File access audit", "Purview audit export")],
                 "G": [(f"netflow-peak-{key}.csv", "Netflow summary at peak", "Netflow collector export")]}[case["fam"]]
        for j, (nm, d, loc) in enumerate(names):
            when = t.get(2, 30) + 20 * (j + 1)
            case["evidence"].append({"id": uid(key, "ev", j), "name": nm, "desc": d, "loc": f"{loc} ({key})", "sha": sc.sha(f"{key}-{nm}"),
                                     "size": rng.randint(40_000, 90_000_000), "rel": min(when, horizon - 2), "by": owner,
                                     "from": s["src"].replace("_", "-"), "method": "Export"})

    # Post-incident review
    if tp and (closed or sidx >= 6):
        complete = closed
        case["pir"] = {"root": s["root"].format(**c), "factors": s["factors"].format(**c) if complete else "",
                       "well": sc.PIR_WELL[case["fam"]] if complete else "", "poor": sc.PIR_POOR[case["fam"]] if complete else "",
                       "rel": (t[7] - 5) if closed else t[6] + 30}
        for j, title_ in enumerate(s.get("actions", [])):
            base = case["pir"]["rel"]
            due_ago = ago(case, base) - 30 * 1440 + (j * 4 * 1440)  # due 30+ days after the review
            case["pir_actions"].append({"id": uid(key, "pir", j), "title": title_, "owner": rng.choice(ANALYSTS), "due_ago": due_ago,
                                        "done": closed and rng.random() < 0.55 and due_ago > -1000 or due_ago > 20 * 1440})

    # Regulatory clocks and disclosures
    if (regulated := case["regulated"]) and (closed or sidx >= 2):
        started_rel = t[2]
        if "started_ago" in case["opts"]:
            started_rel = case["created_ago"] - case["opts"]["started_ago"]
        for rkey, (rname, dur, warn, kind_, regs) in REGIMES.items():
            if kind_ in regulated and any(r == x or r.startswith(x + "-") for r in case["regions"] for x in regs):
                due_rel = started_rel + dur
                met = None
                if closed or sidx >= 6:
                    met = started_rel + round(dur * rng.uniform(0.35, 0.8))
                case["clocks"].append({"id": uid(key, "clock", rkey), "regime": rkey, "name": rname, "start": started_rel,
                                       "due": due_rel, "warn": due_rel - warn, "met": met})
        for clk in case["clocks"]:
            if clk["met"] is not None:
                recipient = {"gdpr": "Supervisory authority (EU)", "us_state": "State attorney general", "hipaa": "HHS Office for Civil Rights"}[clk["regime"]]
                case["disclosures"].append({"id": uid(key, "disc", clk["regime"]), "type": "regulator", "recipient": recipient, "rel": clk["met"],
                                            "summary": f"Breach notification filed under {clk['name']}.", "clock": clk["id"]})
        if case["sub"] == "blob_public" and closed:
            case["disclosures"].append({"id": uid(key, "disc", "cust"), "type": "customer", "recipient": "Affected customers (email)",
                                        "rel": t[6], "summary": "Customers notified of the exposure and the steps taken.", "clock": None})
    if case["opts"].get("material") is not None and (closed or sidx >= 3):
        mat = case["opts"]["material"]
        case["decisions"].append({"id": uid(key, "mat"), "material": mat, "by": "CISO and General Counsel" if mat else "Incident review board",
                                  "rel": t[4] if 4 in t else t[3],
                                  "why": "Encryption of a production file server disrupted operations for two days and exposed regulated systems." if mat
                                  else "No effect on financial results or critical operations; exposure limited and contained."})
        if mat:
            started_rel = case["decisions"][0]["rel"]
            case["clocks"].append({"id": uid(key, "clock", "sec_8k"), "regime": "sec_8k", "name": "SEC Form 8-K Item 1.05", "start": started_rel,
                                   "due": started_rel + 96 * 60, "warn": started_rel + 72 * 60, "met": started_rel + 58 * 60})
            case["disclosures"].append({"id": uid(key, "disc", "sec_8k"), "type": "regulator", "recipient": "SEC (Form 8-K Item 1.05)",
                                        "rel": started_rel + 58 * 60, "summary": "Form 8-K filed after the materiality determination.", "clock": uid(key, "clock", "sec_8k")})
            case["clocks"].append({"id": uid(key, "clock", "circia"), "regime": "circia", "name": "CIRCIA covered incident report", "start": started_rel,
                                   "due": started_rel + 72 * 60, "warn": started_rel + 48 * 60, "met": started_rel + 40 * 60})
            case["disclosures"].append({"id": uid(key, "disc", "circia"), "type": "regulator", "recipient": "CISA (covered incident report)",
                                        "rel": started_rel + 40 * 60, "summary": "Covered cyber incident report submitted within 72 hours.", "clock": uid(key, "clock", "circia")})

    case["owner_eff"] = owner
    case["other"] = other
    case["horizon"] = horizon


# =============================================================================================
# Part 2: assembling the dataset, workflows, run history, triage queue, live alerts
# =============================================================================================

TEMPLATE_RE = re.compile(r"\{\{\s*([A-Za-z0-9_.\-\[\]]+)\s*\}\}")
SEED_TOKEN_ACTOR = f"token:{uid('token', 'seed')}"


def lookup(data, path: str):
    for part in re.split(r"\.|\[(\d+)\]", path):
        if not part:
            continue
        if isinstance(data, dict):
            data = data.get(part)
        elif isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        else:
            return None
    return data


def render(template: str, data: dict):
    whole = TEMPLATE_RE.fullmatch(template.strip())
    if whole:
        return lookup(data, whole.group(1))
    return TEMPLATE_RE.sub(lambda m: "" if (v := lookup(data, m.group(1))) is None else str(v), template)


def trigger_matches(trigger: dict, alert: dict) -> bool:
    if trigger["sources"] and alert["source"] not in trigger["sources"]:
        return False
    if trigger["title_contains"] and trigger["title_contains"].lower() not in alert["title"].lower():
        return False
    data = {"payload": alert["payload"], "title": alert["title"], "source": alert["source"]}
    for cond in trigger["conditions"]:
        value = lookup(data, cond["path"])
        if cond["op"] == "exists":
            ok = value is not None
        elif value is None:
            ok = False
        elif cond["op"] == "equals":
            ok = str(value).lower() == cond["value"].lower()
        else:
            ok = cond["value"].lower() in str(value).lower()
        if not ok:
            return False
    return True


def step(name, action, inputs, mode, on_error="stop"):
    return {"name": name, "action": action, "mode": mode, "on_error": on_error, "inputs": inputs}


UPN = "{{alert.payload.userPrincipalName}}"
WORKFLOWS = [
    {"key": "spray", "name": "Password spray: contain account", "enabled": True,
     "description": "Forces a password change and revokes sessions for an account that Entra ID Protection flags for password spray. Each change waits for approval.",
     "trigger": {"sources": ["entra_id_protection"], "title_contains": "", "conditions": [{"path": "payload.riskEventType", "op": "equals", "value": "passwordSpray"}]},
     "steps": [step("Record the finding", "case.add_note", {"body": "Entra ID Protection reported a password spray against " + UPN + " from {{alert.payload.ipAddress}}. The containment steps below wait for approval."}, "auto"),
               step("Require a password change", "entra.require_password_change", {"user": UPN}, "approval"),
               step("Revoke sign-in sessions", "entra.revoke_sessions", {"user": UPN}, "approval"),
               step("Log containment", "case.add_timeline_event", {"description": "Password change forced and sessions revoked for " + UPN}, "auto")]},
    {"key": "edr", "name": "Ransomware precursor: contain host", "enabled": True,
     "description": "On a critical CrowdStrike detection, records the finding, adds a task for the host owner, and network-contains the host after approval.",
     "trigger": {"sources": ["crowdstrike"], "title_contains": "", "conditions": [{"path": "payload.severity", "op": "equals", "value": "Critical"}]},
     "steps": [step("Record the detection", "case.add_note", {"body": "CrowdStrike raised a critical detection on {{alert.payload.host}}: {{alert.title}}. Host containment waits for approval."}, "auto"),
               step("Task the host owner", "case.add_task", {"title": "Confirm containment with the owner of {{alert.payload.host}}", "description": "Check whether the host runs a production service before it stays isolated."}, "auto"),
               step("Contain the host", "crowdstrike.contain_host", {"host": "{{alert.payload.host}}"}, "approval"),
               step("Log containment", "case.add_timeline_event", {"description": "Host {{alert.payload.host}} network-contained through CrowdStrike"}, "auto")]},
    {"key": "phish", "name": "Phishing: first response", "enabled": True,
     "description": "Records the reported message and opens the standard first-response task. Runs without approval and needs no connector.",
     "trigger": {"sources": ["email"], "title_contains": "", "conditions": [{"path": "payload.gateway_verdict", "op": "equals", "value": "delivered"}]},
     "steps": [step("Record the message", "case.add_note", {"body": "Reported by {{alert.payload.reported_by}}.\n- Sender: {{alert.payload.from}}\n- Subject: {{alert.payload.subject}}\n- First URL: {{alert.payload.urls[0]}}"}, "auto"),
               step("Search all mailboxes", "case.add_task", {"title": "Search all mailboxes for the subject: {{alert.payload.subject}}", "description": "Count recipients and note who opened or clicked."}, "auto"),
               step("Log the first response", "case.add_timeline_event", {"description": "Phishing first response started for the message from {{alert.payload.from}}"}, "auto")]},
    {"key": "takeover", "name": "Account takeover: revoke sessions and app tokens", "enabled": True,
     "description": "After a suspicious inbox rule, revokes the user's Entra sessions and resets Slack sessions. Both wait for approval.",
     "trigger": {"sources": ["m365_audit"], "title_contains": "", "conditions": [{"path": "payload.operation", "op": "equals", "value": "New-InboxRule"}]},
     "steps": [step("Record the finding", "case.add_note", {"body": "A new inbox rule was created by {{alert.payload.user}} from {{alert.payload.client_ip}}. Revocation steps wait for approval."}, "auto"),
               step("Revoke sign-in sessions", "entra.revoke_sessions", {"user": "{{alert.payload.user}}"}, "approval"),
               step("Reset Slack sessions", "slack.reset_sessions", {"user": "{{alert.payload.user}}"}, "approval", "continue"),
               step("Log revocation", "case.add_timeline_event", {"description": "Sessions revoked for {{alert.payload.user}}"}, "auto")]},
    {"key": "insider", "name": "Insider threat: legal and HR checklist", "enabled": True,
     "description": "For insider-risk DLP alerts: adds the Legal and HR checklist so nothing happens before counsel is engaged.",
     "trigger": {"sources": ["dlp"], "title_contains": "", "conditions": [{"path": "payload.policy", "op": "contains", "value": "Insider risk"}]},
     "steps": [step("Record the alert", "case.add_note", {"body": "DLP insider-risk policy matched for {{alert.payload.user}}: {{alert.title}}. Engage Legal and HR before any action. Do not contact the subject."}, "auto"),
               step("Brief Legal and HR", "case.add_task", {"title": "Brief Legal and HR on {{alert.payload.user}}", "description": "Share the evidence summary through counsel only."}, "auto"),
               step("Request a legal hold", "case.add_task", {"title": "Place a legal hold on the mailbox and files of {{alert.payload.user}}", "description": ""}, "auto"),
               step("Log the checklist", "case.add_timeline_event", {"description": "Legal and HR checklist started for the insider-risk alert"}, "auto")]},
    {"key": "gate", "name": "Demo: approval gate (no connectors needed)", "enabled": True,
     "description": "Shows the approval flow without any connector. Starts on alerts from the demo_lab source and waits for approval before it adds a task.",
     "trigger": {"sources": ["demo_lab"], "title_contains": "", "conditions": []},
     "steps": [step("Record the alert", "case.add_note", {"body": "Demo alert received: {{alert.title}}. The next step waits for approval."}, "auto"),
               step("Add a review task", "case.add_task", {"title": "Review demo alert: {{alert.title}}", "description": "Created by the approval-gate demo workflow."}, "approval"),
               step("Log completion", "case.add_timeline_event", {"description": "Approval-gate demo workflow finished"}, "auto")]},
    {"key": "patch", "name": "Vulnerability: notify patch owner", "enabled": False,
     "description": "Disabled in the demo: posts the CVE and host to a patching webhook. Add a real HTTPS URL and enable it to try it.",
     "trigger": {"sources": ["elastic"], "title_contains": "", "conditions": [{"path": "payload.cve", "op": "exists", "value": ""}]},
     "steps": [step("Notify the patch owner", "http.post", {"url": "https://hooks.example.test/patching", "body": "{\"cve\": \"{{alert.payload.cve}}\", \"host\": \"{{alert.payload.host}}\"}"}, "approval")]},
]
WF_ID = {w["key"]: uid("workflow", w["key"]) for w in WORKFLOWS}


def step_output(action: str, inputs: dict, ids: dict) -> dict:
    if action == "case.add_note":
        return {"note_id": ids["note"]}
    if action == "case.add_task":
        return {"task_id": ids["task"]}
    if action == "case.add_timeline_event":
        return {"event_id": ids["event"]}
    if action == "crowdstrike.contain_host":
        return {"host_id": uid("falcon", inputs.get("host", "")).replace("-", ""), "action": "contain"}
    if action == "entra.require_password_change":
        return {"force_change_password_next_sign_in": True}
    if action == "entra.revoke_sessions":
        return {"revoked": True}
    if action == "slack.reset_sessions":
        return {"user_id": "U" + uid("slack", inputs.get("user", "")).replace("-", "")[:9].upper(), "sessions_reset": True}
    return {}


def build_runs(case: dict) -> None:
    """Start every matching enabled workflow per alert, as the engine does, and play it forward."""
    for a in case["alerts"]:
        alert = {"source": a["source"], "title": a["title"], "payload": a["payload"]}
        for w in WORKFLOWS:
            if not w["enabled"] or not trigger_matches(w["trigger"], alert):
                continue
            case["runs"].append({"w": w, "alert": a})
    for r in case["runs"]:
        w, a = r["w"], r["alert"]
        run_id = uid("run", w["key"], a["id"])
        ctx = {"alert": {"id": a["id"], "title": a["title"], "source": a["source"], "external_id": a["ext"],
                         "group_key": a["group"], "payload": a["payload"]},
               "case": {"number": f"__NUM:{case['key']}__", "title": case["title"], "severity": case["severity"], "priority": case["priority"]}}
        r.update(id=run_id, ctx=ctx, start=a["rel"] + 0.2, steps=[])
        approvals_seen = 0
        stop = None  # "rejected" or "waiting" once reached
        t = r["start"]
        for pos, sd in enumerate(w["steps"]):
            inputs = {k: render(v, ctx_for_render(ctx)) for k, v in sd["inputs"].items()}
            row = {"id": uid("wstep", run_id, pos), "pos": pos, "name": sd["name"], "action": sd["action"], "mode": sd["mode"],
                   "on_error": sd["on_error"], "inputs": inputs, "status": "pending", "output": None, "error": None,
                   "decided_by": None, "decided_at": None, "reason": None, "started": None, "finished": None, "side": None}
            r["steps"].append(row)
            if stop:
                row["status"] = "skipped" if stop == "rejected" else "pending"
                continue
            if sd["mode"] == "approval":
                approvals_seen += 1
                outcome = approval_outcome(case, r, approvals_seen)
                if outcome == "waiting":
                    row["status"] = "awaiting_approval"
                    stop = "waiting"
                    continue
                t += rng.uniform(4, 40)
                row.update(decided_by=actor(case["owner_eff"] if rng.random() < 0.7 else LEAD), decided_at=t)
                if outcome == "rejected":
                    row.update(status="rejected", reason="No containment needed: the activity was reviewed and is expected.")
                    stop = "rejected"
                    continue
                row["reason"] = rng.choice(["Approved", "Approved after confirming with the user", "Approved: matches the incident scope"])
            t += rng.uniform(0.02, 0.08)
            row.update(started=t, finished=t + 0.03)
            t += 0.03
            if outcome_failure(case, r, sd):
                row.update(status="failed", error="Entra ID connector: 403 insufficient privileges to complete the operation" if sd["action"].startswith("entra.") else "The connector rejected the request: not authorized")
                stop = "failed"
                continue
            row["status"] = "succeeded"
            row["side"] = {"note": uid("wnote", row["id"]), "task": uid("wtask", row["id"]), "event": uid("wevent", row["id"])}
            row["output"] = step_output(sd["action"], inputs, row["side"])
        r["end"] = t
        statuses = {x["status"] for x in r["steps"]}
        r["status"] = ("failed" if "failed" in statuses else "cancelled" if "rejected" in statuses
                       else "waiting" if "awaiting_approval" in statuses else "succeeded")


def ctx_for_render(ctx: dict) -> dict:
    return ctx


FAILED_ONE: list = []


def outcome_failure(case: dict, r: dict, sd: dict) -> bool:
    """One closed true positive keeps a failed connector step so the demo can show a failure."""
    if FAILED_ONE or not case["closed"] or not case["tp"] or not sd["action"].startswith("entra."):
        return False
    FAILED_ONE.append(r["id"])
    return True


def approval_outcome(case: dict, r: dict, n: int) -> str:
    if case["closed"]:
        return "approved" if case["tp"] else "rejected"
    return "approved" if case["sidx"] >= 3 and case["tp"] else "waiting"


def finalize_runs(case: dict) -> None:
    """Rows the steps created on the case: notes, tasks, and timeline events by the workflow."""
    for r in case["runs"]:
        who = f"workflow:{r['id']}"
        for row in r["steps"]:
            if row["status"] not in ("succeeded", "failed"):
                continue
            rel = row["finished"]
            desc = f"{r['w']['name']}: {row['name']} {row['status']}" + (f" ({row['error']})" if row["error"] else "")
            case["events"].append({"rel": rel, "source": "workflow", "text": desc, "milestone": None, "by": None, "who": who,
                                   "id": row["side"]["event"] if row["side"] and row["action"] == "case.add_timeline_event" else None})
            if row["status"] != "succeeded":
                continue
            if row["action"] == "case.add_note":
                case["notes"].append({"rel": rel, "body": row["inputs"]["body"], "by": None, "who": who, "priv": False,
                                      "revise": False, "id": row["side"]["note"], "i": 900})
            if row["action"] == "case.add_task":
                case["tasks"].append({"id": row["side"]["task"], "key": None, "title": row["inputs"]["title"][:300], "status": "done" if case["closed"] else "open",
                                      "deps": [], "due_rel": None, "pos": 100 + len(case["tasks"]), "done_rel": rel + 30 if case["closed"] else None,
                                      "assignee": None, "waive": None, "desc": row["inputs"].get("description") or "", "checklist": [], "created_rel": rel})
            case["last_activity"] = max(case["last_activity"], rel)
        if case["closed"]:
            r["end"] = min(r["end"], case["closed_rel"] - 1)


# --- Triage queue -------------------------------------------------------------------------------

QUEUE = []


def build_queue(cases: list[dict]) -> None:
    open_by_sub = {}
    for c in cases:
        if not c["closed"]:
            open_by_sub.setdefault(c["sub"], c)
    plan = [("credphish", "new", True), ("credphish", "new", False), ("vpn_exploit", "new", True), ("cobalt", "new", True),
            ("spray", "new", False), ("secret_leak", "new", False), ("lolbin_ps", "new", False), ("oauth", "new", False),
            ("travel", "new", False), ("scanner_fp", "dismissed", False), ("psexec_admin", "dismissed", False),
            ("newsletter", "dismissed", False), ("av_test", "dismissed", False)]
    for i, (sub, status, share) in enumerate(plan):
        s = S[sub]
        camps = CAMPS.get(sub)
        c = sc.base_context(rng, camps[0] if (camps and share) else None)
        for k, v in s.get("set", {}).items():
            c[k] = v.format(**c)
        src_case = open_by_sub.get(sub)
        if share and src_case:
            for k in ("ip", "ip2", "dom", "sha", "url", "sender"):
                c[k] = src_case["c"][k]
        title = s["alert"].format(**c) or s["title"].format(**c)
        item = {"id": uid("queue", i), "sub": sub, "status": status, "source": s["src"] if s["src"] != "manual" else "email",
                "ext": f"demo-queue-{i + 1}", "title": title, "template": s["template"], "shared": bool(share and src_case),
                "payload": payload(sub, c, title, s.get("sev", "Medium"), 0, f"queue{i}"), "c": c}
        item["group"] = c["host"] if s["src"] == "crowdstrike" else c["upn"]
        if status == "new":
            item["rel_ago"] = round(rng.uniform(6, 260))
        else:
            item["rel_ago"] = round(rng.uniform(500, 3000))
            item["by"] = rng.choice(ANALYSTS)
            item["reason"] = {"scanner_fp": "Approved vulnerability scanner from the scanning range.",
                              "psexec_admin": "Scheduled maintenance window; the change ticket matches.",
                              "newsletter": "Vendor newsletter on the allow list.",
                              "av_test": "Detonation by the malware team in the lab."}[sub]
        QUEUE.append(item)


# --- Live replay payloads ---------------------------------------------------------------------------


def live_alerts() -> dict[str, dict]:
    ip = lambda n: f"203.0.113.{n}"
    base = lambda **kw: kw
    return {
        "spray": base(template="bec", source="entra_id_protection", title="Password spray against a finance account",
                      external_id="demo-live-spray-__RUN__", group_key="spray-amara-__RUN__",
                      description="Entra ID Protection reported a password spray against the account.",
                      payload={"id": "demo-live-spray-__RUN__", "riskEventType": "passwordSpray", "riskLevel": "high", "riskState": "atRisk",
                               "source": "IdentityProtection", "ipAddress": ip(77), "userPrincipalName": "amara.eklund@" + ORG_DOMAIN,
                               "userDisplayName": "Amara Eklund", "location": {"city": "Bucharest", "countryOrRegion": "RO"}}),
        "edr": base(template="ransomware", source="crowdstrike", title="Ransomware behavior: mass file modification on HBK-FS07",
                    external_id="demo-live-edr-__RUN__", group_key="HBK-FS07-__RUN__",
                    payload={"detection_id": "ldt:demo-live-__RUN__:4294967296", "severity": "Critical", "host": "HBK-FS07",
                             "user": "svc-backup", "tactic": "Impact", "technique": "T1486", "filename": "locker.exe",
                             "sha256": sc.sha("demo-live-edr"), "remote_ip": ip(91)}),
        "phish": base(template="phishing", source="email", title="Reported phishing: Updated benefits enrollment",
                      external_id="demo-live-phish-__RUN__", group_key="phish-__RUN__",
                      payload={"message_id": "<demo-live-__RUN__@benefits-update.example>", "subject": "Updated benefits enrollment",
                               "from": "hr-benefits@benefits-update.example", "to": ["yara.vasquez@" + ORG_DOMAIN],
                               "urls": ["http://benefits-update.example/login"], "reported_by": "yara.vasquez@" + ORG_DOMAIN,
                               "gateway_verdict": "delivered"}),
        "gate": base(template="vulnerability_exploitation", source="demo_lab", title="Demo alert: approval gate walkthrough",
                     external_id="demo-live-gate-__RUN__", group_key="gate-__RUN__", payload={"note": "Synthetic alert for the approval-gate demo."}),
        "triage": base(template="phishing", source="email", title="Reported phishing: Voicemail received (1 new message)", triage=True,
                       external_id="demo-live-triage-__RUN__",
                       payload={"message_id": "<demo-live-triage-__RUN__@voice-mail.example>", "subject": "Voicemail received (1 new message)",
                                "from": "noreply@voice-mail.example", "to": ["leon.sandoval@" + ORG_DOMAIN],
                                "urls": ["http://voice-mail.example/listen"], "reported_by": "leon.sandoval@" + ORG_DOMAIN, "gateway_verdict": "delivered"}),
        "group-1": base(template="vulnerability_exploitation", source="elastic", title="Suspicious process tree on HBK-WEB03",
                        external_id="demo-live-group-__RUN__-1", group_key="HBK-WEB03-__RUN__",
                        payload={"host": "HBK-WEB03", "alert_id": "demo-live-group-__RUN__-1", "severity": "high", "source_ip": ip(120)}),
        "group-2": base(template="vulnerability_exploitation", source="elastic", title="Outbound connection to a rare destination from HBK-WEB03",
                        external_id="demo-live-group-__RUN__-2", group_key="HBK-WEB03-__RUN__",
                        payload={"host": "HBK-WEB03", "alert_id": "demo-live-group-__RUN__-2", "severity": "high", "destination_ip": ip(120)}),
    }


# =============================================================================================
# Part 3: SQL, CSV and files
# =============================================================================================

NUM: dict[str, int] = {}
OUT: list[str] = []


def q(text) -> str:
    """A SQL text expression; {{num:KEY}} becomes the case number computed at load time."""
    parts = re.split(r"\{\{num:([A-Za-z0-9]+)\}\}", str(text))
    out = []
    for i, p in enumerate(parts):
        if i % 2 == 0:
            if p:
                out.append("'" + p.replace("'", "''") + "'")
        else:
            out.append(f"pg_temp.num({NUM[p]})::text")
    return " || ".join(out) if out else "''"


def lit(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    return q(s) if "{{num:" in s else "'" + s.replace("'", "''") + "'"


def arr(items, typ="text") -> str:
    if not items:
        return f"'{{}}'::{typ}[]"
    return "array[" + ", ".join(lit(i) for i in items) + f"]::{typ}[]"


def jb(obj) -> str:
    text = json.dumps(obj, separators=(",", ":"))
    for key in NUM:
        text = text.replace(f'"__NUM:{key}__"', "{{num:" + key + "}}")
    return f"({q(text)})::jsonb"


def insert(table: str, cols: list[str], rows: list[list[str]], tail: str = "") -> None:
    for i in range(0, len(rows), 40):
        chunk = rows[i:i + 40]
        body = ",\n".join("  (" + ", ".join(r) + ")" for r in chunk)
        OUT.append(f"insert into {table} ({', '.join(cols)}) values\n{body}{tail};\n")


def at(case: dict, rel: float, whole: bool = False) -> str:
    """SQL time for an instant rel minutes after the case opened, never after it closed or now."""
    cap = case["closed_rel"] if case["closed"] else case["created_ago"] - 0.5
    minutes = case["created_ago"] - min(rel, cap)
    minutes = round(minutes) if whole else round(minutes, 2)
    return f"pg_temp.ago({minutes})"


def raw(case: dict, rel: float) -> str:
    """Like at() but allows the future (deadlines)."""
    return f"pg_temp.ago({round(case['created_ago'] - rel, 2)})"


def ago_min(minutes: float) -> str:
    return f"pg_temp.ago({round(minutes, 2)})"


def tid() -> str:
    return "pg_temp.tid()"


def emit_header() -> None:
    OUT.append("""-- Eagle Eye demo data. Generated by demo/generate.py; do not edit by hand.
-- Load:  psql -v tenant=detect-respond -f demo/out/seed.sql   (demo/load.sh does this inside the compose stack)
-- All data is synthetic. Every timestamp is relative to the moment of loading.
\\set ON_ERROR_STOP on
begin;

create temp table demo_ctx as
select t.id as tenant_id, date_trunc('minute', now()) as now_ts,
       coalesce((select n.last from case_numbers n where n.tenant_id = t.id), 0) as base
from tenants t where t.slug = :'tenant';

do $$
begin
  if not exists (select 1 from demo_ctx) then
    raise exception 'tenant not found: pass -v tenant=<slug>';
  end if;
end $$;

do $$ begin perform set_config('app.tenant_id', (select tenant_id::text from demo_ctx), true); end $$;

create function pg_temp.tid() returns uuid language sql stable as $$ select tenant_id from demo_ctx $$;
create function pg_temp.ago(m numeric) returns timestamptz language sql stable
  as $$ select now_ts - m * interval '1 minute' from demo_ctx $$;
create function pg_temp.num(k int) returns int language sql stable as $$ select base + k from demo_ctx $$;

do $$
begin
  if exists (select 1 from cases where tenant_id = pg_temp.tid() and 'demo' = any(tags)) then
    raise exception 'demo cases already exist: run demo/load.sh --reset first';
  end if;
end $$;
""")


def emit(cases: list[dict]) -> None:
    emit_header()
    T = tid()

    # Users and memberships
    rows, mem = [], []
    for u, n, role in USERS:
        rows.append([lit(UID[u]), lit(f"demo-{u}"), lit(f"demo-{u}"), lit(f"{u}@{ORG_DOMAIN.replace('halbrook.example', 'example.test')}"), lit(n)])
        mem.append([lit(UID[u]), T, lit(role)])
        if role in ("ir_lead", "legal"):
            mem.append([lit(UID[u]), T, lit("restricted_case")])
    OUT.append("-- Demo analysts (synthetic accounts; they cannot sign in, they only own cases)\n")
    insert("users", ["id", "subject", "username", "email", "display_name"], rows, " on conflict do nothing")
    insert("memberships", ["user_id", "tenant_id", "grant_name"], mem, " on conflict do nothing")

    # Assets and observables through staging tables, then links
    assets, obs = {}, {}
    for c in cases:
        for k, v in c["assets"]:
            assets[(k, v)] = uid("asset", k, v)
        for k, v in c["obs"]:
            obs[(k, v)] = uid("obs", k, v)
    verdict = {}
    for c in cases:
        for k, v in c["obs"]:
            if k in ("user", "process", "filename", "registry_key"):
                continue
            cur = verdict.get((k, v))
            if c["tp"] and not c["fp_type"]:
                verdict[(k, v)] = ("malicious", rng.randint(75, 98), "Confirmed in an incident")
            elif cur is None and c["closed"] and k in ("ipv4", "domain", "sha256"):
                verdict[(k, v)] = ("benign", rng.randint(60, 90), "Reviewed and cleared")
    OUT.append("-- Assets and observables (existing rows with the same name or value are reused)\n")
    insert("assets", ["id", "tenant_id", "kind", "name", "created_at"],
           [[lit(i), T, lit(k), lit(v), ago_min(rng.randint(60, 120 * 1440))] for (k, v), i in assets.items()],
           " on conflict (tenant_id, kind, name) do nothing")
    orows = []
    for (k, v), i in obs.items():
        vd = verdict.get((k, v))
        orows.append([lit(i), T, lit(k), lit(v), ago_min(rng.randint(60, 80 * 1440))] +
                     ([lit(vd[0]), lit(vd[1]), lit(vd[2]), lit(actor(rng.choice(ANALYSTS))), ago_min(rng.randint(30, 60 * 1440))] if vd else [lit("unknown")] + ["null"] * 4))
    insert("observables", ["id", "tenant_id", "type", "value", "created_at", "verdict", "confidence", "verdict_note", "verdict_by", "verdict_at"],
           orows, " on conflict (tenant_id, type, value) do nothing")

    # Cases
    OUT.append("-- Cases\n")
    rows = []
    for c in cases:
        rows.append([
            lit(uid("case", c["key"])), T, f"pg_temp.num({c['n']})", lit(c["title"]), lit(c["description"]), lit(c["state"]), lit(c["template"]),
            lit(c["impact"]), lit(c["urgency"]), lit(c["severity"]), lit(c["priority"]),
            lit(c["override"][1] if c["override"] else None), lit(actor(c["owner"]).split(":")[1] if c["owner"] else None),
            lit(c["source"]), lit(c["tlp"]), lit(c["pap"]), lit(c["restricted"]), arr(c["regulated"]), arr(c["regions"]), arr(c["bu"]),
            arr(c["techniques"]), "'{}'::jsonb", lit(c["resolution"]), at(c, 0), at(c, 0),
            at(c, c["last_activity"]) if not c["closed"] else at(c, c["closed_rel"]),
            at(c, c["closed_rel"]) if c["closed"] else "null",
            at(c, c["ack"]) if c["ack"] is not None else "null",
            at(c, c["triaged"]) if c["triaged"] is not None else "null",
            at(c, c["contained"]) if c["contained"] is not None else "null",
            at(c, c["major_rel"]) if c["major"] else "null", lit(c["major"]),
            lit(c["hold"]), lit(c["priv"]), arr(c["tags"]), arr(c["tactics"]),
        ])
    insert("cases", ["id", "tenant_id", "number", "title", "description", "state", "category", "impact", "urgency", "severity", "priority",
                     "override_justification", "owner_id", "source", "tlp", "pap", "restricted", "regulated_data", "data_regions", "business_units",
                     "attack_techniques", "custom", "resolution", "detected_at", "created_at", "updated_at", "closed_at", "acknowledged_at",
                     "triaged_at", "contained_at", "major_incident_at", "major_incident_reason", "legal_hold", "privileged", "tags", "attack_tactics"], rows)
    OUT.append(f"insert into case_numbers (tenant_id, last) values ({T}, pg_temp.num({len(cases)}))\n"
               f"  on conflict (tenant_id) do update set last = greatest(case_numbers.last, excluded.last);\n")

    # Links
    insert("case_assets", ["case_id", "asset_id", "tenant_id"],
           [[lit(uid("case", c["key"])), f"(select id from assets where tenant_id = {T} and kind = {lit(k)} and name = {lit(v)})", T]
            for c in cases for k, v in c["assets"]], " on conflict do nothing")
    insert("case_observables", ["case_id", "observable_id", "tenant_id", "added_at"],
           [[lit(uid("case", c["key"])), f"(select id from observables where tenant_id = {T} and type = {lit(k)} and value = {lit(v)})", T, at(c, 1)]
            for c in cases for k, v in c["obs"]], " on conflict do nothing")

    # Alerts of cases
    OUT.append("-- Alerts that opened or joined each case\n")
    rows = []
    for c in cases:
        for a in c["alerts"]:
            rows.append([lit(a["id"]), T, lit(uid("case", c["key"])), lit(a["source"]), lit(a["ext"]), lit(a["group"]), lit(a["title"]),
                         jb(a["payload"]), at(c, a["rel"]), lit("promoted"), lit(c["template"])])
    insert("alerts", ["id", "tenant_id", "case_id", "source", "external_id", "group_key", "title", "payload", "received_at", "status", "template"], rows)

    # Timeline
    OUT.append("-- Timelines, notes, comments, tasks\n")
    rows = []
    for c in cases:
        for i, e in enumerate(c["events"]):
            who = e.get("who") or (actor(e["by"]) if e["source"] == "analyst" else SEED_TOKEN_ACTOR)
            rows.append([lit(e.get("id") or uid(c["key"], "event", i)), T, lit(uid("case", c["key"])), at(c, e["rel"]), lit(e["source"]),
                         lit(e["text"]), lit(e["milestone"]), lit(who), at(c, max(e["rel"], 0))])
    insert("timeline_events", ["id", "tenant_id", "case_id", "occurred_at", "source", "description", "milestone", "recorded_by", "recorded_at"], rows)

    rows, revs = [], []
    for c in cases:
        for i, n in enumerate(c["notes"]):
            nid = n.get("id") or uid(c["key"], "note", i)
            by = n.get("who") or actor(n["by"])
            body, rev, upd_by, upd_rel = n["body"], 1, by, n["rel"]
            revs.append([T, lit(nid), "1", lit(body), lit(n["priv"]), lit(by), at(c, n["rel"])])
            if n.get("revise"):
                body = body + "\n\n**Update:** confirmed with the asset owner; no further action needed."
                rev, upd_by, upd_rel = 2, actor(c["other"]), n["rel"] + rng.randint(8, 60)
                revs.append([T, lit(nid), "2", lit(body), lit(n["priv"]), lit(upd_by), at(c, upd_rel)])
            rows.append([lit(nid), T, lit(uid("case", c["key"])), lit(body), lit(n["priv"]), str(rev), lit(by), at(c, n["rel"]), lit(upd_by), at(c, upd_rel)])
    insert("notes", ["id", "tenant_id", "case_id", "body", "privileged", "revision", "created_by", "created_at", "updated_by", "updated_at"], rows)
    insert("note_revisions", ["tenant_id", "note_id", "revision", "body", "privileged", "edited_by", "edited_at"], revs)

    rows = []
    for c in cases:
        for i, m in enumerate(c["comments"]):
            rows.append([lit(uid(c["key"], "comment", i)), T, lit(uid("case", c["key"])), lit(m["body"]), lit(actor(m["by"])), at(c, m["rel"])])
    insert("comments", ["id", "tenant_id", "case_id", "body", "author", "created_at"], rows)

    rows = []
    for c in cases:
        for tk in c["tasks"]:
            created = tk.get("created_rel", 0)
            done = tk["status"] in ("done", "waived")
            rows.append([lit(tk["id"]), T, lit(uid("case", c["key"])), lit(tk["title"]), lit(tk["desc"]), lit(tk["status"]),
                         lit(UID[tk["assignee"]] if tk["assignee"] else None),
                         raw(c, tk["due_rel"]) if tk["due_rel"] else "null", arr(tk["deps"], "uuid"), "'[]'::jsonb", lit(tk["waive"]),
                         lit(tk["key"]), str(tk["pos"]), at(c, created), at(c, tk["done_rel"]) if done and tk["done_rel"] is not None else "null"])
    insert("tasks", ["id", "tenant_id", "case_id", "title", "description", "status", "assignee_id", "due_at", "depends_on", "checklist",
                     "waive_reason", "playbook_key", "position", "created_at", "completed_at"], rows)

    # Evidence and chain of custody
    OUT.append("-- Evidence references and their chain of custody\n")
    ev_rows, cu_rows = [], []
    for c in cases:
        for e in c["evidence"]:
            by = actor(e["by"])
            ev_rows.append([lit(e["id"]), T, lit(uid("case", c["key"])), lit("reference"), lit(e["name"]), lit(e["desc"]), str(e["size"]),
                            lit(e["loc"]), lit("reference"), lit(e["sha"]), lit(by), at(c, e["rel"], True)])
            collected = json.dumps({"collected_at": "@T@", "collected_by": NAME[e["by"]], "collected_from": e["from"], "method": e["method"]},
                                   sort_keys=True, separators=(",", ":"))
            registered = json.dumps({"location": e["loc"], "sha256": e["sha"]}, sort_keys=True, separators=(",", ":"))
            cu_rows.append([lit(e["id"]), "1", at(c, e["rel"], True), lit(by), lit("collected"), lit(collected)])
            cu_rows.append([lit(e["id"]), "2", at(c, e["rel"] + 1, True), lit(by), lit("registered"), lit(registered)])
    insert("evidence", ["id", "tenant_id", "case_id", "kind", "name", "description", "size", "location", "status", "sha256", "created_by", "created_at"], ev_rows)
    OUT.append("create temp table demo_custody (evidence_id uuid, seq int, at timestamptz, actor text, action text, detail text);\n")
    insert("demo_custody", ["evidence_id", "seq", "at", "actor", "action", "detail"], cu_rows)
    OUT.append("""do $$
declare r record; prev text := ''; last_ev uuid; det text; at_txt text; canon text; h text;
begin
  for r in select * from demo_custody order by evidence_id, seq loop
    if last_ev is distinct from r.evidence_id then prev := repeat('0', 64); last_ev := r.evidence_id; end if;
    at_txt := to_char(r.at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS') || '+00:00';
    det := replace(r.detail, '@T@', to_char((r.at - interval '30 minutes') at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS') || 'Z');
    canon := '{"action":' || to_json(r.action)::text || ',"actor":' || to_json(r.actor)::text || ',"at":"' || at_txt
             || '","detail":' || det || ',"evidence_id":"' || r.evidence_id::text || '"}';
    h := encode(sha256(convert_to(prev || canon, 'UTF8')), 'hex');
    insert into custody_log (tenant_id, evidence_id, at, actor, action, detail, prev_hash, hash)
    values (pg_temp.tid(), r.evidence_id, r.at, r.actor, r.action, det::jsonb, prev, h);
    prev := h;
  end loop;
end $$;
""")

    # PIRs
    OUT.append("-- Post-incident reviews\n")
    rows, act = [], []
    for c in cases:
        p = c["pir"]
        if not p:
            continue
        rows.append([lit(uid("case", c["key"])), T, lit(p["root"]), lit(p["factors"]), lit(p["well"]), lit(p["poor"]), lit(actor(c["owner_eff"])), at(c, p["rel"])])
        pir_ago = c["created_ago"] - p["rel"]
        for j, a in enumerate(c["pir_actions"]):
            due_ago = pir_ago - 30 * 1440 + j * 6 * 1440 + rng.randint(-5, 5) * 1440
            done = due_ago > 10 * 1440 or (due_ago > 0 and rng.random() < 0.5)
            done_ago = min(due_ago + rng.uniform(1, 8) * 1440, pir_ago - 60) if done else None
            act.append([lit(a["id"]), T, lit(uid("case", c["key"])), lit(a["title"]), lit(UID[a["owner"]]), ago_min(due_ago),
                        ago_min(done_ago) if done else "null", lit(actor(c["owner_eff"])), at(c, p["rel"])])
    insert("pirs", ["case_id", "tenant_id", "root_cause", "contributing_factors", "went_well", "went_poorly", "updated_by", "updated_at"], rows)
    insert("pir_actions", ["id", "tenant_id", "case_id", "title", "owner_id", "due_at", "done_at", "created_by", "created_at"], act)

    # Regulatory
    OUT.append("-- Regulatory clocks, materiality decisions, disclosures\n")
    rows, disc, mat = [], [], []
    for c in cases:
        for k in c["clocks"]:
            rows.append([lit(k["id"]), T, lit(uid("case", c["key"])), lit(k["regime"]), lit(k["name"]), raw(c, k["start"]), raw(c, k["due"]),
                         raw(c, k["warn"]), at(c, k["met"]) if k["met"] is not None else "null"])
        for d in c["disclosures"]:
            disc.append([lit(d["id"]), T, lit(uid("case", c["key"])), lit(d["type"]), lit(d["recipient"]), at(c, d["rel"]), lit(d["summary"]),
                         lit(d["clock"]), "'{}'::uuid[]", lit(actor(c["owner_eff"])), at(c, d["rel"])])
        for m in c["decisions"]:
            mat.append([lit(m["id"]), T, lit(uid("case", c["key"])), lit(m["material"]), lit(m["by"]), at(c, m["rel"]), lit(m["why"]),
                        lit(actor(LEAD)), at(c, m["rel"])])
    insert("regulatory_clocks", ["id", "tenant_id", "case_id", "regime", "name", "started_at", "due_at", "warn_at", "met_at"], rows)
    insert("materiality_decisions", ["id", "tenant_id", "case_id", "material", "decided_by", "decided_at", "rationale", "recorded_by", "recorded_at"], mat)
    insert("disclosures", ["id", "tenant_id", "case_id", "recipient_type", "recipient", "sent_at", "summary", "clock_id", "evidence_ids",
                           "recorded_by", "recorded_at"], disc)

    # Workflows and runs
    OUT.append("-- Workflows (updated in place when they already exist) and their run history\n")
    insert("workflows", ["id", "tenant_id", "name", "description", "enabled", "trigger", "steps", "created_by", "created_at", "updated_by", "updated_at"],
           [[lit(WF_ID[w["key"]]), T, lit(w["name"]), lit(w["description"]), lit(w["enabled"]), jb(w["trigger"]), jb(w["steps"]),
             lit(actor(LEAD)), ago_min(20 * 1440), lit(actor(LEAD)), ago_min(20 * 1440)] for w in WORKFLOWS],
           " on conflict (tenant_id, name) do update set description = excluded.description, enabled = excluded.enabled,"
           " trigger = excluded.trigger, steps = excluded.steps, updated_at = excluded.updated_at")
    runs, steps = [], []
    for c in cases:
        for r in c["runs"]:
            wf = f"(select id from workflows where tenant_id = {T} and name = {lit(r['w']['name'])})"
            fin = r["status"] in ("succeeded", "failed", "cancelled")
            runs.append([lit(r["id"]), T, wf, lit(r["w"]["name"]), lit(uid("case", c["key"])), lit(r["alert"]["id"]), lit(r["status"]), jb(r["ctx"]),
                         lit(SEED_TOKEN_ACTOR), at(c, r["start"]), at(c, r["end"]) if fin else "null"])
            for s in r["steps"]:
                steps.append([lit(s["id"]), T, lit(r["id"]), str(s["pos"]), lit(s["name"]), lit(s["action"]), lit(s["mode"]), lit(s["on_error"]),
                              jb(s["inputs"]), lit(s["status"]), jb(s["output"]) if s["output"] is not None else "null", lit(s["error"]),
                              lit(s["decided_by"]), at(c, s["decided_at"]) if s["decided_at"] else "null", lit(s["reason"]),
                              at(c, s["started"]) if s["started"] else "null", at(c, s["finished"]) if s["finished"] else "null"])
    insert("workflow_runs", ["id", "tenant_id", "workflow_id", "workflow_name", "case_id", "alert_id", "status", "context", "started_by", "started_at", "finished_at"], runs)
    insert("workflow_steps", ["id", "tenant_id", "run_id", "position", "name", "action", "mode", "on_error", "inputs", "status", "output", "error",
                              "decided_by", "decided_at", "decision_reason", "started_at", "finished_at"], steps)

    # Triage queue
    OUT.append("-- Triage queue: nine waiting alerts and four dismissed ones\n")
    rows = []
    for a in QUEUE:
        base = [lit(a["id"]), T, "null", lit(a["source"]), lit(a["ext"]), lit(a["group"]), lit(a["title"]), jb(a["payload"]), ago_min(a["rel_ago"]),
                lit(a["status"]), lit(a["template"])]
        if a["status"] == "dismissed":
            base += [lit(a["reason"]), lit(actor(a["by"])), ago_min(a["rel_ago"] - 20)]
        else:
            base += ["null", "null", "null"]
        rows.append(base)
    insert("alerts", ["id", "tenant_id", "case_id", "source", "external_id", "group_key", "title", "payload", "received_at", "status", "template",
                      "decision_reason", "decided_by", "decided_at"], rows)
    OUT.append("commit;\n")


RESET = """-- Removes the demo cases and everything attached to them. Users, workflow definitions and
-- observables that other cases use are kept. Run it before loading the demo data again.
-- Usage: psql -v tenant=detect-respond -f demo/out/reset.sql   (demo/load.sh --reset does this)
\\set ON_ERROR_STOP on
begin;
create temp table ctx as select id from tenants where slug = :'tenant';
do $$ begin perform set_config('app.tenant_id', (select id::text from ctx), true);
  perform set_config('app.purging', 'on', true); end $$;

create temp table demo_cases as
select id from cases where tenant_id = (select id from ctx) and 'demo' = any(tags)
union
select case_id from alerts where tenant_id = (select id from ctx) and case_id is not null and external_id like 'demo-live-%';
create temp table demo_obs as select distinct observable_id as id from case_observables where case_id in (select id from demo_cases);
create temp table demo_assets as select distinct asset_id as id from case_assets where case_id in (select id from demo_cases);

delete from workflow_steps where run_id in (select id from workflow_runs where case_id in (select id from demo_cases));
delete from workflow_runs where case_id in (select id from demo_cases);
delete from disclosures where case_id in (select id from demo_cases);
delete from regulatory_clocks where case_id in (select id from demo_cases);
delete from materiality_decisions where case_id in (select id from demo_cases);
delete from timeline_events where case_id in (select id from demo_cases);
delete from comments where case_id in (select id from demo_cases);
delete from tasks where case_id in (select id from demo_cases);
delete from pir_actions where case_id in (select id from demo_cases);
delete from pirs where case_id in (select id from demo_cases);
delete from custody_log where evidence_id in (select id from evidence where case_id in (select id from demo_cases));
delete from evidence where case_id in (select id from demo_cases);
delete from note_revisions where note_id in (select id from notes where case_id in (select id from demo_cases));
delete from notes where case_id in (select id from demo_cases);
delete from notifications where case_id in (select id from demo_cases);
delete from case_assets where case_id in (select id from demo_cases);
delete from case_observables where case_id in (select id from demo_cases);
delete from alerts where case_id in (select id from demo_cases) or (tenant_id = (select id from ctx) and external_id like 'demo-%');
delete from cases where id in (select id from demo_cases);
delete from observables o where o.id in (select id from demo_obs) and not exists (select 1 from case_observables c where c.observable_id = o.id);
delete from assets a where a.id in (select id from demo_assets) and not exists (select 1 from case_assets c where c.asset_id = a.id);

select 'removed demo cases: ' || count(*) from demo_cases;
commit;
"""

TOKEN = """-- Creates a short-lived API token for replaying live demo alerts (scopes alerts:write and cases:read).
-- demo/load.sh generates the secret and runs this; only its hash is stored.
\\set ON_ERROR_STOP on
begin;
create temp table ctx as select id from tenants where slug = :'tenant';
do $$ begin perform set_config('app.tenant_id', (select id::text from ctx), true); end $$;
insert into users (subject, username, display_name) values ('demo-replay', 'demo-replay', 'Demo replay') on conflict (subject) do nothing;
insert into api_tokens (tenant_id, name, prefix, token_hash, scopes, created_by, expires_at)
select t.id, 'demo replay ' || to_char(now(), 'YYYY-MM-DD HH24:MI'), left(:'token', 8), encode(sha256(convert_to(:'token', 'UTF8')), 'hex'),
       '{alerts:write,cases:read}', (select id from users where subject = 'demo-replay'), now() + interval '7 days'
from tenants t where t.slug = :'tenant';
commit;
"""


def write_csv(cases: list[dict]) -> None:
    with open(OUTDIR / "cases.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["seq", "title", "state", "severity", "priority", "category", "owner", "resolution", "source", "opened_days_ago", "techniques", "tags"])
        for c in sorted(cases, key=lambda x: x["n"]):
            w.writerow([c["n"], c["title"], c["state"], c["severity"], c["priority"], c["template"], NAME.get(c["owner"], "unassigned") if c["owner"] else "unassigned",
                        c["resolution"] or "", c["source"], round(c["created_ago"] / 1440, 1), " ".join(c["techniques"]), " ".join(c["tags"])])


def main() -> None:
    counter: dict[str, int] = {}
    cases: list[dict] = []
    for fam, sub, kind, opts in PLAN:
        counter[fam] = counter.get(fam, 0) + 1
        case = build(fam, counter[fam], sub, kind, opts)
        BYKEY[case["key"]] = case
        cases.append(case)
    for c in cases:
        fill_content(c)
    for c in cases:
        build_runs(c)
        finalize_runs(c)
    for i, c in enumerate(sorted(cases, key=lambda x: (-x["created_ago"], x["key"])), 1):
        c["n"] = i
        NUM[c["key"]] = i
    build_queue(cases)
    emit(cases)
    OUTDIR.mkdir(exist_ok=True)
    (OUTDIR / "seed.sql").write_text("\n".join(OUT))
    (OUTDIR / "reset.sql").write_text(RESET)
    (OUTDIR / "token.sql").write_text(TOKEN)
    write_csv(cases)
    alerts_dir = OUTDIR / "alerts"
    alerts_dir.mkdir(exist_ok=True)
    for old in alerts_dir.glob("*.json"):
        old.unlink()
    for name, body in live_alerts().items():
        (alerts_dir / f"{name}.json").write_text(json.dumps(body, indent=2) + "\n")
    states: dict[str, int] = {}
    for c in cases:
        states[c["state"]] = states.get(c["state"], 0) + 1
    print(f"{len(cases)} cases, {sum(len(c['alerts']) for c in cases)} alerts, {len(QUEUE)} queued, "
          f"{sum(len(c['runs']) for c in cases)} runs, {sum(len(c['notes']) for c in cases)} notes, {sum(len(c['tasks']) for c in cases)} tasks")
    print(dict(sorted(states.items(), key=lambda kv: STATES.index(kv[0]))))


if __name__ == "__main__":
    main()

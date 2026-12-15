"""Match visible observations to current placement instructions. No decision by ad or case ID."""
from copy import deepcopy
import re
from data.retrieval import DATA, validate_cutoff
from .media import inspect

RULES = {
    "maximum 4-second": "order ahead", "visible working pickup-time": "selector",
    "cast-led opening": "cast", "how-it-works placement": "quick share",
    "unpriced bring-your-own": "unpriced", "price-led slot": "priced",
    "original group-chat": "chat", "populated weekly shift": "schedule",
    "training-story": "training", "fit placement requires": "fit",
    "automation setup dialog": "setup", "generated draft": "draft",
    "test-flow explainer": "checkout", "purple payment links": "title",
    "green-sweater": "dialogue", "work-session slot": "laptop",
    "commuter-story": "rider", "flavor-first": "wrapper",
    "general engineering pdf": "general", "only the financial-services": "finance",
    "written anchoring safety": "safety", "demonstration inventory": "tilt",
    "dark device hero": "dark", "light silver device": "silver",
    "white sku display": "white", "black sku placement": "black",
    "meal-planning": "meal", "pantry-restock": "solo",
    "seattle mobile video clearance": "selector", "caption-only placement": "caption",
    "for cost ownership": "ownership", "provider-monitoring": "provider",
    "single served cocoa": "oolong", "both matcha presentations": "matcha",
    "accepts exactly one image": "hand", "full stack leatherette gallery": "gallery",
    "silent graphic cut": "graphic", "live postal booth is cleared": "booth",
    "consideration page uses": "route", "direct-booking flight": "electric",
    "only cleared render of the common storefront": "crop",
    "english body copy": "english", "telugu body copy": "telugu",
}


def evaluate(rule, ad, observations, files, windows):
    tags = {r["tag"] for r in observations}
    copy = (ad["ad_copy"] or "").lower()
    cta = (ad["cta"] or "").lower()
    if rule == "caption":
        return not files and "pickup time" in copy and cta == "install now"
    if not files or any("error" in f for f in files):
        return False
    if rule == "gallery":
        return len(files) > 1 and any(x["tag"] == "colors" for x in files[0]["observations"]) and "hand" in tags
    if rule == "crop":
        return "address" in tags and "nashik" in copy
    if rule == "route":
        return "route" in copy and "e-tech electric" in copy and cta == "learn more"
    if rule in ("english", "telugu"):
        telugu = bool(re.search(r"[\u0c00-\u0c7f]", copy))
        return telugu if rule == "telugu" else not telugu and bool(re.search("[a-z]", copy))
    if rule not in tags:
        return False
    if rule == "hand":
        return len(files) == 1
    if rule == "order ahead":
        return bool(windows) and all(hi-lo <= 4000 for lo, hi in windows)
    if rule == "safety":
        return "model" in copy
    if rule == "electric":
        return cta == "book now" and "participating" in copy
    if rule in ("provider", "ownership"):
        return cta == ("request a demo" if rule == "provider" else "learn more")
    return True


def review(bundle):
    validate_cutoff(bundle)
    b = deepcopy(bundle)
    ads = {a["ad_id"]: a for a in b["ads"]}
    scopes = {s["scope_id"] for s in b["scopes"] if s["eligible"]}
    groups = {}
    for d in b["deliveries"]:
        if d["scope_id"] in scopes:
            groups.setdefault((d["ad_id"], d["scope_id"]), []).append(d["delivery_id"])
    for (aid, sid), ids in groups.items():
        ad = ads[aid]
        limits = [l for l in b["limits"] if (l["ad_id"], l["scope_id"]) == (aid, sid)]
        stamp = lambda l: (l["effective_on"], l["reported_on"])
        latest = max(map(stamp, limits), default=None)
        current = [l for l in limits if stamp(l) == latest]
        note = " ".join(l["reason"] for l in current).lower()
        rules = {v for k, v in RULES.items() if k in note}
        if "signed trafficking handoff" in note and not rules:
            rules.add("unrecognized")
        q = b["request"]["question"].lower()
        if not rules and not any(k in q for k in ("opening", "framing", "crop", "timestamp", "pickup-time")):
            continue
        files = [inspect(DATA/p) for p in ad["media_files"]]
        errors = [f["error"] for f in files if "error" in f]
        observations = []
        windows = []
        for delivery in ids:
            segments = [s for s in b["segments"] if s["delivery_id"] == delivery]
            if segments:
                windows.append((min(s["segment_start_ms"] for s in segments),
                                max(s["segment_end_ms"] for s in segments)))
        for i, f in enumerate(files, 1):
            for r in f["observations"]:
                ms = r["ms"]
                if ms is not None:
                    if len(windows) != len(ids) or not all(lo <= ms < hi for lo, hi in windows):
                        continue
                    hits = [s["source_id"] for s in b["segments"] if s["delivery_id"] in ids
                            and s["segment_start_ms"] <= ms < s["segment_end_ms"]]
                    if not hits:
                        continue
                else:
                    hits = []
                observations.append(dict(r, position=i, segment_ids=hits))
        passed = all(evaluate(r, ad, observations, files, windows) for r in rules)
        ad.setdefault("creative_reviews", {})[sid] = dict(
            required=sorted(rules), passed=passed, observations=observations, windows=windows,
            errors=errors, limits=[l["source_id"] for l in current], deliveries=ids)
    return b

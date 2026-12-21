"""Recompute a private development queue from Sales Catalog and settled sales."""
import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import time

if __package__:
    from .trials import ORIGINS, required
else:
    from trials import ORIGINS, required

JST = timezone(timedelta(hours=9))
WINDOW = timedelta(days=21)
METRICS = ("views", "orders", "gross", "reversed", "cost", "repeat", "lost", "pending")
# Order of discretionary actions. Never order rights, support obligations or releases.
PRIORITY = ("REPAIR", "REINVEST", "VALIDATE", "REVIEW_COST", "TEST_OFFER", "REVIEW_PAUSE")


def identifier(text):
    required(text)
    if text != text.strip() or len(text.splitlines()) != 1:
        raise ValueError("invalid reference")
    return text


def day(text):
    required(text)
    value = date.fromisoformat(text)
    if value.isoformat() != text:
        raise ValueError("expected YYYY-MM-DD")
    return value


def fingerprint(product):
    data = json.dumps(product, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def repo_key(name):
    required(name)
    if name.strip() != name or name.count("/") != 1 or not all(name.split("/")):
        raise ValueError("expected owner/repository")
    return name.casefold()


def roster(catalog, order):
    if not isinstance(order, list) or not order or not isinstance(catalog, list) or not catalog:
        raise ValueError("expected nonempty repository and product lists")
    repos = {repo_key(name): name for name in order}
    if len(repos) != len(order):
        raise ValueError("duplicate repository")
    products = {}
    for p in catalog:
        key = p["id"]
        required(key, p["status"], p["currency"], p["type"])
        if key in products or repo_key(p["canonical_repo"]) not in repos:
            raise ValueError("duplicate product or repository missing from roster")
        products[key] = p
    return repos, products


def prepare(catalog, order):
    """A draft has no inferred launch date, authority, threshold or sales."""
    _, products = roster(catalog, order)
    return dict(origin="LIVE", order=order, movable=[], channel=None, min_views=None,
                offers={key: dict(catalog=fingerprint(p), trial=None, channel=None, start=None, reports=[])
                        for key, p in products.items() if p["status"] == "for_sale"})


def totals(reports, start, end):
    """Cover [start, end) exactly once with daily rows or contiguous provider exports."""
    cursor = start
    result = dict.fromkeys(METRICS, 0)
    for row in sorted(reports, key=lambda r: day(r["from"])):
        first, after = day(row["from"]), day(row["until"])
        if after <= first:
            raise ValueError("empty or reversed report")
        if after <= start or first >= end:
            continue
        if first != cursor or after > end or row.get("complete") is not True:
            return None
        for key in METRICS:
            value = row.get(key)
            if value is None:
                return None
            if type(value) is not int or value < 0:
                raise ValueError("expected nonnegative integer metric")
            if key == "pending":  # Open cases at the end of this period, not a flow.
                result[key] = value
            else:
                result[key] += value
        if row["repeat"] > row["orders"] or bool(row["gross"]) != bool(row["orders"]):
            raise ValueError("inconsistent completed sales")
        cursor = after
    return result if cursor == end else None


def classify(m, threshold):
    if m["reversed"] or m["lost"]:
        return "REPAIR"
    if m["pending"]:
        return "FOLLOW_UP"
    if m["orders"]:
        if m["gross"] <= m["cost"]:
            return "REVIEW_COST"
        return "REINVEST" if m["repeat"] else "VALIDATE"
    return "TEST_OFFER" if m["views"] >= threshold else "TEST_CHANNEL"


def assess(product, offer, end, threshold):
    if product["status"] != "for_sale":
        return dict(action="OUT_OF_SCOPE", status=product["status"])
    if not offer or not offer.get("trial") or not offer.get("start"):
        return dict(action="UNKNOWN", reason="launch")
    if offer.get("catalog") != fingerprint(product):
        return dict(action="CONFLICT", reason="catalog_changed")
    start = day(offer["start"])
    if end < start + WINDOW:
        return dict(action="OBSERVE", due=(start + WINDOW).isoformat())
    m = totals(offer["reports"], end - WINDOW, end)
    if m is None:
        return dict(action="UNKNOWN", reason="coverage")
    action = classify(m, threshold)
    # Only a separate, evidenced, comparable failed trial can trigger a pause review.
    prior = offer.get("prior")
    if action == "TEST_OFFER" and prior:
        required(prior["change"], prior["trial"])
        previous_start, previous_end = day(prior["start"]), day(prior["until"])
        if (previous_end > start or previous_start + WINDOW != previous_end
                or any(day(r["from"]) < previous_start or day(r["until"]) > previous_end
                       for r in prior["reports"])
                or type(prior["min_views"]) is not int
                or prior["channel"] != offer["channel"] or prior["min_views"] != threshold
                or prior["product"] != product["id"] or prior["currency"] != product["currency"]):
            return dict(action="CONFLICT", reason="incomparable_retest")
        previous = totals(prior["reports"], previous_end - WINDOW, previous_end)
        if (previous_end == start and end == start + WINDOW and previous
                and classify(previous, threshold) == "TEST_OFFER"):
            action = "REVIEW_PAUSE"
    return dict(action=action, net=m["gross"] - m["reversed"] - m["cost"], **m)


def validate_offers(plan, products):
    offers = plan["offers"]
    if not isinstance(offers, dict) or offers.keys() - products.keys():
        raise ValueError("unexpected offer")
    trials, sources = set(), set()
    for offer in offers.values():
        if offer.keys() - {"trial", "start", "reports", "prior", "catalog", "channel"}:
            raise ValueError("unexpected offer field")
        if not any(offer.get(k) for k in ("trial", "start", "reports", "prior")):
            continue
        identifier(plan["channel"])
        day(offer["start"])
        if type(plan["min_views"]) is not int or plan["min_views"] <= 0:
            raise ValueError("freeze a positive exposure threshold")
        if offer["channel"] != plan["channel"]:
            raise ValueError("one channel per comparison")
        attempts = [offer]
        if "prior" in offer:
            prior = offer["prior"]
            if prior.keys() != {"trial", "product", "channel", "currency", "min_views",
                                "start", "until", "reports", "change"}:
                raise ValueError("invalid prior fields")
            attempts.append(prior)
        for attempt in attempts:
            trial = identifier(attempt["trial"])
            if trial in trials or not isinstance(attempt["reports"], list):
                raise ValueError("duplicate trial or invalid reports")
            trials.add(trial)
            for report in attempt["reports"]:
                if report.keys() - {"source", "trial", "from", "until", "complete", *METRICS}:
                    raise ValueError("unexpected report field")
                source = identifier(report["source"])
                if source in sources or report["trial"] != trial:
                    raise ValueError("reused source or misattributed report")
                sources.add(source)


def rank(row):
    # Keep current order on exact ties. Never reward high turnover after reversals.
    action = row["action"]
    return (PRIORITY.index(action), -row["net"] if action in ("REINVEST", "VALIDATE") else 0)


def review(catalog, plan, end):
    """end is the first excluded JST date. Always replay from the original queue."""
    if plan.keys() != {"order", "movable", "channel", "origin", "min_views", "offers"}:
        raise ValueError("unexpected plan fields")
    order, movable = plan["order"], plan["movable"]
    repos, products = roster(catalog, order)
    if (plan["origin"] not in ORIGINS or not isinstance(movable, list)
            or len(set(movable)) != len(movable) or not set(movable) <= set(order)):
        raise ValueError("invalid origin or discretionary scope")
    validate_offers(plan, products)
    rows, mapped, hold = [], set(), set()
    candidates = defaultdict(list)
    for key, product in products.items():
        repo = repos[repo_key(product["canonical_repo"])]
        mapped.add(repo)
        offer = plan["offers"].get(key)
        result = assess(product, offer, end, plan["min_views"])
        row = dict(product=key, repo=repo, trial=offer.get("trial") if offer else None, **result)
        rows.append(row)
        if row["action"] in ("FOLLOW_UP", "CONFLICT") or row.get("pending"):
            hold.add(repo)
        if repo in movable and row["action"] in PRIORITY:
            candidates[repo].append(row)

    # One slot per repository. Never sum products, mix currencies or compare
    # different delivery models. Missing data never supplies a zero sales figure.
    groups, leads, mixed = defaultdict(list), {}, []
    incomplete = {row["repo"] for row in rows
                  if row["action"] in ("UNKNOWN", "OBSERVE", "TEST_CHANNEL")}
    for i, repo in enumerate(order):
        items = candidates.get(repo, [])
        if not items:
            continue
        cohorts = {(products[x["product"]]["type"], products[x["product"]]["currency"])
                   for x in items}
        if len(cohorts) > 1:
            mixed.append(repo)
            continue
        if repo not in incomplete and repo not in hold:
            groups[cohorts.pop()].append(i)
        lead = min(items, key=rank)
        if repo not in hold or lead["action"] == "REPAIR":
            leads[repo] = lead

    proposed = order.copy()
    for indices in groups.values():
        ranked = sorted((order[i] for i in indices), key=lambda repo: rank(leads[repo]))
        for i, repo in zip(indices, ranked):
            proposed[i] = repo
    return dict(origin=plan["origin"], channel=plan["channel"], min_views=plan["min_views"],
                since=(end - WINDOW).isoformat(), until=end.isoformat(), products=rows,
                unmapped=[r for r in order if r not in mapped], mixed=mixed,
                held=[r for r in order if r in hold or r in incomplete],
                proposed=proposed, next_work=[leads[r] for r in proposed if r in leads],
                changed=[dict(slot=i, old=a, new=b)
                         for i, (a, b) in enumerate(zip(order, proposed), 1) if a != b])


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


INPUT_ERRORS = (KeyError, ValueError, TypeError, AttributeError, OverflowError, OSError)


def today():
    return datetime.now(JST).date()


def updates(catalog_path, plan_path):
    """Optional foreground mode. Re-read at each poll, including JST day changes."""
    previous = None
    while True:
        try:
            plan = load(plan_path)
            if plan["origin"] != "LIVE":
                raise ValueError("live inputs only")
            current = review(load(catalog_path), plan, today())
        except INPUT_ERRORS:
            # Retract the last suggestion even during a partial file write.
            current = {"error": "INVALID_INPUT", "proposed": None}
        if current != previous:
            yield current
            previous = current
        time.sleep(60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("input", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--watch", action="store_true", help="emit changes as private JSON lines")
    mode.add_argument("--prepare", action="store_true", help="input is an ordered JSON list of repos")
    mode.add_argument("--as-of", type=day, help="first excluded day, default today JST")
    args = parser.parse_args()
    if args.watch:
        for update in updates(args.catalog, args.input):
            print(json.dumps(update, ensure_ascii=False), flush=True)
        return
    try:
        catalog, data = load(args.catalog), load(args.input)
        if args.prepare:
            result = prepare(catalog, data)
        else:
            current_day = today()
            if args.as_of and args.as_of > current_day and data["origin"] == "LIVE":
                raise ValueError("cannot use future evidence")
            result = review(catalog, data, args.as_of or current_day)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except INPUT_ERRORS as exc:
        parser.error(f"invalid sales review input ({type(exc).__name__})")


if __name__ == "__main__":
    main()

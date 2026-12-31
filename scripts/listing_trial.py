"""Compare two consecutive marketplace listings offline. No adoption decisions."""
import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

if __package__:
    from .skill_grade import SHA, SLUG, parse, require
else:
    from skill_grade import SHA, SLUG, parse, require

JST = timezone(timedelta(hours=9))
IDENTITY = ("product", "channel", "trial", "price_jpy")
ARM = {"variant", "creative", "start", "end"}
COUNTS = {"impressions", "views", "inquiries", "orders"}
RATES = {
    "views_per_impression": ("views", "impressions"),
    "inquiries_per_view": ("inquiries", "views"),
    "inquiries_per_impression": ("inquiries", "impressions"),
    "orders_per_view": ("orders", "views"),
    "orders_per_impression": ("orders", "impressions"),
}
# Reporting floors only. Consecutive weeks are not randomized observations.
MINIMUM = {"impressions": 100, "views": 20}


def _integer(value):
    return type(value) is int and 0 <= value < 2**53


def _day(value):
    require(isinstance(value, str), "expected a date")
    try:
        day = date.fromisoformat(value)
    except ValueError:
        raise ValueError("invalid date") from None
    require(day.isoformat() == value, "expected YYYY-MM-DD")
    return day


def _match(plan, counts):
    for data, schema in ((plan, "listing-plan/v1"), (counts, "listing-counts/v1")):
        require(isinstance(data, dict) and data.keys() == {*IDENTITY, "schema", "arms"}
                and data["schema"] == schema, "unexpected listing format")
        require(_integer(data["price_jpy"]) and data["price_jpy"] > 0, "invalid JPY price")
        require(isinstance(data["arms"], list) and len(data["arms"]) == 2, "expected two arms")
    for key in ("product", "channel", "trial"):
        require(isinstance(plan[key], str) and SLUG.fullmatch(plan[key]), "invalid listing ID")
    require(all(plan[k] == counts[k] for k in IDENTITY), "different listing or price")

    for spec, row in zip(plan["arms"], counts["arms"]):
        require(isinstance(spec, dict) and spec.keys() == ARM
                and isinstance(spec["creative"], str) and SHA.fullmatch(spec["creative"]),
                "invalid creative")
        require(isinstance(row, dict) and ARM | {"verified"} <= row.keys() <= ARM | COUNTS | {"verified"}
                and type(row["verified"]) is bool, "invalid observation")
        require(all(spec[k] == row[k] for k in ARM), "different arm, creative or period")
    a, b = plan["arms"]
    require(a["variant"] == "A" and b["variant"] in ("B", "C")
            and a["creative"] != b["creative"], "expected distinct A and B or C")
    first, switch, last = _day(a["start"]), _day(a["end"]), _day(b["end"])
    require(a["end"] == b["start"] and switch - first == last - switch
            and (switch - first).days in (7, 14, 21), "unmatched listing periods")
    return last


def report(plan, counts, *, today=None):
    last = _match(plan, counts)
    today = today if today is not None else datetime.now(JST).date()
    reasons = []
    arms = []
    for row in counts["arms"]:
        arm = row["variant"]
        closed = today >= _day(row["end"])
        if not closed:
            reasons.append(f"{arm}:period_open")
        if not row["verified"]:
            reasons.append(f"{arm}:unverified")
        for key in sorted(COUNTS):
            value = row.get(key)
            if value is None:
                reasons.append(f"{arm}:unknown_{key}")
            elif not _integer(value):
                raise ValueError(f"invalid {key}")
            elif key in MINIMUM and value < MINIMUM[key]:
                reasons.append(f"{arm}:low_{key}")

        rates = {}
        for name, (numerator, denominator) in RATES.items():
            n, d = row.get(numerator), row.get(denominator)
            require(n is None or d is None or n <= d, f"{numerator} exceeds {denominator}")
            usable = row["verified"] and closed and n is not None and d
            rates[name] = n / d if usable else None
        arms.append(dict(row, rates=rates))

    a, b = arms
    delta = {k: None if reasons else 100 * (b["rates"][k] - a["rates"][k]) for k in RATES}
    return {**{k: plan[k] for k in IDENTITY}, "as_of_jst": today.isoformat(),
            "end_exclusive_jst": last.isoformat(), "arms": arms, "delta_pp": delta,
            "status": "HOLD" if reasons else "OBSERVATION_ONLY", "reasons": reasons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("counts", type=Path)
    args = parser.parse_args()
    try:
        result = report(parse(args.plan.read_bytes()), parse(args.counts.read_bytes()))
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

"""Read an offline funnel snapshot and optional reconciled receipts. Never select a winner."""
import argparse
import csv
import json
import math
import re
import sqlite3
import time
from contextlib import closing
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

JST = timezone(timedelta(hours=9))
TOKEN = re.compile(r"([ab])\.([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})")


def _midnight(day):
    parsed = date.fromisoformat(day)
    if parsed.isoformat() != day:
        raise ValueError("expected YYYY-MM-DD")
    return int(datetime.combine(parsed, datetime.min.time(), JST).timestamp())


def _wilson(k, n):
    p = k / n
    z = 1.959963984540054
    center = p + z*z / (2*n)
    width = z * math.sqrt((p*(1-p) + z*z / (4*n)) / n)
    return (center - width) / (1 + z*z / n), (center + width) / (1 + z*z / n)


def _metric(groups, converted):
    """Newcombe's difference of independent proportions, using Wilson score limits."""
    result = {}
    for arm, devices in groups.items():
        k = len(devices & converted)
        result[arm] = dict(count=k, rate=k / len(devices))
    a, b = result["a"]["rate"], result["b"]["rate"]
    al, ah = _wilson(result["a"]["count"], len(groups["a"]))
    bl, bh = _wilson(result["b"]["count"], len(groups["b"]))
    result.update(delta_pp=100*(b-a), ci95_pp=[
        100*(b-a - math.hypot(b-bl, ah-a)), 100*(b-a + math.hypot(bh-b, a-al))])
    return result


def _receipts(path, views, lo, hi):
    received = set()
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        rows = csv.reader(file, strict=True)
        if next(rows, None) != ["reference", "received_at"]:
            raise ValueError("receipt header required")
        for row in rows:
            if len(row) != 2 or not re.fullmatch("[0-9]{1,12}", row[1]):
                raise ValueError("invalid receipt")
            reference, stamp = row[0], int(row[1])
            if reference not in views or not lo <= stamp < hi or stamp < views[reference][1]:
                raise ValueError("receipt outside cohort")
            if views[reference][1] >= lo:
                received.add(views[reference][0])
    return received


def report(db, *, start, end, product="axis", path="/sales-catalog/products/axis/sales.html",
           experiment="axis-m1", receipts=None, verified=False):
    """One assigned device per arm. Only a reference from a view can link an inquiry."""
    lo, hi = _midnight(start), _midnight(end)
    if (lo >= hi or not re.fullmatch("[a-z][a-z0-9-]{0,31}", experiment)
            or not re.fullmatch("[a-zA-Z0-9_-]{1,80}", product)
            or not re.fullmatch(r"/[a-zA-Z0-9_./-]{0,499}", path) or type(verified) is not bool):
        raise ValueError("invalid trial scope")
    reasons = set()
    if not verified:
        reasons.add("unverified")
    if hi > time.time():
        reasons.add("open_window")

    # The collector records whole seconds. Resolve tied arrivals with the view first.
    query = """
        SELECT e.event_id, e.event, e.received_at, e.device_hash, e.session_id
        FROM events e LEFT JOIN exclusions x ON x.device_hash = e.device_hash
        WHERE x.device_hash IS NULL AND e.product = ? AND e.path = ?
          AND (e.received_at >= ? OR e.event = 'lp_view') AND e.received_at < ?
          AND e.event IN ('lp_view', 'consult_click') AND instr(e.event_id, ?) = 1
        ORDER BY e.received_at, e.event = 'consult_click'
    """
    prefix = experiment + "."
    groups = {"a": set(), "b": set()}
    views, sessions, clicked, tokens = {}, {}, set(), set()
    prior = set()
    uri = Path(db).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        for event_id, event, stamp, device, session in conn.execute(query, (product, path, lo, hi, prefix)):
            match = TOKEN.fullmatch(event_id[len(prefix):]) if isinstance(event_id, str) else None
            if (not match or type(stamp) is not int or not isinstance(device, str)
                    or not device.strip() or not isinstance(session, str) or not session.strip()):
                reasons.add("invalid_event")
                continue
            arm, token = match.groups()
            if token in tokens:
                reasons.add("reused_token")
            tokens.add(token)
            assignment = (device, arm)
            if event == "lp_view":
                views[prefix + token] = (device, stamp)
                # A tab opened before midnight can still refer to that old page.
                # Require an exact prior match before ignoring a carried click.
                if stamp < lo:
                    prior.add((session, device, arm))
                    continue
                groups[arm].add(device)
                if sessions.setdefault(session, assignment) != assignment:
                    reasons.add("mixed_session")
            elif sessions.get(session) == assignment:
                clicked.add(device)
            elif (session, device, arm) not in prior:
                reasons.add("unmatched_click")

    if groups["a"] & groups["b"]:
        reasons.add("mixed_assignment")
    if not all(groups.values()):
        reasons.add("empty_arm")
    # Screen severe departures from the planned 50:50 split (~0.1% two-sided).
    a, b = len(groups["a"]), len(groups["b"])
    if abs(b-a) > 3.29 * math.sqrt(a+b):
        reasons.add("allocation_imbalance")
    click = None if reasons else _metric(groups, clicked)
    inquiry = None
    if receipts is None:
        reasons.add("missing_receipts")
    elif not reasons:
        inquiry = _metric(groups, _receipts(receipts, views, lo, hi))
        if inquiry["ci95_pp"][0] <= 0 <= inquiry["ci95_pp"][1]:
            reasons.add("inconclusive")
    return dict(status="HOLD" if reasons else "DESCRIPTIVE", reasons=sorted(reasons),
                start=start, end=end, experiment=experiment, product=product, path=path,
                devices=dict(a=a, b=b), click=click, inquiry=inquiry)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("db", help="private SQLite backup")
    parser.add_argument("--start", required=True, help="YYYY-MM-DD JST, inclusive")
    parser.add_argument("--end", required=True, help="YYYY-MM-DD JST, exclusive")
    parser.add_argument("--product", default="axis")
    parser.add_argument("--path", default="/sales-catalog/products/axis/sales.html")
    parser.add_argument("--experiment", default="axis-m1")
    parser.add_argument("--receipts", help="private reference,received_at CSV for this cohort")
    parser.add_argument("--verified", action="store_true",
                        help="attest complete frozen cohort, exclusions and any supplied receipt audit")
    try:
        print(json.dumps(report(**vars(parser.parse_args())), sort_keys=True))
    except (ValueError, OSError, csv.Error, sqlite3.Error, OverflowError):
        parser.error("invalid trial scope, snapshot or receipt mapping")


if __name__ == "__main__":
    main()

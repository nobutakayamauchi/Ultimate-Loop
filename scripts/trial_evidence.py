"""Screen one declared family of trial IDs using Holm's method. No promotions."""
import argparse
from decimal import Decimal
import json
from pathlib import Path

if __package__:
    from .trials import ORIGINS, STATES, required
else:
    from trials import ORIGINS, STATES, required


UNMEASURED = {"PLANNED", "UNRESOLVED", "FAILED", "BLOCKED", "NOT_RUN",
              "NOT_APPLICABLE", "UNKNOWN", "CONFLICT"}


def index_rows(records, expected=None):
    """Index unique IDs. Supply a roster to reject undeclared rows immediately."""
    indexed = {}
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("expected a JSON object per record")
        key = row.get("id")
        required(key)
        if key in indexed or (expected is not None and key not in expected):
            raise ValueError(f"unexpected or duplicate ID: {key}")
        # A streaming reader may reuse the same dictionary for the next row.
        indexed[key] = dict(row)
    return indexed


def _probability(value):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not 0 <= value <= 1):
        raise ValueError("expected a finite probability between 0 and 1")
    return Decimal(str(value))


def assess(ids, trials, evidence, alpha=0.05):
    """Join an independent roster, Ledger.rows() or equivalent, and raw p-values.

    The caller supplies valid tests of the declared alternatives. One result per
    manifest ID, in manifest order. Unavailable tests count as 1 for adjustment
    only. A SIGNAL is a screening result even for a retrospective trial.
    """
    if not 0 < _probability(alpha) < 1:
        raise ValueError("alpha must be strictly between 0 and 1")
    if not isinstance(ids, (list, tuple)) or not ids:
        raise ValueError("expected a nonempty list of IDs")
    required(*ids)
    expected = set(ids)
    if len(expected) != len(ids) or any("\n" in i or "\r" in i for i in ids):
        raise ValueError("duplicate or multiline ID")
    ledger = index_rows(trials, expected)
    tests = index_rows(evidence, expected)
    rows = []
    for key in ids:
        trial = ledger.get(key, {})
        status, origin = trial.get("status"), trial.get("origin")
        if trial:
            required(status)
            if status not in (*STATES, "PLANNED", "UNRESOLVED"):
                raise ValueError(f"invalid status: {key}")
            if origin not in ORIGINS:
                raise ValueError(f"invalid origin: {key}")
        test = tests.get(key)
        if test is not None:
            if "p" not in test:
                raise ValueError(f"missing p field: {key}")
            if test["p"] is None:
                required(test.get("reason"))
            else:
                _probability(test["p"])

        row = dict(id=key, status=status, origin=origin, p=None, p_holm=None,
                   signal="UNAVAILABLE", reason=None, family_size=len(ids), alpha=alpha)
        if not trial:
            row["reason"] = "missing trial"
        elif status in UNMEASURED:
            row["reason"] = "unmeasured status: " + status
        elif test is None:
            row["reason"] = "missing test"
        elif test["p"] is None:
            row["reason"] = test["reason"]
        else:
            row["p"] = test["p"]
        rows.append(row)

    # Unavailable tests would sort last. Keep them in m, never impute observed p.
    measured = [row for row in rows if row["p"] is not None]
    running = Decimal(0)
    for rank, row in enumerate(sorted(measured, key=lambda r: r["p"])):
        scaled = (len(ids) - rank) * _probability(row["p"])
        running = max(running, min(Decimal(1), scaled))
        row["p_holm"] = float(running)
        row["signal"] = "SIGNAL" if running <= _probability(alpha) else "INSUFFICIENT"
    return rows


def _unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def _records(path):
    with path.open(encoding="utf-8") as source:
        for line in source:
            yield json.loads(line, object_pairs_hook=_unique_fields)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="independent list, one ID per line")
    parser.add_argument("ledger", type=Path, help="trials.py export (JSON Lines)")
    parser.add_argument("tests", type=Path, help="raw p-values by ID (JSON Lines)")
    parser.add_argument("--alpha", type=float, default=0.05)
    args = parser.parse_args()
    try:
        ids = args.manifest.read_text(encoding="utf-8").splitlines()
        rows = assess(ids, _records(args.ledger), _records(args.tests), args.alpha)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    for row in rows:
        print(json.dumps(row, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()

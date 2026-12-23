"""Reviewer-side, one-shot comparison of frozen, dated net excess returns."""
import json
from pathlib import Path
from statistics import fmean

from .falsify import _day, _number
from .skill_review import grade, require, sha, worker
from .trials import Ledger, required


def _implementation():
    here = Path(__file__).resolve()
    return {name: sha(here.with_name(name).read_bytes()) for name in
            (here.name, "skill_review.py", "skill_grade.py", "trials.py", "falsify.py")}


def reserve(vault, panel, *, through, seen_through, version, origin, selector):
    """Trusted reviewer only. Split by start session, purging cross-boundary labels.

    panel[id][session] is a frozen strategy's net excess return. through[session]
    is the last session used in its outcome, taking the latest over all strategies.
    seen_through is the last date ever exposed to development before this split.
    selector is reviewed standalone Python source (bytes), not a host callback.
    """
    required(version, *panel)
    days = [_day(d) for d in through]
    n = len(days)
    require(n >= 6 and sorted(set(days)) == days, "need six or more increasing sessions")
    require(panel and all(list(series) == days for series in panel.values()),
            "need a complete common calendar")
    bounds = (0, 3 * n // 5, 4 * n // 5, n)
    require(_day(seen_through) < days[bounds[2]], "final period already seen")
    require(all(day <= _day(end) and end in through for day, end in through.items()),
            "invalid outcome interval")
    parts = []
    for start, end in zip(bounds, bounds[1:]):
        keep = [d for d in days[start:end] if through[d] <= days[end-1]]
        require(keep, "empty partition after purging")
        parts.append({k: {d: _number(series[d]) for d in keep} for k, series in panel.items()})
    dev = json.dumps(dict(train=parts[0], validation=parts[1])).encode()
    final = json.dumps(parts[2]).encode()
    path = Path(vault).resolve()
    require(not path.is_relative_to("/usr"), "private vault must be outside worker mounts")
    path.mkdir(mode=0o700)
    frozen = dict(version=version, seen_through=seen_through, through=sha(json.dumps(through).encode()),
                  dev=sha(dev), final=sha(final), selector=sha(selector), ids=list(panel),
                  reviewer=_implementation())
    plan = json.dumps(frozen, sort_keys=True)
    ledger = Ledger(path / "trials.db")
    try:
        ledger.plan("select", version, plan, "one frozen ID", origin=origin)
        ledger.plan("final", version, plan, "mean net excess > 0", origin=origin, parent="select")
        (path / "dev.json").write_bytes(dev)
        (path / "selector.py").write_bytes(selector)
        (path / "final.json").write_bytes(final)
    finally:
        ledger.close()


def _run(vault, stage):
    path = Path(vault).resolve()
    require(not path.is_relative_to("/usr") and (path / "trials.db").is_file(), "invalid vault")
    require(path.stat().st_mode & 0o077 == 0, "reviewer directory must stay private")
    ledger = Ledger(path / "trials.db")
    try:
        first, last = ledger.rows()
        require((first["id"], last["id"]) == ("select", "final")
                and first["conditions"] == last["conditions"], "unexpected trial plan")
        frozen = grade.parse(first["conditions"])
        require(_implementation() == frozen["reviewer"], "reviewer changed")
        if stage == "final":
            require(first["status"] == "RETAINED", "no frozen selection")
        require((first if stage == "select" else last)["status"] == "PLANNED",
                "already started, reserve fresh data")

        def checked(name, key):
            raw = (path / name).read_bytes()
            require(sha(raw) == frozen[key], "changed " + key)
            return raw

        def measure():
            script = path / "selector.py"
            checked(script.name, "selector")
            dev = checked("dev.json", "dev")
            if stage == "select":
                choice = worker(str(script), grade.parse(dev))
                checked(script.name, "selector")
                require(choice in frozen["ids"], "selector must return one frozen ID")
                return "RETAINED", "selection frozen", json.dumps(choice)
            # Ledger.run has durably claimed this final trial before the first read.
            choice = grade.parse(first["evidence"])
            series = grade.parse(checked("final.json", "final"))[choice]
            mean = _number(fmean(series.values()))
            evidence = dict(selected=choice, n=len(series), mean=mean, origin=last["origin"])
            status = "RETAINED" if mean > 0 else "REJECTED"
            return status, "screen only", json.dumps(evidence)

        ledger.run(stage, measure)
        row = ledger.rows()[0 if stage == "select" else 1]
        return row["status"], grade.parse(row["evidence"])
    finally:
        ledger.close()


def select(vault):
    """Run the selector with development inputs only. No unsandboxed fallback."""
    return _run(vault, "select")


def verify(vault):
    """Trusted reviewer only. Release one aggregate for the frozen selection."""
    return _run(vault, "final")

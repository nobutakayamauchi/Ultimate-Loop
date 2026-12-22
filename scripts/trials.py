"""Small, optional SQLite recorder for Ultimate Loop. One file per frozen workload."""
import argparse
import json
from pathlib import Path
import sqlite3

STATES = ("RETAINED", "REJECTED", "FAILED", "BLOCKED", "NOT_RUN",
          "NOT_APPLICABLE", "UNKNOWN", "CONFLICT")
ORIGINS = ("LIVE", "RETROSPECTIVE", "SYNTHETIC")


def required(*values):
    if any(not isinstance(v, str) or not v.strip() for v in values):
        raise ValueError("non-empty text required")


class Ledger:
    """Write through this API. Preserve the database and its evidence separately."""

    def __init__(self, path, *, read_only=False):
        if read_only:
            self.db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
            self.db.row_factory = sqlite3.Row
            return
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA recursive_triggers = ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS plan(
            id TEXT PRIMARY KEY NOT NULL, candidate TEXT NOT NULL,
            conditions TEXT NOT NULL, criterion TEXT NOT NULL, origin TEXT NOT NULL,
            parent TEXT REFERENCES plan(id), registered TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS started(
            id TEXT PRIMARY KEY REFERENCES plan(id), opened TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS result(
            id TEXT PRIMARY KEY REFERENCES started(id), status TEXT NOT NULL,
            reason TEXT NOT NULL, evidence TEXT NOT NULL, closed TEXT DEFAULT CURRENT_TIMESTAMP);
        """)
        for table in ("plan", "started", "result"):
            for action in ("UPDATE", "DELETE"):
                self.db.execute(f"""
                    CREATE TRIGGER IF NOT EXISTS guard_{table}_{action}
                    BEFORE {action} ON {table}
                    BEGIN SELECT RAISE(ABORT, 'append only'); END
                """)

    def plan(self, trial, candidate, conditions, criterion, *, origin="LIVE", parent=None):
        required(trial, candidate, conditions, criterion)
        if origin not in ORIGINS or trial == parent or "\n" in trial or "\r" in trial:
            raise ValueError("invalid origin or self-reference")
        if parent is not None:
            required(parent)
        with self.db:
            self.db.execute("INSERT INTO plan(id,candidate,conditions,criterion,origin,parent)"
                            " VALUES (?,?,?,?,?,?)",
                            (trial, candidate, conditions, criterion, origin, parent))

    def start(self, trial):
        # Commit before running. A hard interruption leaves an observable gap.
        required(trial)
        with self.db:
            self.db.execute("INSERT INTO started(id) VALUES (?)", (trial,))

    def finish(self, trial, status, reason, evidence):
        required(trial, status, reason, evidence)
        if status not in STATES:
            raise ValueError("unknown status")
        with self.db:
            self.db.execute("INSERT INTO result(id,status,reason,evidence) VALUES (?,?,?,?)",
                            (trial, status, reason, evidence))

    def run(self, trial, check):
        """check() returns (status, reason, evidence). Errors propagate after recording."""
        self.start(trial)
        try:
            outcome = check()
            if not isinstance(outcome, (list, tuple)) or len(outcome) != 3:
                raise ValueError("expected status, reason, evidence")
            self.finish(trial, *outcome)
        except BaseException as exc:
            # Never copy arbitrary exception text, credentials or arguments into a record.
            self.finish(trial, "FAILED", type(exc).__name__, "runner exception in " + trial)
            raise

    def rows(self):
        return [dict(row) for row in self.db.execute("""
            SELECT p.*, s.opened,
              CASE WHEN s.id IS NULL THEN 'PLANNED'
                   WHEN r.id IS NULL THEN 'UNRESOLVED' ELSE r.status END AS status,
              r.reason, r.evidence, r.closed
            FROM plan p LEFT JOIN started s USING(id) LEFT JOIN result r USING(id)
            ORDER BY p.rowid
        """)]

    def check(self, expected):
        """Compare with the independent manifest. Completeness is separate from a win."""
        ids = list(expected)
        required(*ids)
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("empty or duplicate expected IDs")
        rows = {r["id"]: r for r in self.rows()}
        return {"missing": sorted(set(ids) - rows.keys()),
                "unexpected": sorted(rows.keys() - set(ids)),
                "unfinished": sorted(i for i, r in rows.items() if r["closed"] is None)}

    def coverage(self, *, candidate, conditions, origin, criteria, links):
        """Check one frozen scope. Each link names a criterion, task and trial.
        A measured rejection is evidence of coverage, never a successful result.
        """
        return self._coverage(self.rows(), candidate=candidate, conditions=conditions,
                              origin=origin, criteria=criteria, links=links)

    @staticmethod
    def _coverage(snapshot, *, candidate, conditions, origin, criteria, links):
        required(candidate, conditions, origin)
        if origin not in ORIGINS or not isinstance(criteria, list) or not criteria:
            raise ValueError("expected an origin and a nonempty list of criteria")
        required(*criteria)
        expected = set(criteria)
        if len(expected) != len(criteria) or not isinstance(links, list):
            raise ValueError("expected unique criteria and a list of links")

        rows = {r["id"]: r for r in snapshot}
        assigned, seen = set(), set()
        missing, mismatch, unmeasured, observed = [], [], {}, {}
        for link in links:
            if not isinstance(link, list) or len(link) != 3:
                raise ValueError("expected [criterion, task, trial]")
            criterion, task, trial = link
            required(criterion, task, trial)
            if criterion not in expected or trial in seen:
                raise ValueError("unexpected criterion or duplicate trial link")
            assigned.add(criterion)
            seen.add(trial)
            row = rows.get(trial)
            if row is None:
                missing.append(trial)
            elif (row["candidate"], row["conditions"], row["origin"], row["criterion"]) != (
                    candidate, conditions, origin, criterion):
                mismatch.append(trial)
            elif row["status"] in ("RETAINED", "REJECTED"):
                observed[trial] = row["status"]
            else:
                unmeasured[trial] = row["status"]
        return dict(unassigned=sorted(expected - assigned), missing=missing,
                    mismatch=mismatch, unmeasured=unmeasured, observed=observed)

    def handoff(self, scope, report):
        """Reconcile a returned summary against all trials in one frozen scope.

        A link and a report can both omit the same adverse result. Derive the
        comparison set from the ledger, reading one snapshot for both checks.
        """
        snapshot = self.rows()
        audit = self._coverage(snapshot, **scope)
        keys = ("candidate", "conditions", "origin")
        if (not isinstance(report, dict) or set(report) != {*keys, "results"}
                or any(report[k] != scope[k] for k in keys)):
            raise ValueError("report scope mismatch")
        results = report["results"]
        if not isinstance(results, dict):
            raise ValueError("expected results indexed by trial ID")
        for trial, claim in results.items():
            required(trial)
            if not isinstance(claim, list) or len(claim) != 2:
                raise ValueError("expected [status, evidence reference]")
            status, ref = claim
            if status in ("PLANNED", "UNRESOLVED"):
                if ref is not None:
                    raise ValueError("unfinished trials cannot claim result evidence")
            elif status in STATES:
                required(ref)
            else:
                raise ValueError("unknown report status")

        actual = {r["id"]: [r["status"], r["evidence"]] for r in snapshot
                  if all(r[k] == scope[k] for k in keys)}
        linked = {trial for _, _, trial in scope["links"]}
        audit.update(unlinked=sorted(actual.keys() - linked),
                     omitted=sorted(actual.keys() - results.keys()),
                     unexpected=sorted(results.keys() - actual.keys()),
                     changed=sorted(t for t in actual.keys() & results.keys()
                                    if actual[t] != results[t]))
        return audit

    def close(self):
        self.db.close()


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate coverage field")
    return fields


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path)
    sub = parser.add_subparsers(dest="cmd", required=True)
    plan = sub.add_parser("plan")
    for name in ("trial", "candidate", "conditions", "criterion"):
        plan.add_argument(name)
    plan.add_argument("--origin", choices=ORIGINS, default="LIVE")
    plan.add_argument("--parent")
    sub.add_parser("start").add_argument("trial")
    finish = sub.add_parser("finish")
    finish.add_argument("trial")
    finish.add_argument("status", choices=STATES)
    finish.add_argument("reason")
    finish.add_argument("evidence")
    sub.add_parser("export")
    for cmd in ("check", "coverage"):
        sub.add_parser(cmd).add_argument("manifest", type=Path)
    handoff = sub.add_parser("handoff", help="check links and returned trial summaries")
    handoff.add_argument("manifest", type=Path)
    handoff.add_argument("report", type=Path)
    args = vars(parser.parse_args())
    path, cmd = args.pop("db"), args.pop("cmd")
    if cmd != "plan" and not path.is_file():
        parser.error("ledger not found")
    inspect = cmd in ("export", "check", "coverage", "handoff")
    ledger = Ledger(path, read_only=inspect)
    try:
        if cmd == "export":
            for row in ledger.rows():
                print(json.dumps(row, ensure_ascii=False))
        elif cmd in ("check", "coverage", "handoff"):
            manifest = args["manifest"].read_text(encoding="utf-8")
            if cmd == "check":
                audit = ledger.check(manifest.splitlines())
            else:
                try:
                    scope = json.loads(manifest, object_pairs_hook=_unique_fields)
                    if cmd == "handoff":
                        report = json.loads(args["report"].read_bytes(), object_pairs_hook=_unique_fields)
                        audit = ledger.handoff(scope, report)
                    else:
                        audit = ledger.coverage(**scope)
                except (OSError, TypeError, ValueError) as exc:
                    parser.error(str(exc))
            print(json.dumps(audit, ensure_ascii=False))
            if any(value for key, value in audit.items() if key != "observed"):
                raise SystemExit(1)
        else:
            getattr(ledger, cmd)(**args)
    except sqlite3.DatabaseError:
        if not inspect:
            raise
        parser.error("cannot read trial ledger")
    finally:
        ledger.close()


if __name__ == "__main__":
    main()

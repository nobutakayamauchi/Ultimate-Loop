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

    def __init__(self, path):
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

    def close(self):
        self.db.close()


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
    sub.add_parser("check").add_argument("manifest", type=Path)
    args = vars(parser.parse_args())
    path, cmd = args.pop("db"), args.pop("cmd")
    if cmd != "plan" and not path.is_file():
        parser.error("ledger not found")
    ledger = Ledger(path)
    try:
        if cmd == "export":
            for row in ledger.rows():
                print(json.dumps(row, ensure_ascii=False))
        elif cmd == "check":
            audit = ledger.check(args["manifest"].read_text(encoding="utf-8").splitlines())
            print(json.dumps(audit, ensure_ascii=False))
            if any(audit.values()):
                raise SystemExit(1)
        else:
            getattr(ledger, cmd)(**args)
    finally:
        ledger.close()


if __name__ == "__main__":
    main()

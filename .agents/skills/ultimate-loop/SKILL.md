---
name: ultimate-loop
description: >-
  Run Ultimate Loop for explicit requests, end-to-end development tasks, or a new objective via /goal.
  Check whether work is needed, implement the smallest justified change, verify
  the result, and preserve evidence. Exclude quoted examples and goal management.
---

# Ultimate Loop

Use this skill when the user asks to run Ultimate Loop, gives a new task via `/goal <objective>`, or requests end-to-end development. A quoted example, a question about the command, or an operation on an existing goal does not start a new run.

## Operating rule

Keep going through mechanical steps. Stop only at a true Human Gate, missing permission/credential, unavailable required external evidence, destructive action outside authority, or an irreducible ambiguity that changes the frozen workload.

Do not create work merely to demonstrate activity. The first candidate is always "do less / reuse / compose / bounded manual".

## Phase 0 — Freeze the subject

Write down, in the working notes or visible response, the minimum frozen contract:

- human-important outcome;
- current problem/event;
- in-scope workload and explicit non-goals;
- success evidence;
- authority and destructive-action limits;
- exposure/privacy constraints;
- runtime/equivalent verification boundary;
- cost/time/tool bounds when material.

If the user already supplied these, reuse them instead of asking again.

## Conditional self-maintenance gate — when Ultimate Loop is the subject

If the frozen subject materially changes or challenges Ultimate Loop itself — including `METHOD.md`, `/goal` routing, agent/role contracts, evidence semantics, provider/runtime assumptions, paid verification controls, or another method-level authority boundary — load and apply `MAINTENANCE_GATE.md`.

This gate is a WATCH/self-evolution control profile, not a fourth destruction loop.

Before any paid Runtime/model maintenance execution:

1. establish the exact candidate identity;
2. classify the maintenance signal using free/current evidence first;
3. preserve `WATCH_ONLY / MAINTENANCE_REVIEW_REQUIRED / PAID_MAINTENANCE_RECOMMENDED / BLOCKED_UNKNOWN` explicitly;
4. notify the human for every state except `WATCH_ONLY` and state that no paid work has started;
5. require explicit human authorization bound to the maintenance ID, exact candidate SHA, maximum budget, model/runtime allowlist, maximum paid attempts, and expiry;
6. require current evidence of a provider/equivalent technical spend boundary when the authorized envelope depends on one;
7. keep the detector separate from paid credentials and paid execution;
8. default to one paid attempt per candidate, with no automatic retry or top-up;
9. treat payment, API-key presence, existing account credit, and provider budget alerts as resource/evidence signals, never spend authority;
10. after a paid attempt, stop on PASS, FAIL, BLOCKED, stale evidence, or budget exhaustion. Any new paid attempt requires a new candidate/authorization decision.

Core boundaries:

```text
PAYMENT_COMPLETED != SPEND_AUTHORITY
API_KEY_PRESENT != SPEND_AUTHORITY
HUMAN_AUTHORIZATION != PROMOTION_AUTHORITY
FAILED_PAID_ATTEMPT != PERMISSION_TO_RETRY
OLD_MAINTENANCE_PASS != CURRENT_CANDIDATE_PASS
```

If the paid path is not explicitly authorized or its required technical budget/permission boundary is unproven, return `BLOCKED`; do not improvise a paid workaround.

## Phase 1 — Current discovery

Refresh the current implementation landscape before claiming superiority. Prefer official docs, current repository state, package/service metadata, and direct runtime evidence.

Classify findings as source evidence vs derived interpretation. Preserve stale/unknown boundaries explicitly.

`NO CURRENT LANDSCAPE SWEEP -> NO SUPERIORITY CLAIM`

## Phase 2 — Raison d'être Destroy

Attack the responsibility before implementing it.

Try, in order as applicable:

`DROP -> EXTERNALIZE -> COMPOSE -> MANUAL_BOUNDED -> GLUE -> IRREDUCIBLE_BUILD`

Before adding a permanent agent, wrapper, watcher, adapter, control plane, database, daemon, or service, prove why a simpler holder cannot satisfy the same frozen requirements.

For material architecture decisions, spawn the project role `devils-advocate` explicitly through the runtime's role/agent-type field and ask it for the strongest case against the proposal. Then spawn `counter-advocate` explicitly against those findings. A task name that merely resembles a role does not prove the custom role was applied. The parent session adjudicates from evidence; subagents do not decide.

If the responsibility dies here, record the reason and stop building it.

## Phase 3 — Bounded candidates / METEOR

Materialize the strongest simple/external composition and the smallest justified custom challenger when a real gap survives.

Compare against the same frozen workload. Relevant dimensions may include capability, quality, reliability, security/privacy, operator burden, maintenance, cost, migration/rollback, dependency risk, recoverability, evidence maturity, and PHOENIX implications.

A candidate cannot win by deleting inherited safety, durability, evidence, authority, or recovery requirements.

Possible result:

`KEEP / PARTIAL_REPLACE / FULL_REPLACE / STANDBY / REJECT`

## Phase 4 — Implement the survivor

Make the smallest coherent change that implements the surviving responsibility.

Rules:

- inspect before editing;
- preserve unrelated behavior;
- prefer existing project conventions;
- add or update tests/evidence where the workload requires them;
- do not expose secrets or protected commercial internals;
- do not treat a new file/agent/abstraction as progress unless it reduces whole-life burden or satisfies a frozen requirement.

When parallel work is useful, split only independent workstreams. Avoid multiple agents editing the same state concurrently unless the merge boundary is explicit.

If the surviving change targets `.agents/` or `.codex/` and the current Codex client protects those paths, treat the refusal as an explicit self-modification permission boundary. Do not jump to unrestricted permissions merely to continue. Use only a separately authorized write mechanism or explicit approval, then verify the newly loaded configuration in a fresh context when required.

If implementation of Ultimate Loop itself would invoke a paid provider/runtime, do not cross that boundary from this phase merely because credentials or account credit exist. The Conditional self-maintenance gate controls paid authority.

## Phase 5 — Destruction and verification

Run applicable tests and destructive/replay checks under explicit bounds.

Classify each applicable evidence mode separately:

Applicability: `REQUIRED / OPTIONAL / NOT_APPLICABLE / BLOCKED`

Result: `PASS / FAIL / BOUND_EXHAUSTED / UNEXPLORED / UNKNOWN`

Use the project role `reality-verifier` explicitly for an independent check of material completion claims. The role's prompt-level non-mutation instruction is not evidence that the live process was technically unable to write.

For a material specialist verdict where independence matters:

1. complete all parent writes first;
2. capture a baseline repository/worktree state sufficient to detect changes;
3. prohibit concurrent parent/sibling writes during specialist evaluation;
4. establish a proven technical write boundary — a functioning read-only sandbox, an OS-level read-only checkout under a non-privileged account, or equivalent enforcement;
5. run the specialist only after that boundary is established;
6. capture repository/worktree state after the specialist returns;
7. invalidate the specialist verdict if state mutated or the technical boundary cannot be established.

`PROMPT NON-MUTATION != TECHNICAL READ-ONLY`

A clean before/after fingerprint is useful evidence but does not alone prove the process lacked write capability. A contaminated or technically unbounded verifier result is not promotion evidence.

When Ultimate Loop itself is under paid maintenance, the final Reality Verifier must additionally verify the exact authorization/candidate identity, required role ordering, paid-attempt bound, current budget-bound evidence, absence of unapproved retry, and that budget/payment availability was never treated as authority. The verifier must not repair the candidate.

For deployed/runtime surfaces, establish deployment identity before treating probes as evidence. After a fix, re-establish identity and replay the exact failed probe plus regression checks.

## Phase 6 — Exposure / publication

If monetization, external onboarding, production/Beta distribution, proprietary reusable assets, protected user data, licensing, or security-sensitive internals became material, run `EXPOSURE_GATE.md`.

Do not mutate repository visibility merely because a warning exists. `PUBLIC / SPLIT / PRIVATE` is a Human Gate unless explicit authority already exists.

## Phase 7 — Evidence, TRACE, lineage

Preserve material transitions when useful:

- goal/workload frozen;
- findings opened/rejected/resolved;
- DA and Counter-DA outcomes;
- invariants/tests added;
- changes/commits/PRs;
- deployment identity and runtime probes;
- human decisions/overrides;
- maintenance IDs, candidate identities, authorization envelopes, paid-attempt results, and budget-bound evidence when self-maintenance is material;
- UNKNOWN/CONFLICT/external-evidence boundaries.

Do not claim hidden chain-of-thought as evidence. TRACE is an observer, never governor.

If a promoted occupant replaces another, preserve enough predecessor/failure/recovery memory for LINEAGE/PHOENIX continuity.

## Phase 8 — Finish or reopen

A run may finish when the current bounded goal has a surviving occupant and all required evidence is satisfied, or when the correct result is DROP/KEEP/blocked Human Gate/explicit UNKNOWN.

Report:

- survivor / decision;
- implementation changes;
- verification evidence;
- unresolved UNKNOWN/CONFLICT or blocked gate;
- when self-maintenance is material, whether paid maintenance is WATCH_ONLY / awaiting human authorization / authorized / PASS / FAIL / BLOCKED / stale / budget-exhausted;
- next material trigger for WATCH/DARWIN.

Do not invent another task just to keep the loop spinning. `STABLE` means stable-by-default until a material trigger appears.

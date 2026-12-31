# Ultimate Loop

<div align="center">

**Development Sequence Loop**  
*A self-evolving development method built around three destructions.*

**[最上位原則 · First principle](METHOD.md#first-principle)**

**守るべき対象の中から、守る人間自身を除外してはならない。**

Protect the people who carry the work, including those who protect others.

<img src="./DD0A0AEC-7A26-4CFF-98BD-11D8775B0416.png" alt="Ultimate Loop overview — lineage, WITNESS five principles, three destructions, and execution flow" width="100%">

> **百万回死んでも残るものだけ、作るべきである。**  
> **百万回殺せ。なお立つものだけ作れ。**

`PROVISIONAL_OPERATIONAL` · `CANONICAL` · `ACTIVE` · `SELF_EVOLVING`

</div>

---

## What is Ultimate Loop?

**Ultimate Loop** is a development method for deciding:

- whether a responsibility deserves to exist at all;
- which implementation can actually survive reality;
- whether the current incumbent still deserves its slot when reality changes;
- and what evidence, memory, authority boundaries, and recovery capability must survive when implementations, providers, tools, or even the original creator disappear.

It is **not** a framework, model, runtime, product, provider, or permanent architecture.

The **human-important outcome** includes the people who sustain it. Their safety, health, rest and livelihood take priority when deciding which responsibilities to accept, share or end.

### Start here

| Document | Purpose |
|---|---|
| [**METHOD.md**](METHOD.md) | Canonical end-to-end method |
| [Trial history · 全試行と棄却理由](cases/trials.md) | Reconcile failed, rejected, interrupted and repeated attempts using a synthetic ETF example |
| [Return audit · 収益の検証](cases/return-audit.md) | Check selection effects, rebuild the best close and reserve a final period for one review |
| [Route cost · AI連携の費用と代替経路](cases/route-cost.md) | Compare two forecasts under fixed constraints using synthetic Workspace MCP calls |
| [Decision case · 帳票移行](cases/report-migration.md) | Worked example in Japanese showing when to wait and which options expire |
| [**THREE_DESTRUCTIONS.md**](THREE_DESTRUCTIONS.md) | Raison d'être Destroy / METEOR / DARWIN |
| [**EXPOSURE_GATE.md**](EXPOSURE_GATE.md) | Cross-cutting Human Gate for PUBLIC / SPLIT / PRIVATE publication boundaries |
| [**MAINTENANCE_GATE.md**](MAINTENANCE_GATE.md) | Human/spend boundary for maintenance of Ultimate Loop itself |
| [**EXTERNAL_CAPABILITY_FEED.md**](EXTERNAL_CAPABILITY_FEED.md) | Replaceable current-reality / challenger-supply layer for Gate 0 + WATCH/DARWIN |
| [**TRACE_OBSERVATION_LAYER.md**](TRACE_OBSERVATION_LAYER.md) | Passive cross-cutting evidence observation and replay contract |
| [Checklist review · 確認手順の改善と再開](cases/skill-review.md) | Try one approved check per trial and compare both versions on reserved cases |
| [**LINEAGE.md**](LINEAGE.md) | How WITNESS → Five Principles → RTS Evolution → Ultimate Loop happened |
| [**SUPERSESSION_RULE.md**](SUPERSESSION_RULE.md) | Why Ultimate Loop itself has no permanent right to survive |

---

## The Three Destructions

Ultimate Loop was refined during the reconstruction that produced **RTS Evolution**. Its core is not "build faster" — it is **destroy the wrong thing before allowing it to become permanent**.

### 1. Raison d'être Destroy — destroy necessity

> **Should this responsibility exist at all?**

Before building, try to eliminate the need to build.

```text
DROP
→ EXTERNALIZE
→ COMPOSE
→ MANUAL_BOUNDED
→ GLUE
→ IRREDUCIBLE_BUILD
```

**No survival, no build.**

### 2. METEOR Crucible — destroy weak implementations

> **If it must exist, which implementation actually survives reality best?**

The strongest existing/external composition and the smallest justified custom challenger are tested against the **same frozen workload**, evidence requirements, authority boundaries, destructive cases, recovery obligations, and whole-life criteria.

A benchmark win alone is not enough.

### 3. DARWIN Arena — destroy incumbency

> **Even if it survived before, does the incumbent still deserve its slot now?**

Every promoted implementation remains replaceable. A credible challenger, material failure, provider change, cost shift, security event, or era change can reopen the match.

```text
SURVIVE
/ RECOMPOSE
/ PARTIAL_REPLACE
/ FULL_REPLACE
/ DIE
```

**No implementation receives a permanent right to exist.**

→ [Read the full Three Destructions](THREE_DESTRUCTIONS.md)

[Worked case · 人工金と立場の変更](cases/artificial-gold.md) compares when a holder, a supplier with a fixed-price contract, and a buyer should act on the same evidence.

---

## Exposure Gate

A project that was rationally developed in public can become commercially or security-sensitive later. Ultimate Loop therefore treats exposure as a movable boundary rather than a permanent repository property.

```text
PUBLIC ONCE != PUBLIC FOREVER
PRIVATE ONCE != PRIVATE FOREVER
```

When monetization, external onboarding, reusable proprietary assets, security-sensitive internals, or Beta/production distribution become material, the **Exposure Gate** asks a human to choose:

```text
PUBLIC
SPLIT
PRIVATE
```

`SPLIT` preserves public evidence/showcase value while moving the commercial or proprietary core behind a closed boundary. The gate never changes visibility or licensing automatically, and changing visibility never pretends that previously public source was never public.

→ [Exposure Gate contract](EXPOSURE_GATE.md)

---

## External Capability Feed

Ultimate Loop now makes the WITNESS-derived "look outside before building/preserving" responsibility explicit as a **replaceable challenger-supply layer**.

It can receive current capability changes from official docs, release feeds, GitHub/package registries, APIs, human research, AI-assisted research, provider-native signals, or other replaceable sources.

It is deliberately **not** a fourth loop, crawler requirement, or promotion engine.

```text
EXTERNAL SIGNAL
→ Current Discovery Sweep / WATCH
→ material candidate only
→ existing Raison d'être / METEOR / DARWIN authority
```

Hard distinctions:

```text
NEW != BETTER
FEED HIT != VERIFIED CAPABILITY
NO FEED HIT != NO EXTERNAL CHANGE
DISCOVERY != PROMOTION AUTHORITY
```

The feed may reduce discovery latency, but a material superiority/replacement claim still requires a current targeted landscape sweep and the existing applicable Ultimate Loop gates.

→ [External Capability Feed contract](EXTERNAL_CAPABILITY_FEED.md)  
→ [DA / Counter-DA](EXTERNAL_CAPABILITY_FEED_DA_2026-08-19.md)

### Dated application records

- [Anthropic RSI — evidence and bounded comparison plan (2026-11-08)](ANTHROPIC_RSI_CHALLENGE_2026-11-08.md) — `CHALLENGE`; workload comparison `NOT_RUN`, superiority `UNKNOWN`. Applies the existing rules to Ultimate Loop itself and its individual steps.
- [Worked case · 声優のSNS発信と沈黙（2026-12-19）](cases/public-speech.md) compares speaking, waiting and protecting pay dates. [支援の限界と退きどき](cases/public-speech.md#支援の限界と退きどき) shows when to scale back, hand over or stop.

---

## Maintenance Gate — the leash on self-maintenance

Ultimate Loop is allowed to notice that **Ultimate Loop itself** may need maintenance. It is not allowed to take paid Runtime authority merely because an API key, account credit, or budget exists.

The V1 control path is deliberately asymmetric:

```text
FREE / DETERMINISTIC WATCH
→ MATERIAL SELF-MAINTENANCE SIGNAL
→ GITHUB MAINTENANCE RECORD + HUMAN NOTIFICATION
→ NOTHING PAID STARTS
→ HUMAN REVIEWS EXACT CANDIDATE
→ HUMAN AUTHORIZES BUDGET + MODEL/RUNTIME + ONE PAID ATTEMPT
→ MANUAL PAID SOL INSPECTION
→ DEVIL'S ADVOCATE
→ COUNTER-ADVOCATE
→ INDEPENDENT REALITY VERIFIER
→ PASS / FAIL / BLOCKED
→ STOP
```

The WATCH side does not receive the paid-provider secret. Payment, existing credit, API-key presence, notification delivery, and a provider budget alert are all insufficient to authorize paid maintenance.

```text
PAYMENT_COMPLETED != SPEND_AUTHORITY
API_KEY_PRESENT != SPEND_AUTHORITY
EMAIL_SENT != HUMAN_AUTHORIZATION
HUMAN_AUTHORIZATION != PROMOTION_AUTHORITY
FAILED_PAID_ATTEMPT != PERMISSION_TO_RETRY
```

The current operating profile is **USD 5 maximum / `gpt-5.6-sol` / high reasoning / one paid attempt per exact candidate / no automatic retry or top-up**. Those values are replaceable operating choices, not permanent method invariants.

A workflow saying "$5" is not proof of a hard billing cap. Paid execution stays blocked unless the required provider/project or equivalent technical spend boundary is current and evidenced, or the human explicitly authorizes a different bounded risk envelope.

The paid path is an inspection gate, not an automatic self-repair factory. A failed candidate stops. Repair happens outside the paid verifier when possible, creates a new candidate identity, and requires a new human decision before another paid attempt.

> **Ultimate Loop may notice that it needs maintenance. It may ask. It may not take the wallet.**

→ [Maintenance Gate contract](MAINTENANCE_GATE.md)  
→ [Design DA / Counter-DA](MAINTENANCE_GATE_DA_2026-08-25.md)

---

## The Five Principles That Survived WITNESS

WITNESS did **not** survive as a software platform. Its final necessity tests destroyed the need for a standing WITNESS implementation, while five semantic protections survived:

1. **Preserve the original requested outcome and completion conditions.**
2. **Preserve `UNKNOWN / CONFLICT`; missing proof must not become success.**
3. **Define what may become canonical project truth.**
4. **Require materially separated review for materially fallible completion judgments.**
5. **Preserve the fact and reason when a test, evaluator, observation, or implementation was defective.**

Those principles became part of the foundation used to reconstruct RTS into **RTS Evolution**. During that reconstruction, the development motion itself was refined into Ultimate Loop.

→ [WITNESS](https://github.com/nobutakayamauchi/WITNESS)  
→ [RTS Evolution](https://github.com/nobutakayamauchi/RTS-Evolution)

---

## Canonical Flow

```text
WISH / PROBLEM / EVENT / EXTERNAL CAPABILITY SIGNAL
→ FROZEN SUBJECT + WORKLOAD
→ CURRENT DISCOVERY SWEEP
→ RAISON D'ÊTRE DESTROY
→ KEEP EXISTING / EXTRACT / COMPOSE / MANUAL_BOUNDED
→ IRREDUCIBLE GAP OR MATERIAL ARCHITECTURE DEFICIT
→ BOUNDED PROTOTYPE / REALITY CANDIDATES
→ METEOR CRUCIBLE
→ PROMOTED SURVIVOR
→ EXPOSURE GATE WHEN EXTERNAL / COMMERCIAL BOUNDARY APPLIES
→ PUBLIC / SPLIT / PRIVATE
→ DEPLOY / PUBLISH WHEN APPLICABLE
→ DEPLOYMENT IDENTITY
→ POST-DEPLOY DEBUG / REALITY GATE
→ DEPLOYMENT_VALIDATED / FIX_VALIDATED
→ STABLE CORE / MOVABLE FRAME
→ WATCH + EXTERNAL CAPABILITY FEED
→ IF ULTIMATE LOOP ITSELF IS THE MATERIAL SUBJECT: MAINTENANCE GATE
→ FREE / BOUNDED TRIAGE → HUMAN NOTIFICATION
→ PAID MAINTENANCE ONLY AFTER EXACT-CANDIDATE HUMAN AUTHORIZATION + BOUNDED SPEND
→ EXISTING DA → COUNTER-DA → INDEPENDENT REALITY VERIFIER → STOP / PROMOTION_ELIGIBLE
→ MATERIAL EXPOSURE CHANGE MAY REOPEN EXPOSURE GATE
→ PERIODIC CHALLENGER SWEEP + EVENT TRIGGERS
→ MATERIAL FAILURE / BETTER CHALLENGER / ERA CHANGE
→ DARWIN ARENA
→ SURVIVE / RECOMPOSE / PARTIAL_REPLACE / FULL_REPLACE / DIE
→ PHOENIX LINEAGE PRESERVES MEMORY + REGENERATION CAPABILITY
→ repeat
```

TRACE may observe material transitions across this flow without becoming a gate or promotion authority.

Hard reminders:

```text
NO CURRENT LANDSCAPE SWEEP → NO SUPERIORITY CLAIM
EXTERNAL CAPABILITY FEED != FOURTH LOOP
EXPOSURE GATE != FOURTH DESTRUCTION
MAINTENANCE GATE != FOURTH DESTRUCTION
PAYMENT / API KEY / EXISTING CREDIT != SPEND AUTHORITY
FAILED PAID ATTEMPT != PERMISSION TO RETRY
PUBLIC ONCE != PUBLIC FOREVER
EXPOSURE WARNING != VISIBILITY MUTATION AUTHORITY
DEPLOYED != OBSERVED_CORRECT
PATCH APPLIED != FIX VALIDATED
NEW OCCUPANT != NEW MEMORY
TRACE OBSERVER != GOVERNOR
```

→ [Canonical method](METHOD.md)  
→ [Exposure Gate](EXPOSURE_GATE.md)  
→ [Maintenance Gate](MAINTENANCE_GATE.md)  
→ [External Capability Feed](EXTERNAL_CAPABILITY_FEED.md)  
→ [TRACE observation layer](TRACE_OBSERVATION_LAYER.md)

---

## Lineage

```text
Original RTS
   ↓ necessity / reconstruction experiments
WITNESS
   ↓ standalone system necessity destroyed
Five surviving principles
   ↓ reconstruct RTS from existing capabilities + surviving responsibilities
RTS Evolution
   ↓ development motion itself becomes refined
Ultimate Loop
   ↓ three destructions + reality / recovery / continuity discipline
repeat
```

The important point is not that each generation became larger.

The pattern was:

**build → question necessity → destroy → preserve only what survives → reconstruct → refine the reconstruction method itself**

→ [Full lineage](LINEAGE.md)

---

## Ultimate Loop Is Not Immortal

Ultimate Loop is subject to its own rule.

If a demonstrably superior development protocol appears, Ultimate Loop must yield.

```text
ULTIMATE LOOP != IMMORTAL
SUPERIOR PROTOCOL PROVEN → ULTIMATE LOOP YIELDS
```

Supersession must preserve the protected outcome, evidence, failure memory, authority boundaries, and reconstruction capability before operational handover is complete.

→ [Supersession Rule](SUPERSESSION_RULE.md)

---

## Canonical Boundary

This repository is the canonical home for the **method**.

It intentionally does **not** become a new monolith containing every historical experiment, RTS-specific binder, destructive-test fixture, runtime implementation, or reconstruction artifact.

Historical evidence remains where it was produced:

- [Original RTS / reconstruction evidence](https://github.com/nobutakayamauchi/RTS)
- [WITNESS](https://github.com/nobutakayamauchi/WITNESS)
- [RTS Evolution](https://github.com/nobutakayamauchi/RTS-Evolution)
- [TRACE](https://github.com/nobutakayamauchi/TRACE) — replaceable evidence observer / reconstruction substrate

The goal is not to preserve a brand or a codebase forever.

> **Preserve the human-important outcome, the evidence needed to know what happened, the memory of what failed, and the ability to replace what no longer deserves to exist.**
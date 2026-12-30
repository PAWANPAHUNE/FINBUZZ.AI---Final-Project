# ADR-002: Durable jobs engine (experiment E2)

Status: accepted for Phase 1, with a revisit trigger below. Date: 2026-12-15. Owner: Claude Code. Review: Codex (pending).

## Decision

Use **DBOS Transact** (MIT, a Python library that stores job state in PostgreSQL) for schedules, retries and approvals. Reasons: no extra server beyond the PostgreSQL that Phase 1 needs anyway, and it passed every failure test below. Keep it behind one Finbuzz `jobs` module, so nothing else imports DBOS.

Switch to **Temporal** (MIT server and SDK) when either trigger is met: jobs run on more than one worker host without a reliable way to tell that a host is dead, or one job type needs to scale apart from the rest.

Rules that hold for either engine:

1. Every outside effect (broker, notification, paid data call) carries an idempotency key. Neither engine gives exactly-once effects.
2. Pin `application_version` to a release number. Do not use the default source hash.
3. Do not use DBOS Conductor. It is proprietary and needs a paid licence for production ([source](https://docs.dbos.dev/conductor/self-hosting/hosting-conductor.md), read 2026-12-14).

## Evidence

Code: [experiments/e2_durable_jobs/](../../experiments/e2_durable_jobs/). Versions: temporalio 1.38.0 with Temporal CLI 1.10.2 (server 1.32.3), dbos 3.7.0 on PostgreSQL 17.12. Everything ran on localhost with a synthetic outside service (a SQLite file with a unique key per effect). Temporal used its local development server with a file database. DBOS used a throwaway PostgreSQL cluster.

| Scenario | Temporal | DBOS | Evidence |
|---|---|---|---|
| Worker killed (SIGKILL) after the effect, before the step was recorded | Finished. Step ran twice, effect once | Finished. Step ran twice, effect once | `drive.py`, `crash_mid_step` |
| Worker killed while waiting for approval; approval sent while no worker ran | Finished, nothing repeated | Finished, nothing repeated | `crash_while_waiting` |
| Client process exits right after starting the job | Finished | Finished | `client_disconnects` |
| Provider fails twice, then succeeds | Finished after 3 attempts, 1 effect | Finished after 3 attempts, 1 effect | `provider_fails_twice` |
| Cancel while waiting | Cancelled, later step never ran | Cancelled, later step never ran | `cancel_while_waiting` |
| Different host takes over after a crash | Finished by itself | **Stayed pending (30 s).** Finished only after the new host called `recover_workflows` for the dead one | `failover.py` |
| New version label after a crash | Not tested (the label means nothing to Temporal) | **Stayed pending.** Recovery only covers jobs of the same version, and new unassigned jobs go only to the newest registered version | `failover.py`; [docs](https://docs.dbos.dev/python/tutorials/upgrading-workflows.md); the rule is in `dbos/_sys_db.py` `_is_latest_version` |

Recovery time after the kill: Temporal 15.4 s, DBOS 5.4 to 6.4 s. These depend on settings I chose (Temporal waits for its 10 s step timeout; DBOS recovered on restart of the same worker). They are not a ranking.

What each engine needs to run: Temporal needs its own server plus a database. DBOS needs only PostgreSQL. I did not compare memory: macOS resident-size readings on this machine were too unreliable to use.

## Re-run with enforced pass criteria (2026-12-15, after the Codex review)

`drive.py` and `failover.py` now hold the expected attempts, effects, outcome and cancellation state for every scenario and engine, and exit non-zero on any mismatch or error. They also refuse non-loopback endpoints and endpoints with a password. Re-run on localhost with fresh databases: Temporal passed all five scenarios and both failover cases; DBOS passed all five scenarios and the three failover cases (pending without recovery, `SUCCESS` after `recover_workflows`, pending under a new version label). A deliberately wrong report makes `discrepancies()` fail. Results are printed as JSON lines (`"ok"` per scenario, `PASSED` at the end) and not stored as an artifact.

## What this test did not cover

- Schedules with pause and resume. Both engines document them. Phase 5 must test them.
- Pausing a job that is already running. Both engines need the job to wait for a signal or message.
- Changing workflow code while jobs are in flight. Temporal needs deterministic replay or its patching and worker-versioning features. DBOS needs version pinning and `DBOS.patch()`. Phase 5 must test a real change on each.
- Load. A handful of jobs ran; throughput and database growth are unmeasured.
- Both engines were tested with fixture providers only. No real provider was called.

## Consequences

- Phase 1 adds PostgreSQL first and DBOS in Phase 5; the `jobs` module defines start, signal, cancel, schedule and recover.
- A small recovery routine must call `recover_workflows` for an executor only when it is known to be dead. The DBOS docs warn that recovering a live executor can repeat steps. A heartbeat table is the proposed signal.
- Release process must keep old workers running until jobs of the old version drain, or pin one version and patch.

## Alternatives rejected

- **Temporal now:** works, but adds a server to run, patch and back up for a one-person team with a ₹5,000 monthly ceiling. Kept as the planned upgrade.
- **LangGraph checkpoints as the job engine:** plan §5 says state for conversations is not a scheduler.
- **Cron plus a queue table written by hand:** repeats the recovery and idempotency work these engines already do.

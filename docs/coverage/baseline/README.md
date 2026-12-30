# Upstream baseline, rerun under enforced isolation

Run 2026-12-17 on macOS 27.2.1 (sandbox-exec), uv-managed Python 3.12.13, upstream commit `314ee8b3d4a604d0440cb7c068f694ed18471706`, with [run.sh.txt](run.sh.txt). Closes B-86. The 2026-12-14 run is superseded; this is the run to cite.

## What the isolation enforces, and what it does not

| Control | Enforced | Evidence |
|---|---|---|
| Network | All outbound traffic is denied except loopback. A probe to 1.1.1.1 must fail with the sandbox's own `Operation not permitted`, or the run aborts | The first profile of this rerun (and the 2026-12-14 one) allowed `local ip localhost:*`, which also matched outbound connects: **those earlier runs were not network-isolated.** The probe caught it; the profile is fixed |
| Source | The checkout is read-only to the tests, except `reports/` (five upstream tests write there). Any other change to the source is listed; there were none | `source-changes.txt` was empty |
| Writes | Only `$B/work` and `/dev`; the profile, runner and results sit in a folder the tests can neither read nor write | profile in `run.sh.txt` |
| Host secrets | Environment cleared (`env -i`); reads of `~/.ssh`, `~/.claude`, `~/.codex`, `~/.config`, Keychains, Documents and Desktop denied | profile |
| User | Runs as the normal non-root user, not in a container or VM | A kernel-level sandbox on a developer Mac is a strong guard, not a security boundary against a determined attacker. Treat it as the best available on this machine |
| Dependencies | Installed online once from the upstream lock file (`uv sync --locked`) before the offline run | Not independently audited package by package |

## Results

82 suites, one row each ([results-strict.tsv](results-strict.tsv)).

- **80 suites pass under the strict profile**, with the same counts as 2026-12-14 except `volatility-target-sizer`: one test now skips ("symlinks unavailable") under the sandbox, so 165 pass and 1 skips instead of 166.
- **2 suites fail under the strict profile and pass in a writable copy.** `position-sizer` (2 failures) and `repo-scripts` (13 failures) write to hard-coded `/tmp` paths, to files inside the source tree, to `.cache` in the working directory, or call `mktemp` with a cleared environment. Every failure was a write denial, and both suites pass in a disposable copy with the network still denied ([results-writable-copy.tsv](results-writable-copy.tsv)): `position-sizer` 162 passed; `repo-scripts` 5,498 passed, 3 skipped. [results.tsv](results.tsv) shows those two rows from the writable copy, labelled as such. The strict failures are kept in `results-strict.tsv`.
- **Totals (combined):** 20,460 passed, 0 failed, 6 skipped (2026-12-14: 20,461 passed, 5 skipped; the one test that moved is the symlink test above).
- The writable-copy rerun (stage 2) is less strict than the main run: writes are allowed to a disposable copy, `/private/var/folders` and one fixed `/tmp` path that an upstream test needs. It has its own network probe (it failed as required), writes to the original checkout and to the control folder are denied, and the original checkout was unchanged after both stages (`source-changes-final.txt` empty). An earlier stage 2 allowed all of `/private/tmp`; a review found that it could reach the original checkout, so it was tightened and rerun (same results).

## The six skipped tests ([skips.txt](skips.txt))

| Test | Reason | Effect |
|---|---|---|
| `downtrend-duration-analyzer` histogram encoding | Node.js is not installed | One JavaScript regression check not run |
| `test_coverage_waiver_expiry.py:201` and `test_supply_chain_wiring.py:18` | `uv` is not on the sandbox path | Two upstream CI-wiring checks not run; irrelevant to skill behaviour |
| `test_generate_fmp_client.py:295` | Needs ruff 0.9.6; 0.17.6 found | One format check not run |
| `theme-detector` FINVIZ group export | `finvizfinance` is not installed (optional dependency) | One optional-path test not run |
| `volatility-target-sizer` review round 2 | Symlinks unavailable under the sandbox | One test not run |

None affects a Finbuzz acceptance criterion today. The Phase 3 test environment must provide Node.js and the optional packages so these run for the skills Finbuzz wraps (acceptance of B-21 to B-25).

## What this does and does not show

These are upstream's tests of upstream's behaviour on US assumptions. They show the pinned source is sound to build on. They do not test India, Finbuzz code, real data or any financial correctness of Finbuzz.

## E1 under the same sandbox

[run_isolated.sh](../../../experiments/e1_data_seam/run_isolated.sh) reran the unmodified upstream VCP screener against the synthetic Indian gateway inside the same kind of sandbox (loopback only, writes only to the output folder, network probe must fail first). Both runs exited 0. Without a `SPY` alias: 0 symbols evaluated (17 gateway requests). With the alias: 11 results (16 requests), as ADR-001 recorded. The sandbox permits any loopback port and blocks every non-loopback destination (the probe shows an outbound connect fails). The gateway's record lists the requests it saw; traffic to another loopback service would not appear in it. This confirms the E1 finding under enforced isolation; it is still synthetic data, not India verification.

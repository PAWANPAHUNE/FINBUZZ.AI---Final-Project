# ADR-013: Key vault, sealed runs, several users, brokers that stay off (part 13)

Status: decided by the architect job. Date: 2026-12-25. Builds on [ADR-006](ADR-006-engineering-scope-vs-activation.md) and [execution-state-machine.md](../architecture/execution-state-machine.md). Checked against `core/secrets.py`, `core/policy.py`, `files/store.py` (with `seal`, `unseal` of branch `part-5`) and `data/adapters/brokers.py`.

## Decision

1. **A vault in the database, its master key in the macOS Keychain.** Table `vault` holds each secret sealed with AES-GCM (the code of `files/store.seal`), one row for each user and name. The master key is read with `/usr/bin/security` from the login keychain; where that fails (a test, another system) from a file outside `var/db`, and the Health page says which. `core/vault.py` gives `put`, `get`, `names`, `drop`; a value is never returned to a page, a log or a model, only to the adapter that needs it. `.env` stays the place for keys of the whole installation (Groq); the vault is for keys of one person (a broker, Telegram, MCP servers).
2. **Private runs are sealed.** Inputs, steps and results of a run whose capability is private are stored sealed with the same key; titles, kinds, times and states stay readable for lists. Replay and the figure check open them in memory. **Memories and the journal are not sealed in their columns:** search by meaning and by word needs the text, and a sealed copy with an open index protects nothing. They stand under row-level security and the Mac's disk encryption; the Health page checks that FileVault is on and warns when it is not. This is said on the page in these words.
3. **Several users means proof, not sign-up.** A test walks every table and proves that one user reaches no row of another, also through runs, files, memories, schedules, alerts, tokens and the vault. Keys, limits and budgets become per user. Users are still made by command. No registration page, no billing, no public address: those are money, law and publishing.
4. **Brokers live in `src/finbuzz/brokers/`, outside everything that runs.** One protocol (`Broker`: `place`, `change`, `cancel`, `orders`, `positions`, `funds`), a **pretend broker** that fills, rejects, half-fills and loses the connection on command, and the order manager of the state machine document: one key for each order, saved before it is sent, compared with the broker's book afterwards, the stop switch asked in the same transaction. Adapters for Zerodha, Upstox, Dhan and Alpaca are written against the brokers' public documents with **a transport that refuses**: the class that would open a connection raises "built, not switched on" and no host of a broker is in the network list. A test of the import graph proves that `web`, `work` and `fetch` cannot import an adapter, and another that `live_trading` stays closed with every record present.
5. **Activation records are real rows.** `activations(feature, user, reason, proof, by, until)`, made only by a command the founder runs. `policy.allows` reads them. For the four features closed by law or money (`live_trading`, `public_paper_trading`, `strategy_marketplace`, `phone_alerts`) a record is necessary and **not** sufficient: the code path also needs a build flag that this build does not set.
6. **Replay for every kind of run,** not only questions: the saved steps are read again and the figures worked out anew; a difference is shown, never smoothed.
7. **A guard for disk and memory:** under 5 GB free or over 85% of memory, background work waits and a warning goes to the inbox.
8. **Proof before the word "ready":** restore from a backup into an empty place (the command of job `base-repair`), fifty runs at once, a week of schedules in one hour by a turned clock, a kill in the middle of every write. Then a fresh session attacks: leaks between users, a way to an order, a secret in a log, a prompt hidden in a file. The result is a list of what is known to be open.

Tables: `migrations/0019_vault.sql` (job `p13-a`), `0021_brokers.sql` (`p13-c`), `0027_users.sql` (`p13-b`).

## Rejected

| Choice | Why not |
|---|---|
| A key file beside the data, as today for files | Who copies `var/` has both |
| HashiCorp Vault, a cloud key service | Another server or money |
| pgcrypto in SQL | The key would travel in each statement and stand in the server's log |
| Sealing memories and the journal | Breaks search, or leaves an open index that tells the same |
| A database for each user | Seven programs' worth of memory on 8 GB; row-level security is proven table by table |
| Broker adapters tried against a broker's test account | Needs an account and keys; Upstox cannot be had now, and a real key is the founder's |
| A switch in settings for live trading | One wrong line would place an order. Record, flag, host and import each stand in the way |
| Registration, billing, hosting | Money, law, publishing: the founder decides |

## Not proven

No adapter has met its broker. The Keychain path works only in a signed-in session of this Mac; the worker started at night without a session falls back to the file. Load figures are of this Mac only.

# ADR-008: One memory service on PostgreSQL, with Obsidian as its readable side

Status: proposed, waiting for approval of [the full plan](../../Plan/Full-Plan.md) (founder direction, 2026-12-20). Recorded by Claude Code.

## Decision

1. PostgreSQL is the only source of truth: records, word search, pgvector, dated links between entities, run checkpoints. Large files sit in a folder, referenced by hash.
2. Eight types share one record shape: type, owner, level, status (checked, user-stated, model view), source, confidence, privacy label, usage rights, dates when true, when published and when received, version. Corrections keep both versions.
3. Every framework, the web app and MCP use the same service. Framework checkpoints hold references and are not a second memory. The Claude SDK's own transcripts on disk are turned off (`CLAUDE_CODE_SKIP_PROMPT_HISTORY`), and deletion is tested across every copy.
   Holdings and results made from them are refused to outside MCP clients.
4. Obsidian is generated from the database. Edits return as proposed changes with the status "user-stated". Conflicts keep both versions. Holdings, account numbers and secrets are never written there.
5. Text from outside can be stored as evidence only. It can never set a preference, rule or permission.
6. The graph is tables and recursive queries behind an interface, so Graphiti or Neo4j can replace it if our tests show a gain.

## Evidence

- Graph search often does worse than simple search on real tasks ([2506.05690](https://arxiv.org/abs/2506.05690)).
- 84.2% of malicious memories persisted across 24 set-ups ([2607.27080](https://arxiv.org/abs/2607.27080)).
- Compaction loses detail even with the best models ([2611.25673](https://arxiv.org/abs/2611.25673)), so limits, approvals and evidence are stored as fields.

## Alternatives

| Option | Why not |
|---|---|
| Mem0, Letta or Zep as the store | Second source of truth; published scores disagree. Their ideas are used |
| Graphiti now | Extra model calls for each note, and its makers warn about small models |
| Obsidian only | No permissions, dates, or safe use by several writers |

## Not verified

Memory and speed of a local embedding model on 8 GB. Search quality on Indian filings.

"""Company & IPO Research. Each module holds the capabilities of one question."""

from finbuzz.services.research import (
    asking,
    company,
    debate,
    diff,
    filings,
    forensic,
    issue_score,
    issues,
    promises,
    promoters,
    reading,
    rules,
    value,
)

__all__ = [
    "asking", "company", "debate", "diff", "filings", "forensic", "issue_score", "issues",
    "promises", "promoters", "reading", "rules", "value",
]  # fmt: skip

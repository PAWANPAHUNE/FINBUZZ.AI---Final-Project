"""Official rule documents you saved, and the page on which a value of the rule book stands."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from pydantic import Field

from finbuzz.core.contracts import SourceRef
from finbuzz.data import rulebook
from finbuzz.data.contracts import DataGap, Rule
from finbuzz.files import sections, store
from finbuzz.harness import numbers
from finbuzz.memory import evidence
from finbuzz.memory.records import Refused
from finbuzz.services.files import SOME_ID, FileInput, open_file
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.research.common import SERVICE, cite
from finbuzz.services.saving import local_day

KIND = "rule"
MOST_SHOWN = 12
_SAID = {ours: phrase for phrase, ours in reversed(rulebook.PHRASES)}
_SAID |= {"fo": "derivative", "delivery": "delivery", "sell": "sale", "buy": "purchase"}


class RuleFileInput(FileInput):
    title: str = Field(
        min_length=5, max_length=200,
        description="What it is, such as SEBI circular on index options",
    )  # fmt: skip
    published_on: date = Field(description="The day it was published, as printed on it")
    link: str = Field(
        "", max_length=500, pattern=r"^(https://\S+)?$", description="Its official web address"
    )


@capability(
    id="research.save_rules", service=SERVICE, title="Save a rule document",
    does="Keeps an official circular, act or notice you saved by hand, in sections with their "
    "pages, so that a value of the rule book can be shown beside its page",
    items=(), writes=True, private=True, slow=True,
    example={"file": SOME_ID, "title": "SEBI circular on index options",
             "published_on": "2024-10-01"},
)  # fmt: skip
def save_rules(ctx: Context, given: RuleFileInput) -> Answer:
    document = open_file(ctx, given)
    if given.published_on > local_day("IN"):
        raise CannotDo("the day it was published lies in the future", "published_on")
    cut = sections.split(document)
    if not cut:
        raise CannotDo("no text was found in this file", "no_text")
    try:
        saved = evidence.add(
            ctx,
            evidence.Document(
                kind=KIND, title=given.title.strip(), link=given.link,
                published_on=given.published_on,
                source=store.source(store.read(ctx.db, ctx.tenant_id, given.file).about),
            ),
            [evidence.Chunk(p.text, p.section, p.page) for p in cut],
        )  # fmt: skip
    except Refused as reason:
        raise CannotDo(str(reason).capitalize(), "memory:refused") from None
    unread = {page for code, page in document.notes if code == "no_text"}
    return Answer(
        headline=f"{given.title.strip()} was {'saved' if saved.new else 'already saved'}."
        + (f" {len(unread)} pages have no text that can be read." if unread else ""),
        facts=[
            Fact(label="Pages with text", value=len({p.page for p in cut})),
            Fact(label="Pages without text", value=len(unread)),
            Fact(label="Id", value=str(saved.id)[:8], how="Use this to delete it from memory"),
        ],
        notes=[*document.said(), "That it is the official document rests on your word."],
        output_class="data", data={"document": str(saved.id), "new": saved.new},
        status="partial" if unread else "ok", reason_code="pages_without_text" if unread else "",
    )  # fmt: skip


class RulePageInput(Given):
    rule: str = Field(
        min_length=3, max_length=80, description="Name in the rule book, such as stt.delivery.buy"
    )
    on: date | None = Field(None, description="The day the rule must apply to. Empty: today")
    words: list[str] = Field(
        [], max_length=5, description="Words the page must hold. Empty: the words of the rule"
    )


@capability(
    id="research.rule_page", service=SERVICE, title="The page behind a rule",
    does="Looks for a value of the rule book in your saved rule documents, and shows the pages "
    "that hold the same figure beside the same words", items=(), private=True,
    example={"rule": "stt.delivery.buy"},
)  # fmt: skip
def rule_page(ctx: Context, given: RulePageInput) -> Answer:
    rule = ctx.data.rule(given.rule, given.on)
    if isinstance(rule.value, bool | str | list):
        raise CannotDo("this rule is not one figure, so its page cannot be found by code",
                       "not_a_figure")  # fmt: skip
    wanted = [w.lower() for w in given.words] or _words(rule.name)
    with ctx.space() as conn:
        held = conn.execute(
            "SELECT d.id, d.title, d.link, d.source, d.ai_process, d.known_from, c.page, "
            "c.section, c.text FROM documents d JOIN chunks c ON c.document_id = d.id "
            "WHERE d.kind = %s AND d.known_from <= %s ORDER BY d.known_from DESC, d.id, c.number",
            (KIND, given.on or local_day("IN")),
        ).fetchall()
    if not held:
        raise DataGap("no_document", "no rule document from before that day is saved. Save the "
                      f"official PDF first: {rule.link}")  # fmt: skip
    found = [(sum(w in _flat(f"{r['section']} {r['text']}") for w in wanted), r) for r in held
             if _holds(r["text"], rule)]  # fmt: skip
    fitting = sorted((x for x in found if x[0] == len(wanted)), key=lambda x: -x[0])[:MOST_SHOWN]
    for _, row in fitting:
        cite(ctx, SourceRef.model_validate(row["source"]), row["ai_process"])
    ctx.own("your saved rule documents")
    facts = [
        Fact(label="Value in the rule book", value=rule.value, unit=rule.unit),
        Fact(label="In force from", value=rule.start or "not known"),
        Fact(label="Pages that fit", value=len(fitting)),
    ]
    searched = f"{len({r['id'] for r in held})} saved documents were searched for the words "
    notes = [
        f"{searched}{', '.join(wanted)}.",
        "Same figure and same words do not prove that the page means this rule. Read it. The mark "
        "in the rule book is not changed by this.",
    ]
    if rule.note:
        notes.append(rule.note)
    if not fitting:
        return Answer(
            headline="No page of your saved documents holds this figure beside these words.",
            facts=facts, notes=notes, output_class="data", market="IN", status="partial",
            reason_code="no_page",
            data={"rule": rule.name, "pages": []},
        )  # fmt: skip
    return Answer(
        headline=f"{len(fitting)} passages hold the same figure beside the same words.",
        facts=facts,
        tables=[Table(
            title="Pages", columns=["Document", "Page", "Section", "Words", "Known from", "Link"],
            rows=[[r["title"], r["page"], r["section"], r["text"], r["known_from"], r["link"]]
                  for _, r in fitting],
        )],
        notes=notes, output_class="data", market="IN",
        data={"rule": rule.name, "pages": [{"document": str(r["id"]), "page": r["page"]}
                                           for _, r in fitting]},
    )  # fmt: skip


def _flat(text: str) -> str:
    return " ".join(text.lower().replace("-", " ").split())


def _words(name: str) -> list[str]:
    """What a document would write for the name of a rule."""
    return [_flat(_SAID.get(p, p.replace("_", " "))) for p in name.split(".")]


def _holds(text: str, rule: Rule) -> bool:
    """The figure in the same unit: 45% is not 45 days."""
    value, percent = Decimal(str(rule.value)), rule.unit.startswith("percent")
    unit = re.match(r"\w+", rule.unit)
    for n in numbers.find(text):
        if n.value != value or (len(n.also) == 2) != percent:
            continue
        after = text[n.end : n.end + 40].lower()
        money = rule.unit.startswith(("INR", "USD")) and not n.plain
        if percent or money or (unit and unit[0].rstrip("s").lower() in after):
            return True
    return False

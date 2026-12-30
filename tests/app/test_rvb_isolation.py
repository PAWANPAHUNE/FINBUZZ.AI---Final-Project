"""Review: another user's data. Every address with an id, every service with an id, every table."""

from __future__ import annotations

import re
from uuid import UUID

import psycopg
import pytest

from finbuzz.files import store as files
from finbuzz.gym import run as gym
from finbuzz.harness import approvals
from finbuzz.services.registry import all_capabilities
from finbuzz.skills import store as skills
from finbuzz.web.spa import NOT_BUILT

from .conftest import HOME, member
from .fake_data import FakeData
from .service_help import run_capability

ORIGIN = {"Origin": HOME}
CANARY = "zebracanary"


@pytest.fixture
def folder(settings, tmp_path):
    files.use(settings.finbuzz_data_dir)
    from finbuzz.memory import places

    if hasattr(places, "use"):
        places.use(settings.finbuzz_data_dir)


@pytest.fixture
def filled(db, founder, settings, owner, client, folder):
    """The founder has one of everything, each with the canary in it."""
    made = {}
    idea = run_capability(
        db,
        founder,
        "journal.new_idea",
        {
            "symbol": "INFY",
            "statement": f"{CANARY} idea",
            "planned_entry": 100,
            "stop": 90,
        },
        data=FakeData(),
    )
    made["idea"] = idea["result"]["payload"]["data"]["id"]
    made["run"] = str(idea["id"])
    note = run_capability(
        db,
        founder,
        "memory.save",
        {"title": f"{CANARY} note", "text": f"{CANARY} I own 100 shares of INFY"},
        data=FakeData(),
    )
    assert note["result"]["payload"], note["reason"]
    made["note"] = str(note["result"]["payload"]["data"]["id"])
    file = files.save(db, founder, f"{CANARY}.csv", f"Symbol,Quantity\n{CANARY},5\n".encode())
    made["file"] = str(file.id)
    made["gym"] = str(gym.start(db, founder, {"task": f"{CANARY} task"}))
    with db.space(founder.tenant_id) as conn:
        made["approval"] = str(
            approvals.request(
                conn, founder.tenant_id, "x", f"{CANARY} yes?", {"a": CANARY}, UUID(made["run"])
            )
        )
    skills.add(db, founder.tenant_id, "zebra-skill", f"{CANARY} line", f"{CANARY} body", "made")
    made["skill"] = "zebra-skill"
    run_capability(
        db,
        founder,
        "risk.set_rule",
        {"rule_id": "zebra-rule", "text": f"{CANARY} rule"},
        data=FakeData(),
    )
    return made


def as_tester(client, settings, email="ravi@example.com"):
    from .conftest import signed_in

    return signed_in(client, settings, email)


def test_no_address_shows_or_changes_what_another_user_has(filled, client, settings, owner):
    ravi = as_tester(client, settings)
    before = _all(owner)
    answers = {}
    for path, methods in client.app.openapi()["paths"].items():
        names = re.findall(r"{(\w+)}", path)
        for one in _filled(path, names, filled):
            for method in methods:
                kwargs = {}
                if method in ("post", "put", "delete"):
                    kwargs = {"headers": ORIGIN}
                    if "/api/" in path:
                        kwargs["json"] = {"yes": True, "good": True, "given": {}}
                    else:
                        kwargs["data"] = {
                            "answer": "yes",
                            "wanted": "model",
                            "good": "yes",
                            "on": "true",
                            "mark": "x",
                        }
                if path == "/sign-out":
                    continue
                reply = ravi.request(method, one, **kwargs)
                answers[(method, one)] = reply.status_code
                assert CANARY not in reply.text, (method, one)
                # A copy in which nobody built the new app says so.
                unbuilt = one.startswith("/app") and reply.text == NOT_BUILT
                assert reply.status_code < 500 or unbuilt, (method, one, reply.text[:300])
    after = _all(owner)
    print(len(answers), "requests", sorted(set(answers.values())))
    assert before == after
    ok = {
        k: v
        for k, v in answers.items()
        if v in (200, 201, 303) and any(filled[n] in k[1] for n in filled)
    }
    print("answered with ids of another user:", ok)


def _filled(path, names, filled):
    if not names:
        return [path]
    ids = {
        "run_id": ["run", "gym"],
        "file_id": ["file"],
        "approval_id": ["approval"],
        "change_id": ["run"],
        "name": ["skill"],
        "key": None,
        "capability_id": None,
    }
    out = []
    values = {n: [] for n in names}
    for n in names:
        if ids.get(n):
            values[n] = [filled[k] for k in ids[n]]
        elif n == "key":
            values[n] = ["N-01"]
        elif n == "capability_id":
            values[n] = ["journal.idea"]
        elif n == "wanted":
            values[n] = ["resume", "cancel"]
        elif n == "version":
            values[n] = ["1"]
        elif n == "workflow_id":
            values[n] = ["none"]
        else:
            values[n] = ["model" if n == "switch" else "yahoo"]
    import itertools

    for combo in itertools.product(*values.values()):
        one = path
        for n, v in zip(values, combo, strict=True):
            one = one.replace("{" + n + "}", v)
        out.append(one)
    return out


def _all(owner):
    """Everything that belongs to the founder, as text."""
    [tenant] = owner.execute(
        "SELECT tenant_id FROM auth.users WHERE email = 'founder@example.com'"
    ).fetchone()
    found = {}
    for (table,) in owner.execute(
        "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' "
        "AND column_name = 'tenant_id'"
    ).fetchall():
        rows = owner.execute(
            f"SELECT to_jsonb(t)::text FROM {table} t WHERE tenant_id = %s ORDER BY 1", (tenant,)
        ).fetchall()
        found[table] = rows
    return found


def test_no_service_reads_or_changes_what_another_user_has(filled, db, settings, owner):
    ravi = member(settings, owner, "ravi@example.com")
    before = _all(owner)
    seen = {}
    for held in all_capabilities().values():
        fields = held.takes.model_fields
        ids = [f for f in fields if f in ("idea", "note", "file", "run", "first", "second")]
        text = [f for f in fields if f in ("name", "query", "question", "text", "about")]
        if not ids and held.id not in (
            "memory.search",
            "memory.map",
            "journal.ideas",
            "journal.results",
            "risk.rules",
            "risk.center",
            "risk.check_log",
            "risk.moves",
            "risk.exposure",
            "studio.skills",
            "studio.skill",
            "studio.review_skill",
            "studio.export_skill",
            "studio.test_skill",
            "memory.export",
            "memory.tidy",
            "gym.find",
            "gym.find_evidence",
            "memory.quality",
        ):
            continue
        given = dict(held.example)
        for f in ids:
            given[f] = {"idea": filled["idea"], "file": filled["file"], "run": filled["run"]}.get(
                f, filled["note"]
            )
        for f in text:
            if held.id.startswith("studio") and f == "name":
                given[f] = filled["skill"]
            elif held.id.startswith("memory"):
                given[f] = CANARY
        if held.id == "journal.write" or held.id == "journal.review":
            given.pop("note", None)
        try:
            got = run_capability(db, ravi, held.id, given, data=FakeData())
        except Exception as error:  # noqa: BLE001
            seen[held.id] = f"raised {type(error).__name__}: {str(error)[:200]}"
            continue
        seen[held.id] = (got["status"], got["reason_code"], got["reason"][:90])
        shown = str(got["result"]) + got["reason"] + str([s["response"] for s in got["steps"]])
        found = shown.count(CANARY)
        own = str(given).count(CANARY)
        assert not found or own, (held.id, shown[:600])
        if own:
            # Its own word may come back. The founder's sentences may not.
            assert not re.search(CANARY + r" (idea|note|I own|line|body|rule|yes|task)", shown), (
                held.id
            )
    for name, what in seen.items():
        print(name, what)
    assert before == _all(owner)


def test_every_table_is_closed_the_same_way(owner):
    rows = owner.execute("""
        SELECT n.nspname, c.relname, c.relrowsecurity, c.relforcerowsecurity,
            (SELECT array_agg(p.polname::text || '|' || p.polcmd::text || '|' ||
                p.polpermissive::text || '|' ||
                coalesce(pg_get_expr(p.polqual, p.polrelid), '') || '|' ||
                coalesce(pg_get_expr(p.polwithcheck, p.polrelid), ''))
             FROM pg_policy p WHERE p.polrelid = c.oid),
            EXISTS (SELECT FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attname = 'tenant_id')
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND n.nspname NOT IN
            ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg_toast%'
        ORDER BY 1, 2""").fetchall()
    right = ["own_space|*|true|(tenant_id = current_tenant())|(tenant_id = current_tenant())"]
    wrong = []
    for schema, table, on, forced, policies, owned in rows:
        if owned and not (on and forced and policies == right) and schema != "auth":
            wrong.append((schema, table, policies))
        if not owned and schema == "public":
            print("no owner column:", table)
    assert wrong == []
    grants = owner.execute("""
        SELECT table_schema, table_name, grantee, string_agg(privilege_type, ',')
        FROM information_schema.role_table_grants
        WHERE grantee IN ('PUBLIC', 'finbuzz_fetcher') OR table_schema = 'auth'
        GROUP BY 1, 2, 3""").fetchall()
    public = [
        g for g in grants if g[2] == "PUBLIC" and g[0] not in ("pg_catalog", "information_schema")
    ]
    fetcher = [g for g in grants if g[2] == "finbuzz_fetcher" and g[0] != "market"]
    auth = [g for g in grants if g[0] == "auth" and g[2] != "finbuzz_owner"]
    assert (public, fetcher, auth) == ([], [], [])


def test_functions_that_run_as_the_owner_are_known(owner):
    rows = owner.execute("""
        SELECT p.oid::regprocedure::text, p.proconfig, array_agg(r.rolname ORDER BY r.rolname)
        FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        JOIN pg_roles r ON r.rolname LIKE 'finbuzz%' AND r.rolname <> 'finbuzz_owner'
            AND has_function_privilege(r.oid, p.oid, 'EXECUTE')
        WHERE p.prosecdef AND n.nspname NOT IN ('pg_catalog', 'information_schema')
        GROUP BY 1, 2 ORDER BY 1""").fetchall()
    for r in rows:
        print(r)
    assert all(any("search_path" in c for c in r[1] or []) for r in rows)


def test_the_worker_and_the_fetcher_cannot_be_the_web_app(settings, owner, founder):
    """What a program that was taken over could do with its own database sign-in."""
    with psycopg.connect(settings.fetcher_url, autocommit=True) as fetch:
        for query in (
            "SELECT * FROM runs",
            "SELECT * FROM files",
            "SELECT * FROM memories",
            "SELECT auth.find_user('founder@example.com')",
            "SET ROLE finbuzz_app",
            "SELECT * FROM auth.take_runs()",
        ):
            with pytest.raises(psycopg.Error):
                fetch.execute(query)
    with psycopg.connect(settings.app_url, autocommit=True) as app:
        for query in (
            "SELECT * FROM auth.take_runs()",
            "SET ROLE finbuzz_worker",
            "UPDATE run_steps SET response = '{}'",
            "DELETE FROM runs",
            "SELECT auth.forget_in_runs('{}', '{}', '{}')",
            "SELECT * FROM market.requests",
        ):
            with pytest.raises(psycopg.Error):
                app.execute(query)

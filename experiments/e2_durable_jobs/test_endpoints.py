import pytest
from endpoints import check_endpoint

GOOD = [
    ("temporal", "localhost:7233"),
    ("temporal", "127.0.0.1:7233"),
    ("dbos", "postgresql://e2@127.0.0.1:55432/e2drive"),
    ("dbos", "postgresql://127.0.0.1:55432/e2drive"),
    ("dbos", "postgresql://[::1]:55432/e2drive"),
]
BAD = [
    ("temporal", "temporal.example.com:7233"),
    ("temporal", "localhost:7233@evil.example:7233"),
    ("temporal", "localhost"),
    ("dbos", "postgresql://localhost:55432/db?host=remote.invalid&password=dummy"),
    ("dbos", "postgresql://e2:secret@127.0.0.1:55432/db"),
    ("dbos", "postgresql://db.example.com:5432/db"),
    ("dbos", "postgresql://127.0.0.1:55432/db#x"),
    ("dbos", "postgresql://127.0.0.1:55432/"),
    ("dbos", "mysql://127.0.0.1:3306/db"),
    ("dbos", "postgresql://127.0.0.1@evil.example:5432/db"),
    ("dbos", "postgresql://127.0.0.1:55432,remote.invalid:5432/db"),
    ("dbos", "postgresql://127.0.0.1,remote.invalid:55432/db"),
    ("dbos", "postgresql://a@b@127.0.0.1:55432/db"),
    ("dbos", "postgresql://127.0.0.1:55432/db/extra"),
    ("dbos", "postgresql://127.0.0.1:/db"),
    ("dbos", "postgresql://127.0.0.1:55432/db;host=x"),
    ("other", "localhost:1"),
]


@pytest.mark.parametrize(("engine", "address"), GOOD)
def test_local_credential_free_endpoints_are_accepted(engine, address):
    check_endpoint(engine, address)


@pytest.mark.parametrize(("engine", "address"), BAD)
def test_remote_credentialed_or_redirecting_endpoints_are_refused(engine, address):
    with pytest.raises(ValueError):
        check_endpoint(engine, address)

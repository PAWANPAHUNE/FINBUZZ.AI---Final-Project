"""Accept only local, credential-free endpoints for the experiments."""

import re

_HOST = r"(127\.0\.0\.1|localhost|\[::1\])"
_PORT = r"[0-9]{1,5}"
TEMPORAL = re.compile(rf"(127\.0\.0\.1|localhost):{_PORT}")
# One complete authority: optional plain user name, exactly one loopback host, one port, one database.
DBOS_URL = re.compile(rf"postgres(ql)?://([A-Za-z0-9_.-]+@)?{_HOST}:{_PORT}/[A-Za-z0-9_.-]+")


def check_endpoint(engine: str, address: str) -> None:
    """Raise ValueError unless `address` is a plain loopback endpoint for `engine`.

    Temporal: `host:port` only. DBOS: `postgresql://[user@]host:port/database` with no password,
    no query string and no parameter that could redirect the connection elsewhere.
    """
    if engine == "temporal":
        if not TEMPORAL.fullmatch(address):
            raise ValueError("Temporal address must be 127.0.0.1:<port> or localhost:<port>")
        return
    if engine != "dbos":
        raise ValueError(f"unknown engine {engine!r}")
    if not DBOS_URL.fullmatch(address):
        raise ValueError(
            "database URL must be postgresql://[user@]<loopback host>:<port>/<database>, "
            "with one host, no password, no query string and no parameters"
        )

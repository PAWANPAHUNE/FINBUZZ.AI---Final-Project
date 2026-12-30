"""Stops every connection that leaves this computer, except to the hosts that are named.

Python reports each connection, name lookup and new program before it happens; raising here cancels
it. Compiled libraries that open their own connections are not seen. The only one used is the
PostgreSQL client, which has a socket on this computer and no network address. A program that is
allowed to start (Claude) makes its own connections.
"""

from __future__ import annotations

import socket
import sys
from collections.abc import Set

LOCAL = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0", "::", "", None})
_CONNECTS = frozenset({"socket.connect", "socket.sendto", "socket.sendmsg"})
_LOOKUPS = frozenset({"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"})
_PROGRAMS = frozenset({"os.system", "os.posix_spawn", "os.exec"})
_installed = False
_hosts: frozenset[str] = frozenset()
_programs: frozenset[str] = frozenset()
# A connection is reported by address, not by name. These are the addresses of allowed names.
_addresses: set[str] = set()


class OutsideCallBlocked(PermissionError):
    """Something tried to reach outside this computer."""


def _check(event: str, args: tuple) -> None:
    if event in _PROGRAMS or (event == "subprocess.Popen" and _program(args) not in _programs):
        raise OutsideCallBlocked(f"starting a program is not allowed: {event}")
    if event in _LOOKUPS:
        host = args[0].decode() if isinstance(args[0], bytes) else args[0]
        allowed = _hosts
    elif event in _CONNECTS and isinstance(args[1], tuple):
        host, allowed = args[1][0], _addresses
    elif event == "socket.getnameinfo":
        host, allowed = args[0][0], _addresses
    else:
        return
    if host not in LOCAL and host not in allowed:
        raise OutsideCallBlocked(f"outside call to {host} is not allowed")


def _program(args: tuple) -> str:
    executable, command = args[0], args[1]
    if executable:
        return str(executable)
    return str(command if isinstance(command, (str, bytes)) else command[0])


def _remember_addresses() -> None:
    look_up = socket.getaddrinfo

    def getaddrinfo(host, *args, **more):
        found = look_up(host, *args, **more)
        if host in _hosts:
            _addresses.update(address[4][0] for address in found)
        return found

    socket.getaddrinfo = getaddrinfo


def block_outside(hosts: Set[str] = frozenset(), programs: Set[str] = frozenset()) -> None:
    """For the rest of this process. The first call decides; nothing can be opened up later."""
    global _installed, _hosts, _programs
    if _installed:
        return
    _hosts, _programs = frozenset(hosts), frozenset(programs)
    if hosts:
        _remember_addresses()
    sys.addaudithook(_check)
    _installed = True

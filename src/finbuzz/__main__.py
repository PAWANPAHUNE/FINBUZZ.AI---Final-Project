"""Commands: `python -m finbuzz setup | add-user EMAIL | set-password EMAIL | serve |
backup FOLDER | restore FOLDER`."""

from __future__ import annotations

import argparse
import fcntl
import getpass
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from finbuzz.core.config import Settings
from finbuzz.core.identity import MIN_PASSWORD, IdentityError, create_user, reset_password
from finbuzz.core.setup import prepare
from finbuzz.files import store

HOST = "127.0.0.1"
PORT = 8000
LOOK_SECONDS = 0.5
RESTART_SECONDS = 5
STOP_SECONDS = 2
END_SECONDS = 20
HELPERS = {"work": "The worker", "fetch": "The fetch program"}


@contextmanager
def database(settings: Settings, serving: bool = False) -> Iterator[None]:
    """The database runs while Finbuzz does. If it was already running, it is left running."""
    started = settings.cluster.start()
    try:
        yield
    finally:
        if started and serving:
            settings.cluster.stop()
        elif started:
            # A Finbuzz that was started meanwhile uses it now.
            with suppress(RuntimeError), only_one(settings):
                settings.cluster.stop()


@contextmanager
def only_one(settings: Settings) -> Iterator[None]:
    """A second Finbuzz would lose its database when the first one stops."""
    with open(settings.finbuzz_data_dir / "serve.lock", "w") as held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Finbuzz is already running, or is still stopping") from None
        yield


def add_user(settings: Settings, email: str) -> None:
    create_user(settings.owner_url, email, _new_password("Password"))
    print("Account made for", email)


def _need_data(settings: Settings) -> None:
    """Otherwise a wrong FINBUZZ_DATA_DIR would make a new, empty Finbuzz there."""
    if not settings.cluster.made:
        raise RuntimeError(f"there is no Finbuzz in {settings.finbuzz_data_dir}")


def set_password(settings: Settings, email: str) -> None:
    reset_password(settings.owner_url, email, _new_password("New password"))
    print("New password set. Every sign-in of", email, "is ended.")


def _new_password(what: str) -> str:
    password = getpass.getpass(f"{what}, at least {MIN_PASSWORD} characters: ")
    if password != getpass.getpass("Again: "):
        raise IdentityError("the two passwords differ")
    return password


def backup(settings: Settings, folder: Path) -> None:
    from finbuzz.files import backup as copies
    from finbuzz.memory.places import places

    _need_data(settings)
    password = _new_password("Password for this backup")
    with database(settings):
        done = copies.backup(settings, folder, password)
    print(f"Backup made and read back: {done}\nKeep its password somewhere else. Without it nobody "
          "can open the backup. The keys in .env are not in it.")  # fmt: skip
    if elsewhere := places().finbuzz_obsidian_dir:
        print(f"Your Obsidian folder {elsewhere} is not in it either. Its notes are, as far as "
              "they were synced.")  # fmt: skip


def restore(settings: Settings, folder: Path) -> None:
    from finbuzz.files import backup as copies

    settings.finbuzz_data_dir.mkdir(parents=True, exist_ok=True)
    with only_one(settings):
        back = copies.restore(settings, folder, getpass.getpass("Password of this backup: "))
        settings.cluster.stop()
    print("Put back:", ", ".join(f"{n} {what}" for what, n in back.counts.items()))
    if back.kept:
        print(f"{len(back.kept)} files were there already and stayed: {', '.join(back.kept[:10])}")
    print("Everybody has to sign in again. Work that was under way waits for you on its page.")


def _stop_once(*_: object) -> None:
    """`uv run` passes a stop on, and a person presses Ctrl-C again. The second must not cut the
    end short: it would leave a program without its parent, which holds the port."""
    for sign in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sign, signal.SIG_IGN)
    sys.exit(0)


def _child(*command: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "finbuzz", *command])


def serve(settings: Settings, port: int) -> int:
    """Three programs: only the worker can reach the models, only `fetch` can reach data hosts."""
    # Fails here with a plain message when there was no setup, or an older one.
    _ = settings.app_url, settings.fetcher_url
    for sign in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sign, _stop_once)
    children: dict[str, subprocess.Popen] = {}
    with only_one(settings), database(settings, serving=True):
        with psycopg.connect(settings.app_url) as conn:
            conn.execute("SELECT FROM runs LIMIT 0")
            store.use(settings.finbuzz_data_dir)
            conn.row_factory = dict_row
            store.need_key(conn)
        try:
            children["web"] = _child("web", "--port", str(port))
            for name in HELPERS:
                children[name] = _child(name)
            print(f"Open http://finbuzz.localhost:{port}  (Ctrl-C stops everything)", flush=True)
            while children["web"].poll() is None:
                for name, title in HELPERS.items():
                    if children[name].poll() is not None:
                        print(f"{title} stopped. Starting it again.", file=sys.stderr, flush=True)
                        time.sleep(RESTART_SECONDS)
                        children[name] = _child(name)
                time.sleep(LOOK_SECONDS)
            return children["web"].returncode
        finally:
            for child in children.values():
                child.terminate()
            for child in children.values():
                try:
                    child.wait(END_SECONDS)
                except subprocess.TimeoutExpired:
                    # A second stop is not heard, so nothing may hang.
                    child.kill()


def web(settings: Settings, port: int) -> int:
    import uvicorn

    from finbuzz.core.logs import clean_logs
    from finbuzz.core.network import block_outside
    from finbuzz.web.app import create_app

    clean_logs()
    block_outside()
    # An open page listens to its run for as long as it is open. Stopping does not wait for it.
    uvicorn.run(
        create_app(settings), host=HOST, port=port, log_level="warning",
        timeout_graceful_shutdown=STOP_SECONDS,
    )  # fmt: skip
    return 0


def work(settings: Settings) -> int:
    from finbuzz.harness.kinds import work_of
    from finbuzz.harness.worker import run_forever

    run_forever(settings, work_of)
    return 0


def fetch(settings: Settings) -> int:
    from finbuzz.data.fetcher import run_forever

    run_forever(settings)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="finbuzz")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="make or update the database")
    commands.add_parser("add-user", help="make an account").add_argument("email")
    commands.add_parser("set-password", help="a new one, if you forgot yours").add_argument("email")
    copy = commands.add_parser("backup", help="copy everything of yours into a folder, encrypted")
    copy.add_argument("folder", type=Path, help="where to put it, best on another disk")
    back = commands.add_parser("restore", help="put a backup back into an empty place")
    back.add_argument("folder", type=Path, help="the folder that backup made")
    for name, text in (("serve", "run Finbuzz on this computer"), ("web", argparse.SUPPRESS)):
        commands.add_parser(name, help=text).add_argument("--port", type=int, default=PORT)
    for name in HELPERS:
        commands.add_parser(name, help=argparse.SUPPRESS)
    args = parser.parse_args()
    settings = Settings()
    try:
        if args.command == "setup":
            with database(settings):
                print("Applied:", ", ".join(prepare(settings)) or "nothing new")
        elif args.command == "add-user":
            with database(settings):
                add_user(settings, args.email)
        elif args.command == "set-password":
            _need_data(settings)
            with database(settings):
                set_password(settings, args.email)
        elif args.command == "backup":
            backup(settings, args.folder)
        elif args.command == "restore":
            restore(settings, args.folder)
        elif args.command == "serve":
            return serve(settings, args.port)
        elif args.command == "web":
            return web(settings, args.port)
        elif args.command == "fetch":
            return fetch(settings)
        else:
            return work(settings)
    except (IdentityError, RuntimeError) as error:
        print(f"Not done: {error}.", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(
            f"The database did not answer. Run: python -m finbuzz setup\n{error}", file=sys.stderr
        )
        return 1
    except OSError as error:
        print(f"Not done: {error}.", file=sys.stderr)  # Such as a full disk.
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

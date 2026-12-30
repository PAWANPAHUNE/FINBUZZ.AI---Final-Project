"""Logs of every program, without keys, questions or answers."""

from __future__ import annotations

import logging
import sys
import traceback

from finbuzz.core.secrets import redact


def clean_logs() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(message)s", stream=sys.stderr)
    logging.setLogRecordFactory(clean_record)


def clean_record(*args, **more) -> logging.LogRecord:
    """No key reaches the log. Of an error it gets the kind and the place, not the message,
    because a message may quote a question or an answer."""
    record = logging.LogRecord(*args, **more)
    record.msg, record.args = redact(record.getMessage()), ()
    if record.exc_info and record.exc_info[0]:
        kind, _, trace = record.exc_info
        places = [f"  {f.filename}:{f.lineno} in {f.name}" for f in traceback.extract_tb(trace)]
        record.exc_info, record.exc_text = None, "\n".join([kind.__name__, *places])
    return record

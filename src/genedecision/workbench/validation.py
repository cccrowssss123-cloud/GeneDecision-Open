"""Small, explicit request boundary shared by local CLI and browser operations."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, AfterValidator


class Problem(ValueError):
    """Only a fixed application code and an optional numeric row are public."""

    def __init__(self, code: str, row: int | None = None):
        self.code = code if re.fullmatch("[A-Z][A-Z0-9_]{1,95}", code) else "INVALID_INPUT"
        self.row = row if type(row) is int and row > 0 else None
        super().__init__(self.code)


def _label(value: str) -> str:
    if not value or value != value.strip() or "\x00" in value:
        raise ValueError("invalid label")
    return value


Label = Annotated[str, Field(max_length=500), AfterValidator(_label)]
Prose = Annotated[str, Field(max_length=32000), AfterValidator(_label)]
Key = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Payload(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dumps(data) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def checksum(data) -> str:
    return digest(dumps(data).encode())


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Problem("DUPLICATE_KEY")
    return obj


def _unsupported(_):
    raise Problem("INVALID_JSON")


def decode(data: bytes):
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_object,
                           parse_constant=_unsupported, parse_float=_unsupported)
        # Validate Unicode before passing any value to the database.
        dumps(value).encode("utf-8")
        return value
    except (ValueError, RecursionError):
        raise Problem("INVALID_JSON") from None

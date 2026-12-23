"""Message text from the shared messages.json; the Rust server embeds the same file."""
from __future__ import annotations

import json
import os
import re


with open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "messages.json"), encoding="utf-8") as _f:
    MESSAGES: dict = json.load(_f)

_PH = re.compile(r"\{([a-z0-9_]+)\}")


def _texts(key: str, local: dict) -> dict:
    """The entry of a rule, or the part of it that the finding's `variant` names."""
    entry = MESSAGES[key]
    return entry.get(local.get("variant"), entry)


def summary(key: str, local: dict) -> str:
    """The one-line 'short' text of a rule, for the check command. It names the pattern and the usual
    fix, and takes values from the finding only, so it reads the same on every interpreter."""
    return _PH.sub(lambda m: str(local.get(m.group(1), m.group(0))), _texts(key, local)["short"])


def render(key: str, facts: dict, local: dict) -> str:
    """Use the 'sized' text only if every placeholder is known; else 'neutral'."""
    values = {k: str(v) for k, v in facts.items()}
    values.update(local)
    msg = _texts(key, local)
    sized = msg.get("sized")
    if sized and all(p in values for p in _PH.findall(sized)):
        return _PH.sub(lambda m: values[m.group(1)], sized)
    return _PH.sub(lambda m: values.get(m.group(1), m.group(0)), msg["neutral"])

"""Rule-based stage 1 questions, used when the model is unavailable or its
answer fails the guardrails twice. Deliberately conservative: they point at
the right place and concept, never at the fix."""

from __future__ import annotations

import re

from .analysis import ErrorReport

_ATTR_RE = re.compile(r"^'(?P<type>[\w.]+)' object has no attribute '(?P<attr>\w+)'")
_MOD_ATTR_RE = re.compile(r"^module '(?P<mod>[\w.]+)' has no attribute '(?P<attr>\w+)'")
_NAME_RE = re.compile(r"^name '(?P<name>\w+)' is not defined")
_IMPORT_HINT_RE = re.compile(r"Did you forget to import '(?P<mod>[\w.]+)'")
_NO_MODULE_RE = re.compile(r"^No module named '(?P<mod>[\w.]+)'")
_CANT_IMPORT_RE = re.compile(r"^cannot import name '(?P<name>\w+)' from '(?P<mod>[\w.]+)'")

_FRIENDLY_TYPE = {
    "str": "a string", "list": "a list", "dict": "a dictionary", "int": "an integer",
    "float": "a float", "tuple": "a tuple", "set": "a set", "bool": "a boolean",
}


def fallback_question(report: ErrorReport) -> str:
    line = f"line {report.line}" if report.line else "the line Python stopped at"
    msg = report.message or ""
    et = report.error_type

    if report.kind == "timeout":
        loop = _first_loop_line(report)
        where = f"the loop on line {loop}" if loop else "each loop in your program"
        return (f"Your program never finished. What should make {where} stop, and does that value "
                "actually change each time around?")
    if et == "AttributeError":
        m = _ATTR_RE.match(msg)
        if m and m.group("type") == "NoneType":
            return (f"On {line}, the value before .{m.group('attr')} turns out to be None. Where did that "
                    "value come from, and does that step actually hand a value back?")
        if m:
            kind = _FRIENDLY_TYPE.get(m.group("type"), f"a {m.group('type')} value")
            return (f"On {line} you use {m.group('attr')} on {kind}. Is {m.group('attr')} actually "
                    f"something that {kind} has?")
        m = _MOD_ATTR_RE.match(msg)
        if m:
            return (f"On {line} you use {m.group('mod')}.{m.group('attr')}. Does the {m.group('mod')} "
                    f"module really contain something called {m.group('attr')}?")
    if et == "ModuleNotFoundError":
        m = _NO_MODULE_RE.match(msg)
        if m:
            mod = m.group("mod")
            return (f"On {line} you import {mod}. Is {mod} a module that comes with Python, and if so, "
                    "is its name spelled exactly the way Python spells it?")
    if et == "ImportError":
        m = _CANT_IMPORT_RE.match(msg)
        if m:
            return (f"On {line} you import {m.group('name')} from {m.group('mod')}. Does the "
                    f"{m.group('mod')} module really contain something called {m.group('name')}?")
        return f"On {line}, what exactly is this import line asking Python to load?"
    if et == "NameError":
        m = _NAME_RE.match(msg)
        if m and _IMPORT_HINT_RE.search(msg):
            n = m.group("name")
            return (f"On {line} you use {n}. Where in your program is {n} imported, and does that "
                    f"happen before {line}?")
        if m:
            n = m.group("name")
            return (f"On {line} you use {n}. Where in your program is {n} created, and is it spelled "
                    "exactly the same there?")
    if et == "UnboundLocalError":
        return (f"On {line} the function reads a variable before giving it a value. Which variable is it, "
                "and where does this function assign to it?")
    if et == "TypeError":
        if "NoneType" in msg:
            return (f"On {line} one of the values is None. Which step was supposed to produce that value, "
                    "and does that step actually hand a value back?")
        return (f"On {line}, what type does each value involved have at that moment, and is each one "
                "the type you expected?")
    if et == "ValueError":
        return f"On {line}, what exactly does the value being converted look like, and can it be read as that type?"
    if et == "IndexError":
        return (f"On {line}, how many items are in the sequence at that moment, and which position "
                "are you asking for?")
    if et == "KeyError":
        return f"On {line}, which keys does the dictionary actually contain at that moment?"
    if et == "ZeroDivisionError":
        return f"On {line}, what value is the number you divide by, and where does that value come from?"
    if et in ("IndentationError", "TabError"):
        return f"Look at the indentation around {line}: which block is each of these lines meant to belong to?"
    if et == "SyntaxError":
        return (f"Python could not read {line}. Compare that line, and the one just above it, with "
                "the shape that kind of statement normally has: is anything missing or extra?")
    if et == "RecursionError":
        return (f"The function called on {line} keeps calling itself. Which value of its input should "
                "make it stop, and is there anything in the function that stops there?")
    return (f"On {line}, what values do the variables used there actually have? Try printing them "
            "just before that line: are they what you expected?")


def _first_loop_line(report: ErrorReport) -> int | None:
    code = report.code or ""
    for i, text in enumerate(code.splitlines(), 1):
        if re.match(r"\s*(while|for)\b", text):
            return i
    return None

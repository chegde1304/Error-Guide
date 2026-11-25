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
    if et == "ValueError" and report.details.get("empty_call"):
        return _empty_iterable_question(report, line, 0)
    if et == "ValueError":
        return f"On {line}, what exactly does the value being converted look like, and can it be read as that type?"
    if et == "IndexError":
        return (f"On {line}, how many items are in the sequence at that moment, and which position "
                "are you asking for?")
    if et == "KeyError":
        return f"On {line}, which keys does the dictionary actually contain at that moment?"
    if et == "ZeroDivisionError":
        return f"On {line}, what value is the number you divide by, and where does that value come from?"
    if et == "OverflowError":
        return (f"On {line}, roughly how big would the result be, and is there a limit to how big a "
                "decimal number can get in Python?")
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


def followup_fallback(report: ErrorReport, turn: int) -> str:
    """A more concrete question for stage 2, used when the model is unavailable or its
    responses fail the checks. `turn` is the follow-up number (1, 2, ...): later turns
    point at something smaller and more specific."""
    line = f"line {report.line}" if report.line else "the line Python stopped at"
    msg = report.message or ""
    et = report.error_type
    text = (report.line_text or "").strip()

    if report.kind == "timeout":
        loop = _first_loop_line(report)
        where = f"line {loop}" if loop else "your loop"
        if turn == 1:
            return (f"Add a print of the loop variable as the first line inside the loop at {where}. "
                    "When you run it, does that value ever change?")
        return f"Which line inside the loop at {where} is supposed to move the loop variable towards the stopping condition?"
    if et == "NameError":
        m = _NAME_RE.match(msg)
        if m:
            n = m.group("name")
            if _IMPORT_HINT_RE.search(msg):
                return f"Before {line}, which lines of your program bring in modules, and is {n} one of them?"
            if turn == 1:
                return (f"Python only knows names that were created before {line} runs. Which line "
                        f"creates something called exactly {n}, letter for letter, including capitals?")
            return f"Look at every name on {line}: which of them is not created anywhere above it in your program?"
    if et == "AttributeError":
        m = _ATTR_RE.match(msg)
        if m and m.group("type") != "NoneType":
            kind = _FRIENDLY_TYPE.get(m.group("type"), f"a {m.group('type')} value")
            return (f"Try running print(dir({m.group('type')})) on its own. Does {m.group('attr')} appear "
                    f"in that list of things {kind} can do?")
        if m:
            return (f"On {line}, add a print of the value just before .{m.group('attr')}. What does it "
                    "print, and which earlier line gave it that value?")
        m = _MOD_ATTR_RE.match(msg)
        if m:
            return (f"Try running print(dir({m.group('mod')})) after the import. Is {m.group('attr')} in "
                    "that list, spelled exactly the same?")
    if et == "ModuleNotFoundError":
        m = _NO_MODULE_RE.match(msg)
        if m:
            return (f"Which modules does your course use, and does {m.group('mod')} on {line} match one of "
                    "them letter for letter?")
    if et == "TypeError" and text:
        return (f"Add a line just before {line} that prints type() of each value used on that line. "
                "Which type is not the one you expected?")
    if et == "ValueError" and report.details.get("empty_call"):
        return _empty_iterable_question(report, line, turn)
    if et == "ValueError":
        return f"Just before {line}, print the value being converted with repr(). What exactly is inside the quotes?"
    if et == "IndexError":
        return (f"Just before {line}, print len() of the sequence and the position you ask for. Is the "
                "position smaller than the length?")
    if et == "KeyError":
        return f"Just before {line}, print the dictionary's keys(). Is the key you ask for in that list, spelled exactly the same?"
    if et == "ZeroDivisionError":
        return f"Just before {line}, print the number you divide by. Which earlier line gave it that value?"
    if et == "OverflowError":
        return (f"Try print(10.0 ** 300) and then print(10.0 ** 400) on their own. Which one works, and "
                f"what does that tell you about the number on {line}?")
    if et in ("SyntaxError", "IndentationError", "TabError"):
        if turn == 1:
            return (f"Read {line} one symbol at a time, and the line just above it. Is every bracket and "
                    "quote that opens also closed, and does it end the way that kind of line should?")
        return f"Compare {line} with a line in your course notes that does the same kind of thing. What is different?"
    if et == "UnboundLocalError":
        return f"Inside the function containing {line}, which line assigns to the variable, and does it come before or after {line}?"
    return (f"Just before {line}, add a print for each variable used on that line. Which printed value is "
            "not what you expected?")


def _empty_iterable_question(report: ErrorReport, line: str, turn: int) -> str:
    """max()/min() got nothing, often because a generator was already used up."""
    d = report.details
    fn, name, used = d["empty_call"], d.get("empty_name"), d.get("used_up_on")
    if not name:
        return f"Just before {line}, print what you give to {fn}(). What's in it at that moment?"
    if not used:
        return f"On {line}, {fn}() finds nothing in {name}. What does {name} contain just before that line runs?"
    if turn == 0:
        return (f"On {line}, {fn}() finds nothing in {name}. What do you think {name} still contains after "
                f"line {used} has already gone through it?")
    if turn == 1:
        return (f"Try putting print(sum({name})) twice in a row straight after line {d['one_pass_line']}. "
                "Do both lines print the same number?")
    return (f"Look at how {name} is made on line {d['one_pass_line']}. Is it a list that keeps its values, "
            "or something that hands them out one at a time?")

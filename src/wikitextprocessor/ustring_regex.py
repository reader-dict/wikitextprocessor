# mw.ustring pattern matching with Python's regex module.
#
# On a wiki, Scribunto runs mw.ustring.find(), match(), gmatch() and gsub()
# with PHP: UstringLibrary.php converts the Lua pattern to a PCRE regex
# (patternToRegex()), and runs it with preg_match() or
# preg_replace_callback().  This module is a port of that code, with the
# regex module instead of PCRE.  It is called from mw_ustring.lua, which
# falls back to Scribunto's pure-Lua ustring library whenever a function
# here raises an exception: invalid patterns (so that the error messages are
# the ones of the Lua library), invalid UTF-8, or anything not supported.
#
# The results follow PHP, like on Wiktionary, and not the pure-Lua library
# when they differ, e.g. "$" also matches before a final newline.
#
# Positions are in code points, starting at 1, like in mw.ustring.

from functools import lru_cache, partial, wraps
from typing import Any, Callable, Optional, Union

import regex

# Classes outside of a set
CHARSETS = {
    "a": r"\p{L}",
    "c": r"\p{Cc}",
    "d": r"\p{Nd}",
    "l": r"\p{Ll}",
    "p": r"\p{P}",
    # PCRE's \p{Xps}: separators, and its horizontal and vertical spaces,
    # which also include U+0085 and U+180E MONGOLIAN VOWEL SEPARATOR
    "s": r"[\p{Z}\t\n\x0b\f\r\x85\u180e]",
    "u": r"\p{Lu}",
    "w": r"[\p{L}\p{Nd}]",
    "x": "[0-9A-Fa-f０-９Ａ-Ｆａ-ｆ]",
    "z": r"\x00",
    "A": r"\P{L}",
    "C": r"\P{Cc}",
    "D": r"\P{Nd}",
    "L": r"\P{Ll}",
    "P": r"\P{P}",
    "S": r"[^\p{Z}\t\n\x0b\f\r\x85\u180e]",
    "U": r"\P{Lu}",
    "W": r"[^\p{L}\p{Nd}]",
    "X": "[^0-9A-Fa-f０-９Ａ-Ｆａ-ｆ]",
    "Z": r"[^\x00]",
}

# Classes inside of a set: in regex's version 1 syntax, a set can contain
# another one, which is simpler than PHP's ranges for the negated classes
BRCHARSETS = {
    **CHARSETS,
    "s": r"\p{Z}\t\n\x0b\f\r\x85\u180e",
    "w": r"\p{L}\p{Nd}",
    "x": "0-9A-Fa-f０-９Ａ-Ｆａ-ｆ",
}

FLAGS = regex.V1 | regex.DOTALL


# PCRE stops a match after too many steps (pcre.backtrack_limit in PHP), and
# Scribunto raises an error.  The regex module can only stop after a time.
TIMEOUT = 1.0


class PatternError(ValueError):
    pass


class BacktrackLimitError(Exception):
    """Raised as a Lua error, without falling back to the pure-Lua library,
    which would take even longer"""


def backtrack_limit(f: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(f)
    def wrapper(*args: Any) -> Any:
        try:
            return f(*args)
        except TimeoutError:
            pattern = args[1] if isinstance(args[0], str) else args[2]
            raise BacktrackLimitError(
                "PCRE backtrack limit reached while matching pattern "
                f"'{pattern}'"
            ) from None

    return wrapper


def quote(c: str) -> str:
    """Escapes a character for a regex, in or out of a set."""
    if c.isascii():
        if c.isalnum():
            return c
        if c < " " or c == "\x7f":
            return f"\\x{ord(c):02x}"
        return "\\" + c
    return c


def bracketed_set(pat: str, i: int, n: int) -> tuple[int, str]:
    """Converts the set starting at pat[i] ("["), returns the index of its
    closing "]" and the regex."""
    re = "["
    i += 1
    if i < n and pat[i] == "^":
        re += "^"
        i += 1
    j = i
    while i < n and (i == j or pat[i] != "]"):
        c = pat[i]
        if c == "%":
            i += 1
            if i >= n:
                break
            re += BRCHARSETS.get(pat[i]) or quote(pat[i])
        elif i + 2 < n and pat[i + 1] == "-" and pat[i + 2] not in "]%":
            # Lua ignores invalid ranges
            if c <= pat[i + 2]:
                re += quote(c) + "-" + quote(pat[i + 2])
            i += 2
        else:
            re += quote(c)
        i += 1
    if i >= n:
        raise PatternError("missing close-bracket")
    re += "]"
    if re == "[]":
        re = "(?:(*FAIL))"
    elif re == "[^]":
        re = "."
    return i, re


@lru_cache(maxsize=1000)
def matches_nul(re: str) -> bool:
    return regex.match(re, "\x00", FLAGS) is not None


@lru_cache(maxsize=1000)
def pattern_to_regex(
    pat: str, anchor: Optional[str]
) -> tuple[Any, tuple[bool, ...]]:
    """Converts a Lua pattern, returns the compiled regex and, for each
    capture, whether it is a position capture.  anchor is what "^" at the
    start of the pattern becomes, None if it is not an anchor."""
    re = ""
    n = len(pat)
    capt: list[bool] = []
    opencapt: list[int] = []
    bct = 0
    i = 0
    while i < n:
        c = pat[i]
        q = False
        if c == "^":
            q = i > 0
            re += "\\^" if anchor is None or q else anchor
        elif c == "$":
            q = i < n - 1
            re += "\\$" if q else "$"
        elif c == "(":
            if i + 1 >= n:
                raise PatternError("unmatched open-paren")
            capt.append(pat[i + 1] == ")")
            re += f"(?<m{len(capt)}>"
            opencapt.append(len(capt))
        elif c == ")":
            if not opencapt:
                raise PatternError("unmatched close-paren")
            opencapt.pop()
            re += ")"
        elif c == "%":
            i += 1
            if i >= n:
                raise PatternError("malformed pattern (ends with '%')")
            c = pat[i]
            if c in CHARSETS:
                re += CHARSETS[c]
                q = True
            elif c == "b":
                if i + 2 >= n:
                    raise PatternError("missing arguments to '%b'")
                d1 = quote(pat[i + 1])
                d2 = quote(pat[i + 2])
                i += 2
                if d1 == d2:
                    re += f"{d1}[^{d1}]*{d1}"
                else:
                    bct += 1
                    re += f"(?<b{bct}>{d1}(?:(?>[^{d1}{d2}]+)|(?&b{bct}))*{d2})"
            elif c == "f":
                i += 1
                if i >= n or pat[i] != "[":
                    raise PatternError("missing '[' after %f in pattern")
                i, re2 = bracketed_set(pat, i, n)
                # %f considers the beginning and the end of the string as \0
                if matches_nul(re2):
                    re += f"(?<!^)(?<!{re2})(?={re2}|$)"
                else:
                    re += f"(?<!{re2})(?={re2})"
            elif "0" <= c <= "9":
                k = ord(c) - 0x30
                if k == 0 or k > len(capt) or k in opencapt:
                    raise PatternError(f"invalid capture index %{k}")
                re += f"(?P=m{k})"
            else:
                re += quote(c)
                q = True
        elif c == "[":
            i, re2 = bracketed_set(pat, i, n)
            re += re2
            q = True
        elif c == "]":
            raise PatternError("unmatched close-bracket")
        elif c == ".":
            re += "."
            q = True
        else:
            re += quote(c)
            q = True
        if q and i + 1 < n:
            nc = pat[i + 1]
            if nc in "*+?":
                re += nc
                i += 1
            elif nc == "-":
                re += "*?"
                i += 1
        i += 1
    if opencapt:
        raise PatternError("unclosed capture")
    return regex.compile(re, FLAGS), tuple(capt)


def captures(m: Any, capt: tuple[bool, ...]) -> list[Union[str, int]]:
    # The groups of %b are numbered too: use the names of the captures
    return [
        m.start(f"m{k}") + 1 if pos else m.group(f"m{k}")
        for k, pos in enumerate(capt, 1)
    ]


def start_offset(s: str, init: Optional[int]) -> int:
    """The 0-based offset to start matching, from find()'s init."""
    if init is None:
        return 0
    n = len(s)
    if init < 0:
        init = n + init + 1
    elif init > n + 1:
        init = n + 1
    return init - 1 if init > 1 else 0


@backtrack_limit
def ustring_find(
    s: str, pattern: str, init: Optional[int], plain: Optional[bool]
) -> tuple[Optional[Union[str, int]], ...]:
    offset = start_offset(s, init)
    if plain:
        if pattern == "":
            return offset + 1, offset
        i = s.find(pattern, offset)
        if i < 0:
            return (None,)
        return i + 1, i + len(pattern)
    re, capt = pattern_to_regex(pattern, r"\G")
    m = re.search(s, offset, timeout=TIMEOUT)
    if m is None:
        return (None,)
    return m.start() + 1, m.end(), *captures(m, capt)


@backtrack_limit
def ustring_match(
    s: str, pattern: str, init: Optional[int]
) -> tuple[Optional[Union[str, int]], ...]:
    re, capt = pattern_to_regex(pattern, r"\G")
    m = re.search(s, start_offset(s, init), timeout=TIMEOUT)
    if m is None:
        return (None,)
    if capt:
        return tuple(captures(m, capt))
    return (m.group(),)


@backtrack_limit
def ustring_gmatch(lua: Any, s: str, pattern: str) -> Any:
    """All the values that gmatch() iterates on, in a Lua table: the number
    of values for each match, then the values."""
    re, capt = pattern_to_regex(pattern, None)
    values: list[Union[str, int]] = [len(capt) or 1]
    for m in re.finditer(s, timeout=TIMEOUT):
        if capt:
            values.extend(captures(m, capt))
        else:
            values.append(m.group())
    return lua.table_from(values)


@lru_cache(maxsize=1000)
def replacement(repl: str) -> tuple[Union[str, int], ...]:
    """Splits a replacement string: strings, and capture numbers for %0-%9"""
    parts: list[Union[str, int]] = []
    last = 0
    for m in regex.finditer(r"%([%0-9])", repl):
        if m.start() > last:
            parts.append(repl[last : m.start()])
        x = m.group(1)
        parts.append("%" if x == "%" else ord(x) - 0x30)
        last = m.end()
    if last < len(repl):
        parts.append(repl[last:])
    return tuple(parts)


@backtrack_limit
def ustring_gsub(
    s: str, pattern: str, repl: str, n: Optional[int]
) -> tuple[str, int]:
    """gsub() with a string replacement"""
    if n is not None and n < 1:
        return s, 0
    re, capt = pattern_to_regex(pattern, "^")
    parts = replacement(repl)
    if all(isinstance(p, str) for p in parts):
        value = "".join(parts)  # type: ignore[arg-type]
        return re.subn(lambda m: value, s, count=n or 0, timeout=TIMEOUT)

    def expand(m: Any) -> str:
        values = captures(m, capt)
        out = []
        for p in parts:
            if isinstance(p, str):
                out.append(p)
            elif p == 0:
                out.append(m.group())
            elif p <= len(values):
                out.append(str(values[p - 1]))
            elif p == 1:
                # Undocumented Lua behavior: the whole match
                out.append(m.group())
            else:
                raise PatternError(
                    f"invalid capture index %{p} in replacement string"
                )
        return "".join(out)

    return re.subn(expand, s, count=n or 0, timeout=TIMEOUT)


@backtrack_limit
def ustring_gsub_matches(
    lua: Any, s: str, pattern: str, n: Optional[int]
) -> Any:
    """The matches of gsub() for a function or table replacement, which
    mw_ustring.lua calls: a Lua table with the number of values for each
    match, then for each match the text before it, the whole match and the
    captures, then the rest of the string."""
    re, capt = pattern_to_regex(pattern, "^")
    values: list[Union[str, int]] = [len(capt)]
    last = 0
    for k, m in enumerate(re.finditer(s, timeout=TIMEOUT)):
        if n is not None and k >= n:
            break
        values.append(s[last : m.start()])
        values.append(m.group())
        values.extend(captures(m, capt))
        last = m.end()
    values.append(s[last:])
    return lua.table_from(values)


def lua_functions(lua: Any) -> dict[str, Callable[..., Any]]:
    return {
        "mw_ustring_find_python": ustring_find,
        "mw_ustring_match_python": ustring_match,
        "mw_ustring_gmatch_python": partial(ustring_gmatch, lua),
        "mw_ustring_gsub_python": ustring_gsub,
        "mw_ustring_gsub_matches_python": partial(ustring_gsub_matches, lua),
    }

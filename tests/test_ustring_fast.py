from unittest import TestCase
from unittest.mock import patch

# Compares the fast paths of mw.ustring (mw_ustring.lua) with Scribunto's
# original functions, still available as require("ustring:ustring"), on
# random strings, patterns, indexes and replacements.  The functions that run
# in Python are tested in test_ustring_regex.py.
FUZZ_MODULE = r"""
local export = {}

local function pack(...)
    return { n = select("#", ...), ... }
end

-- Trailing nils are not significant: the original functions sometimes
-- return nothing and sometimes an explicit nil
local function same(a, b)
    local na, nb = a.n, b.n
    while na > 0 and a[na] == nil do na = na - 1 end
    while nb > 0 and b[nb] == nil do nb = nb - 1 end
    if na ~= nb then
        return false
    end
    for i = 1, na do
        if a[i] ~= b[i] then
            return false
        end
    end
    return true
end

local function show(t)
    local r = {}
    for i = 1, t.n do
        r[#r + 1] = type(t[i]) == "string" and string.format("%q", t[i])
            or tostring(t[i])
    end
    return table.concat(r, ", ")
end

local TEXT = {
    ascii = { "a", "b", "A", "Z", " ", "1", "-", ".", "$", "^", "\t", "\n",
              "{", "+", "}", "(", ")", "%", "_" },
    utf8 = { "a", "b", "A", " ", "1", "-", ".", "é", "ç", "İ", "ё", "Ж",
             "\204\129", "\t", "\n", "{", "+", "}", "日" },
}

local PATTERN_PARTS = {
    "a", "b", "x", "é", "İ", "ё", "\204\129", "%{", "%+", "%}", "%-", "%%",
    "%.", "%a", "%A", "%d", "%D", "%s", "%S", "%w", "%W", "%l", "%u", "%x",
    "%c", "%p", "%P", ".", "*", "+", "-", "?", "^", "$", "[abc]", "[^a]",
    "[%d_]", "[a-c]", "[]]", "[^]a]", "[%a%-]", "(", ")", "()", "%b()",
    "%f[%w]", "%1",
}

local TRIM = "^[\r\n\t\f ]*(.-)[\r\n\t\f ]*$"

local function random_string(chars, max_length)
    local t = {}
    for _ = 1, math.random(0, max_length) do
        t[#t + 1] = chars[math.random(1, #chars)]
    end
    return table.concat(t)
end

local function random_pattern()
    if math.random(1, 6) == 1 then
        return TRIM
    end
    local t = {}
    for _ = 1, math.random(1, 4) do
        t[#t + 1] = PATTERN_PARTS[math.random(1, #PATTERN_PARTS)]
    end
    return table.concat(t)
end

local function braces(x)
    return x and "{" .. x .. "}"
end

function export.fuzz(frame)
    local fast = mw.ustring
    local slow = require("ustring:ustring")
    if fast == slow or fast.gsub == slow.gsub then
        return "mw.ustring has no fast paths"
    end
    local text = TEXT[frame.args[1]]
    local iterations = tonumber(frame.args[2])
    math.randomseed(tonumber(frame.args[3]))

    local errors = {}
    local function check(name, args, f, ...)
        local a = pack(pcall(fast[f], ...))
        local b = pack(pcall(slow[f], ...))
        -- Both failing is fine: the error messages may differ
        if not (a[1] == false and b[1] == false) and not same(a, b) then
            if #errors < 10 then
                errors[#errors + 1] = name .. "(" .. show(pack(...)) .. "): "
                    .. show(a) .. " ~= " .. show(b)
            end
        end
    end

    for _ = 1, iterations do
        local s = random_string(text, 12)
        local pattern = random_pattern()
        local i, j = math.random(-15, 15), math.random(-15, 15)
        local init = math.random(1, 3) > 1 and math.random(-3, 15) or nil
        local n = math.random(1, 3) > 1 and math.random(0, 3) or nil
        check("len", nil, "len", s)
        check("sub", nil, "sub", s, i, j)
        check("sub", nil, "sub", s, i)
        check("sub", nil, "sub", s, i + 0.5, j)
        check("upper", nil, "upper", s)
        check("lower", nil, "lower", s)
        check("find", nil, "find", s, pattern, init)
        check("find", nil, "find", s, pattern, init, true)
        check("match", nil, "match", s, pattern, init)
        check("gsub", nil, "gsub", s, pattern, "<%0>", n)
        check("gsub", nil, "gsub", s, pattern, "%1", n)
        check("gsub", nil, "gsub", s, pattern, braces, n)
        check("gsub", nil, "gsub", s, pattern, { a = "A", ["é"] = false }, n)
    end
    return #errors == 0 and "ok" or table.concat(errors, "\n")
end

return export
"""


class TestUstringFast(TestCase):
    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()
        self.wtp.add_page("Module:fuzz", 828, FUZZ_MODULE, model="Scribunto")
        self.wtp.start_page("test")
        # Without the functions that run in Python (ustring_regex.py), which
        # follow PHP when it differs from the original functions
        self.no_python = patch(
            "wikitextprocessor.ustring_regex.lua_functions", return_value={}
        )
        self.no_python.start()

    def tearDown(self):
        self.no_python.stop()
        self.wtp.close_db_conn()

    def fuzz(self, text: str, seed: int) -> None:
        self.assertEqual(
            self.wtp.expand(f"{{{{#invoke:fuzz|fuzz|{text}|3000|{seed}}}}}"),
            "ok",
        )

    def test_fuzz_ascii(self):
        for seed in range(1, 4):
            with self.subTest(seed=seed):
                self.fuzz("ascii", seed)

    def test_fuzz_utf8(self):
        for seed in range(1, 4):
            with self.subTest(seed=seed):
                self.fuzz("utf8", seed)

    def test_examples(self):
        self.wtp.add_page(
            "Module:test",
            828,
            """
            local export = {}
            function export.test()
              local u = mw.ustring
              return table.concat({
                u.len("abc"), u.len("éte"), u.sub("abcdef", -3, 5),
                u.sub("élan", 2), u.upper("ab"), u.upper("éa"),
                u.lower("İA"), (u.find("a+b", "+", 1, true)),
                u.match("key=val", "(%w+)=(%w+)"),
                (u.gsub("a.b", "%p", "_")), (u.gsub("çaça", "ç", "c")),
                mw.text.trim("  çé \\n"), (u.gsub("abc", "x*", "-")),
              }, "|")
            end
            return export
            """,
            model="Scribunto",
        )
        self.assertEqual(
            self.wtp.expand("{{#invoke:test|test}}"),
            "3|3|de|lan|AB|ÉA|ia|2|key|a_b|caca|çé|-a-b-c-",
        )

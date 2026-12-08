from unittest import TestCase

# Compares mw.ustring.find(), match(), gmatch() and gsub(), which run in
# Python (ustring_regex.py), with Scribunto's original functions, on random
# calls where PHP and the original functions agree: patterns that cannot
# match an empty string, starting positions in the string, no "\n" before
# "$", no back-reference to a position capture.
COMPARE_MODULE = r"""
local export = {}

local function pack(...)
    return { n = select("#", ...), ... }
end

-- Trailing nils are not significant: the original functions sometimes
-- return nothing and sometimes an explicit nil
local function show(t)
    local n = t.n
    while n > 0 and t[n] == nil do n = n - 1 end
    local r = {}
    for i = 1, n do
        r[i] = type(t[i]) == "string" and string.format("%q", t[i])
            or tostring(t[i])
    end
    return table.concat(r, ", ")
end

local CHARS = { "a", "b", "A", " ", "1", "-", "'", "é", "ā", "ǒ", "ё", "Ж",
                "\204\129", "日", "(", ")", "[", "]", "%", ".", "\t", "０",
                "Ａ", "^", "$", "\225\160\142", "\194\133" }
local ITEMS = { "a", "b", "é", "ё", ".", "%a", "%A", "%w", "%W", "%s", "%S",
                "%d", "%D", "%l", "%u", "%p", "%P", "%x", "%X", "%c", "[aé]",
                "[^aé]", "[a-z]", "[%w']", "[^%W]", "[%s%p]", "[^%s]",
                "[%x]", "[^%X]", "[%a-]", "[]a]", "[^]a]", "%(", "%.", "%%",
                "%-", "'", " ", "ā", "%b()", "%b''" }

local function random_pattern()
    local t = {}
    if math.random(1, 4) == 1 then
        t[1] = "^"
    end
    local open = false
    for _ = 1, math.random(1, 4) do
        local r = math.random(1, 8)
        if r == 1 and not open then
            t[#t + 1] = "("
            open = true
        elseif r == 2 and open then
            t[#t + 1] = ")"
            open = false
        elseif r == 3 then
            t[#t + 1] = "()"
        end
        t[#t + 1] = ITEMS[math.random(1, #ITEMS)]
            .. (math.random(1, 4) == 1 and "+" or "")
    end
    if open then
        t[#t + 1] = ")"
    end
    if math.random(1, 5) == 1 then
        t[#t + 1] = "$"
    end
    return table.concat(t)
end

local REPLS = { "'%1", "", "<%0>", "%2%1", "%%", "x", 3 }

function export.compare(frame)
    local u = mw.ustring
    local slow = require("ustring:ustring")
    math.randomseed(tonumber(frame.args[2]))

    local errors = {}
    local function check(f, ...)
        local a = pack(pcall(u[f], ...))
        local b = pack(pcall(slow[f], ...))
        -- Both failing is fine: the error messages may differ
        if not (a[1] == false and b[1] == false) and show(a) ~= show(b) then
            if #errors < 10 then
                errors[#errors + 1] = f .. "(" .. show(pack(...)) .. "): "
                    .. show(a) .. " ~= " .. show(b)
            end
        end
    end
    local function all(f, s, pattern)
        local ok, it = pcall(f, s, pattern)
        if not ok then
            return false
        end
        local r = {}
        for v in function() return show(pack(it())) end do
            if v == "" then break end
            r[#r + 1] = v
        end
        return table.concat(r, "; ")
    end
    local function braces(x, y)
        return "{" .. tostring(x) .. tostring(y) .. "}"
    end

    for _ = 1, tonumber(frame.args[1]) do
        local t = {}
        for _ = 1, math.random(0, 12) do
            t[#t + 1] = CHARS[math.random(1, #CHARS)]
        end
        local s = table.concat(t)
        local pattern = random_pattern()
        local init = math.random(1, 2) == 1
            and math.random(1, u.len(s) + 1) or nil
        local n = math.random(1, 3) == 1 and math.random(0, 2) or nil
        check("find", s, pattern, init)
        check("find", s, pattern, init, true)
        check("match", s, pattern, init)
        check("gsub", s, pattern, REPLS[math.random(1, #REPLS)], n)
        check("gsub", s, pattern, braces, n)
        check("gsub", s, pattern, { a = "A", ["é"] = 1, ["("] = "<" }, n)
        local a, b = all(u.gmatch, s, pattern), all(slow.gmatch, s, pattern)
        if a ~= b and #errors < 10 then
            errors[#errors + 1] = "gmatch(" .. string.format("%q", s) .. ", "
                .. string.format("%q", pattern) .. "): " .. tostring(a)
                .. " ~= " .. tostring(b)
        end
    end
    return #errors == 0 and "ok" or table.concat(errors, "\n")
end

-- Counts the calls of the original functions made by mw.ustring
function export.count(frame)
    local u = mw.ustring
    local slow = require("ustring:ustring")
    local names = { "find", "match", "gmatch", "gsub" }
    local orig = {}
    local calls = 0
    for _, name in ipairs(names) do
        orig[name] = slow[name]
        slow[name] = function(...)
            calls = calls + 1
            return orig[name](...)
        end
    end
    local results = {}
    local ok, err = pcall(function()
        u.find("ǎi", "(%a)")
        u.match("ǎi", "^(%a)")
        u.gmatch("ǎi", "%a")
        u.gsub("ǎi", "^([āǎ])", "'%1")
        u.gsub("ǎi", "%a", function(x) return x end)
        u.gsub("ǎi", "%a", { ["ǎ"] = "a" })
        results[#results + 1] = calls
        -- Invalid patterns
        pcall(u.find, "ǎi", "[")
        pcall(u.match, "ǎi", "(")
        pcall(u.gmatch, "ǎi", "%")
        pcall(u.gsub, "ǎi", "[", "")
        -- Invalid UTF-8
        pcall(u.find, "\255ǎ", "ǎ.")
        results[#results + 1] = calls
    end)
    for _, name in ipairs(names) do
        slow[name] = orig[name]
    end
    if not ok then
        error(err)
    end
    return table.concat(results, " ")
end

return export
"""


class TestUstringRegex(TestCase):
    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()
        self.wtp.add_page(
            "Module:compare", 828, COMPARE_MODULE, model="Scribunto"
        )
        self.wtp.start_page("test")

    def tearDown(self):
        self.wtp.close_db_conn()

    def test_same_results(self):
        for seed in range(1, 4):
            with self.subTest(seed=seed):
                self.assertEqual(
                    self.wtp.expand(
                        f"{{{{#invoke:compare|compare|3000|{seed}}}}}"
                    ),
                    "ok",
                )

    def test_python_calls(self):
        # Valid calls do not use the original functions, invalid patterns
        # and invalid UTF-8 do
        self.assertEqual(self.wtp.expand("{{#invoke:compare|count}}"), "0 5")

    def test_php_results(self):
        # Where PHP differs from the original functions, like on Wiktionary
        from wikitextprocessor.ustring_regex import (
            ustring_find,
            ustring_gsub,
            ustring_match,
        )

        # A negative starting position counts from the end
        self.assertEqual(ustring_find("aéa", "a", -1, None), (3, 3))
        self.assertEqual(ustring_match("aéa", "[aé]+", -2), ("éa",))
        # Past the end
        self.assertEqual(ustring_match("b", "b", 9), (None,))
        # "$" also matches before a final newline
        self.assertEqual(ustring_find("é\n", "é$", None, None), (1, 1))
        # An empty match after a non-empty one
        self.assertEqual(ustring_gsub("abc", "b*", "-", None), ("-a--c-", 4))
        self.assertEqual(ustring_gsub("ab", ".-", "-", None), ("-----", 5))

    def test_patterns(self):
        from wikitextprocessor.ustring_regex import (
            ustring_find,
            ustring_gsub,
            ustring_match,
        )

        self.assertEqual(ustring_find("x(ǎ(b)c)y", "%b()", None, None), (2, 8))
        self.assertEqual(ustring_find("x'ǎ'y", "%b''", None, None), (2, 4))
        self.assertEqual(
            ustring_gsub("hello wörld", "%f[%w]%w+", "X", None), ("X X", 2)
        )
        self.assertEqual(ustring_gsub("ǎbc", "()b", "%1", None), ("ǎ2c", 1))
        # Position captures after %b
        self.assertEqual(ustring_match("ǎ(b)c", "%b()()", None), (5,))
        self.assertEqual(ustring_match("ǎǎ-ǒ", "(ǎ)%1", None), ("ǎ",))
        self.assertEqual(ustring_match("Ａ1f", "%x+", None), ("Ａ1f",))
        self.assertEqual(ustring_match("a b", "%s", None), (" ",))
        # Like PCRE and the original functions: U+180E and U+0085 too
        self.assertEqual(
            ustring_match("ǎ\u180e\x85", "%s+", None), ("\u180e\x85",)
        )
        self.assertEqual(ustring_match("ǎ\u180e", "[^%s]+", None), ("ǎ",))
        self.assertEqual(ustring_match("\u180eǎ", "%S", None), ("ǎ",))
        self.assertEqual(ustring_match("a,b", "[^%W]+$", None), ("b",))
        self.assertEqual(ustring_match("a-b", "[%a-]+", None), ("a-b",))
        self.assertEqual(ustring_match("z", "[z-a]", None), (None,))
        self.assertEqual(ustring_match("a^", "a^", None), ("a^",))
        self.assertEqual(ustring_match("a$b", "a$b", None), ("a$b",))
        self.assertEqual(ustring_gsub("a.b", "%.", "%%", None), ("a%b", 1))
        self.assertEqual(ustring_gsub("ǎb", "ǎ", "<%1>", None), ("<ǎ>b", 1))
        with self.assertRaises(ValueError):
            ustring_gsub("ǎb", "(ǎ)", "%2", None)
        for pattern in ("[a", "(", "%", "a)", "%b(", "%f", "(()%1"):
            with self.subTest(pattern=pattern), self.assertRaises(ValueError):
                ustring_find("ǎb", pattern, None, None)

    def test_lua(self):
        self.wtp.add_page(
            "Module:examples",
            828,
            r"""
            local export = {}
            function export.f()
              local u = mw.ustring
              local r = {}
              local function add(...)
                local t = { n = select("#", ...), ... }
                for i = 1, t.n do
                  t[i] = tostring(t[i])
                end
                r[#r + 1] = table.concat(t, ",", 1, t.n)
              end
              local g = {}
              for a, b in u.gmatch("ǎ=1, ǒ=2", "(%a)=(%d)") do
                g[#g + 1] = a .. b
              end
              add(table.concat(g, ";"))
              add(u.gsub("ǎi ǒu", "%a+", function(x)
                return "<" .. x .. ">"
              end))
              add(u.gsub("ǎi ǒu", "%a", { ["ǎ"] = "a", ["u"] = 1 }))
              add(u.gsub("ǎi ǒu", "(%a)(%a)", function(x, y)
                return y .. x
              end, 1))
              add(select(2, pcall(u.gsub, "ǎi", "%a", { ["ǎ"] = true })))
              add(u.find("ǎb", "b", 1, true))
              add(u.match("ǎb", "x"))
              return table.concat(r, "|")
            end
            return export
            """,
            model="Scribunto",
        )
        self.assertEqual(
            self.wtp.expand("{{#invoke:examples|f}}"),
            "ǎ1;ǒ2|<ǎi> <ǒu>,2|ai ǒ1,4|iǎ ǒu,1"
            "|invalid replacement value (a boolean)"
            "|2,2|nil",
        )

    def test_backtrack_limit(self):
        # Like PCRE, a match that takes too long raises an error, without
        # running the pure-Lua function
        from unittest.mock import patch

        self.wtp.add_page(
            "Module:slow",
            828,
            r"""
            local export = {}
            function export.f()
              local s = string.rep("ā", 150) .. "1ā"
              local ok, err = pcall(mw.ustring.find, s,
                                    "^(.-)(.-)(.-)(.-)(.-)%d$")
              return tostring(ok) .. ": " .. tostring(err)
            end
            return export
            """,
            model="Scribunto",
        )
        with patch("wikitextprocessor.ustring_regex.TIMEOUT", 0.05):
            self.assertEqual(
                self.wtp.expand("{{#invoke:slow|f}}"),
                "false: PCRE backtrack limit reached while matching pattern"
                " '^(.-)(.-)(.-)(.-)(.-)%d$'",
            )

    def test_gsub_cache(self):
        # The same gsub() with a string replacement calls Python once, on
        # short strings, without a maximum number of replacements.  The
        # cache is emptied when full, and errors are not kept.
        from unittest.mock import patch

        from wikitextprocessor import ustring_regex

        self.wtp.add_page(
            "Module:cache",
            828,
            r"""
            local export = {}
            function export.f()
              local u = mw.ustring
              local r = {}
              local function add(a, b)
                r[#r + 1] = tostring(a) .. "/" .. tostring(b)
              end
              local long = string.rep("ǎ", 200)
              for _ = 1, 3 do
                add(u.gsub("ǎi", "^([āǎ])", "'%1"))
                add(u.gsub("ǎi", "^([āǎ])", 7))
                add(u.gsub("ǎi", "^([āǎ])", "'%1", 1))
                add(u.gsub("ǎi", "^([āǎ])", function(x) return x end))
                add(u.gsub(long, "[ǎ]+", "a"))
                add((pcall(u.gsub, "ǎi", "(%a", "x")))
              end
              -- More calls than the size of the cache
              for i = 1, 2500 do
                u.gsub("ǎ" .. i, "[ǎ]", "a")
              end
              add(u.gsub("ǎi", "^([āǎ])", "'%1"))
              return table.concat(r, " ")
            end
            return export
            """,
            model="Scribunto",
        )
        calls = []
        orig = ustring_regex.ustring_gsub

        def counted(*args):
            calls.append(args[1])
            return orig(*args)

        with patch.object(ustring_regex, "ustring_gsub", counted):
            results = self.wtp.expand("{{#invoke:cache|f}}").split(" ")
        self.assertEqual(
            results[:6],
            ["'ǎi/1", "7i/1", "'ǎi/1", "ǎi/1", "a/1", "false/nil"],
        )
        self.assertEqual(results[6:18], results[:6] * 2)
        self.assertEqual(results[18], "'ǎi/1")
        self.assertEqual(
            [p for p in calls if p != "[ǎ]"],
            ["^([āǎ])"] * 2  # string and number replacements
            + ["^([āǎ])", "[ǎ]+", "(%a"] * 3  # n, long string, error
            + ["^([āǎ])"],  # after the cache is emptied
        )

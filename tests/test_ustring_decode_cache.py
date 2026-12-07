from unittest import TestCase

from wikitextprocessor.luaexec import LUA_DIR, lua_loader

USTRING_PATH = (
    "mediawiki-extensions-Scribunto/includes/Engines/LuaCommon/lualib"
    "/ustring/ustring.lua"
)

# Compares Scribunto's ustring.lua, with the decode cache, with the original
# file, loaded from a page, on random calls.  The strings come from a
# small pool, so that the same strings are decoded many times, and the cache
# is emptied several times.
COMPARE_MODULE = r"""
local export = {}

local function pack(...)
    return { n = select("#", ...), ... }
end

local function same(a, b)
    if a.n ~= b.n then
        return false
    end
    for i = 1, a.n do
        if a[i] ~= b[i] then
            return false
        end
    end
    return true
end

local CHARS = { "a", "b", "A", " ", "1", "-", ".", "é", "ç", "İ", "ё", "Ж",
                "\204\129", "日", "\255" }
local PATTERNS = { "a", "é", "%a+", "(%W)", "[^ё]", ".", "[%s%p]", "()ж",
                   "^(.-)$", "%f[%w]", "ё*" }

function export.compare(frame)
    local fast = require("ustring:ustring")
    local slow = require("Module:ustring orig")
    local iterations = tonumber(frame.args[1])
    math.randomseed(tonumber(frame.args[2]))

    local pool = {}
    for i = 1, 300 do
        local t = {}
        for _ = 1, math.random(0, 10) do
            t[#t + 1] = CHARS[math.random(1, #CHARS)]
        end
        pool[i] = table.concat(t)
    end
    -- More than the size of the cache
    for i = 1, 2500 do
        pool[#pool + 1] = "ж" .. i
    end

    local errors = {}
    local function check(f, ...)
        local a = pack(pcall(fast[f], ...))
        local b = pack(pcall(slow[f], ...))
        if not (a[1] == false and b[1] == false) and not same(a, b) then
            if #errors < 10 then
                errors[#errors + 1] = f .. "(" .. table.concat(
                    { ... }, ", ") .. ")"
            end
        end
    end

    for _ = 1, iterations do
        local s = pool[math.random(1, math.random(1, 3) == 1 and #pool or 300)]
        local p = PATTERNS[math.random(1, #PATTERNS)]
        local i, j = math.random(-12, 12), math.random(-12, 12)
        check("len", s)
        check("sub", s, i, j)
        check("codepoint", s, i, j)
        check("find", s, p, i)
        check("match", s, p)
        check("gsub", s, p, "<%0>")
        check("gsub", s, "ж", "%%")
        check("upper", s)
        check("isutf8", s)
        check("toNFC", s)
    end
    return #errors == 0 and "ok" or table.concat(errors, "\n")
end

return export
"""


class TestUstringDecodeCache(TestCase):
    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()

    def tearDown(self):
        self.wtp.close_db_conn()

    def test_patched(self):
        data = lua_loader(self.wtp, "ustring:ustring")
        self.assertIn("local function utf8_explode_raw( s )", data)
        self.assertIn("explode_cache[s] = ret", data)

    def test_same_results(self):
        original = (LUA_DIR / USTRING_PATH).read_text(encoding="utf-8")
        self.wtp.add_page(
            "Module:ustring orig", 828, original, model="Scribunto"
        )
        self.wtp.add_page(
            "Module:compare", 828, COMPARE_MODULE, model="Scribunto"
        )
        self.wtp.start_page("test")
        for seed in range(1, 4):
            with self.subTest(seed=seed):
                self.assertEqual(
                    self.wtp.expand(
                        f"{{{{#invoke:compare|compare|3000|{seed}}}}}"
                    ),
                    "ok",
                )

    def test_cache_kept_between_pages(self):
        self.wtp.add_page(
            "Module:test",
            828,
            """
            local export = {}
            function export.test(frame)
              local s = frame.args[1]
              return mw.ustring.len(s) .. mw.ustring.sub(s, 2, 3)
                .. mw.ustring.gsub(s, "%a", "_")
            end
            return export
            """,
            model="Scribunto",
        )
        for title in ("a", "b"):
            with self.subTest(title=title):
                self.wtp.start_page(title)
                self.assertEqual(
                    self.wtp.expand("{{#invoke:test|test|éЖa1}}"), "4Жa___1"
                )

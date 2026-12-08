from pathlib import Path
from unittest import TestCase

import wikitextprocessor

# Scribunto's own tests of mw.ustring, which pass with both its PHP library
# (used on Wikimedia sites) and its pure-Lua library
TESTS_DIR = (
    Path(wikitextprocessor.__file__).parent
    / "lua/mediawiki-extensions-Scribunto/tests/phpunit/Engines/LuaCommon"
)

# Runs each test like Scribunto's UstringLibraryTest.php, and returns the
# names of the failed tests, with the expected and actual results
RUNNER = r"""
local export = {}
function export.run(frame)
    local tests = require("Module:UstringLibraryTests")
    local failed = {}
    for i = 1, tests.count do
        local _, name, expect = tests.provide(i)
        local ok, got = pcall(tests.run, i)
        if not ok or got ~= expect then
            failed[#failed + 1] =
                name .. "\2" .. expect .. "\2" .. tostring(got)
        end
    end
    return tests.count .. "\1" .. table.concat(failed, "\1")
end
return export
"""

# Failures that come from wikitextprocessor, not from mw.ustring
KNOWN_FAILURES = {
    # The location of the error, "[string "ustring:ustring"]:495: ", is not
    # removed by the test framework, which expects no space in it
    "find: Bracket at start of a character set doesn't close",
    "find: Bracket at start of a negated character set doesn't close",
    "find: Weird edge-case that was failing (2)",
    "find: Pure-lua version, non-native error message",
    "match: Pure-lua version, non-native error message",
    "gsub: Pure-lua version, non-native error message",
    # There is no maximum length of strings and patterns
    "string length limit",
    "pattern length limit",
}


class TestScribuntoUstring(TestCase):
    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()
        for name in ("TestFramework", "UstringLibraryTests"):
            self.wtp.add_page(
                f"Module:{name}",
                828,
                (TESTS_DIR / f"{name}.lua").read_text(),
                model="Scribunto",
            )
        self.wtp.add_page("Module:run", 828, RUNNER, model="Scribunto")
        self.wtp.start_page("test")

    def tearDown(self):
        self.wtp.close_db_conn()

    def test_ustring_library(self):
        count, *failed = self.wtp.expand("{{#invoke:run|run}}").split("\1")
        self.assertEqual(count, "177")
        failures = {}
        for failure in failed:
            name, expected, got = failure.split("\2")
            failures[name] = (expected, got)
        unexpected = {
            name: results
            for name, results in failures.items()
            if name not in KNOWN_FAILURES
        }
        self.assertEqual(unexpected, {})
        self.assertEqual(set(failures), KNOWN_FAILURES)

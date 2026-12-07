from unittest import TestCase

# A module with state, required both by a module loaded with mw.loadData()
# and by the module calling it
COUNTER_MODULE = """
local n = 0
return {
  inc = function()
    n = n + 1
    return n
  end,
}
"""

DATA_MODULE = """
require("Module:counter").inc()
return { x = 1 }
"""


class TestLoadDataRequires(TestCase):
    """As in Scribunto, a module loaded by mw.loadData() runs apart from its
    caller: the modules it requires are not shared with it."""

    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()
        self.wtp.add_page(
            "Module:counter", 828, COUNTER_MODULE, model="Scribunto"
        )
        self.wtp.add_page("Module:data", 828, DATA_MODULE, model="Scribunto")
        self.wtp.start_page("test")

    def tearDown(self):
        self.wtp.close_db_conn()

    def check(self, body: str, expected: str) -> None:
        self.wtp.add_page(
            "Module:test",
            828,
            "local export = {}\nfunction export.test(frame)\n"
            + body
            + "\nend\nreturn export",
            model="Scribunto",
        )
        self.assertEqual(self.wtp.expand("{{#invoke:test|test}}"), expected)

    def test_required_after(self):
        # The caller does not get the instance used to build the data
        self.check(
            'local x = mw.loadData("Module:data").x\n'
            'return x .. require("Module:counter").inc()',
            "11",
        )

    def test_required_before(self):
        # The data module does not get the instance of the caller
        self.check(
            'local c = require("Module:counter")\nc.inc()\n'
            'mw.loadData("Module:data")\nreturn c.inc()',
            "2",
        )

    def test_error_in_data_module(self):
        # The modules of the caller are restored after an error
        self.wtp.add_page(
            "Module:bad", 828, 'error("bad data")', model="Scribunto"
        )
        self.check(
            'local c = require("Module:counter")\nc.inc()\n'
            'local ok = pcall(mw.loadData, "Module:bad")\n'
            "return tostring(ok) .. c.inc() .. "
            'require("Module:counter").inc()',
            "false23",
        )

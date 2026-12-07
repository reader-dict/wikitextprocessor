from unittest import TestCase

# A module that is retained across calls ("Module:links" is in
# `retained_modules`), and memoizes values about the current page, like
# Wiktionary modules do with `foo or get_foo()`
MEMOIZING_MODULE = """
local export = {}
local title
local calls = 0
function export.title(frame)
  title = title or mw.title.getCurrentTitle().text
  return title
end
function export.calls(frame)
  calls = calls + 1
  return calls
end
return export
"""


class TestRetainedModules(TestCase):
    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()
        self.wtp.add_page(
            "Module:links", 828, MEMOIZING_MODULE, model="Scribunto"
        )

    def tearDown(self):
        self.wtp.close_db_conn()

    def test_memoized_values_not_kept_between_pages(self):
        for title in ("a", "b"):
            with self.subTest(title=title):
                self.wtp.start_page(title)
                self.assertEqual(
                    self.wtp.expand("{{#invoke:links|title}}"), title
                )

    def test_module_kept_within_a_page(self):
        self.wtp.start_page("a")
        self.assertEqual(
            self.wtp.expand("{{#invoke:links|calls}}{{#invoke:links|calls}}"),
            "12",
        )
        self.wtp.start_page("b")
        self.assertEqual(self.wtp.expand("{{#invoke:links|calls}}"), "1")

from unittest import TestCase


class TestLuaLoadData(TestCase):
    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()
        # Module:static: the same data on every page
        self.wtp.add_page(
            "Module:static",
            828,
            "return { id = tostring({}) }",
            model="Scribunto",
        )
        # Module:page: data of the current page
        self.wtp.add_page(
            "Module:page",
            828,
            "return { title = mw.title.getCurrentTitle().text }",
            model="Scribunto",
        )
        # Module:indirect: uses Module:page, so depends on the page too
        self.wtp.add_page(
            "Module:indirect",
            828,
            """return {
              title = mw.loadData("Module:page").title .. "!",
            }""",
            model="Scribunto",
        )
        # Module:frame: uses the current frame
        self.wtp.add_page(
            "Module:frame",
            828,
            "return { args = mw.getCurrentFrame().args[1] or '' }",
            model="Scribunto",
        )
        self.wtp.add_page(
            "Module:test",
            828,
            """
            local export = {}
            function export.static()
              return mw.loadData("Module:static").id
            end
            function export.page()
              return mw.loadData("Module:page").title
            end
            function export.indirect()
              return mw.loadData("Module:indirect").title
            end
            function export.frame()
              return mw.loadData("Module:frame").args
            end
            return export
            """,
            model="Scribunto",
        )

    def tearDown(self):
        self.wtp.close_db_conn()

    def expand(self, title: str, text: str) -> str:
        self.wtp.start_page(title)
        return self.wtp.expand(text)

    def test_static_data_kept_between_pages(self):
        first = self.expand("a", "{{#invoke:test|static}}")
        self.assertTrue(first.startswith("table: "))
        self.assertEqual(self.expand("b", "{{#invoke:test|static}}"), first)

    def test_page_data_loaded_for_each_page(self):
        self.assertEqual(self.expand("a", "{{#invoke:test|page}}"), "a")
        self.assertEqual(self.expand("b", "{{#invoke:test|page}}"), "b")

    def test_data_using_page_data(self):
        # Module:page already loaded on the page: Module:indirect still
        # depends on the page
        self.assertEqual(
            self.expand("a", "{{#invoke:test|page}}{{#invoke:test|indirect}}"),
            "aa!",
        )
        self.assertEqual(self.expand("b", "{{#invoke:test|indirect}}"), "b!")

    def test_frame_data_loaded_for_each_page(self):
        self.assertEqual(self.expand("a", "{{#invoke:test|frame|x}}"), "x")
        self.assertEqual(self.expand("b", "{{#invoke:test|frame|y}}"), "y")

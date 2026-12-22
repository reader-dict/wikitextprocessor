from unittest import TestCase


class TestBuiltinModulesFirst(TestCase):
    # https://github.com/tatuylonen/wikitextprocessor/issues/430
    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp(lang_code="bn")
        self.wtp.add_page(
            "মডিউল:mw",
            828,
            'return { f = function() return "wiki" end }',
            model="Scribunto",
        )
        self.wtp.start_page("a")

    def tearDown(self):
        self.wtp.close_db_conn()

    def test_wiki_module_does_not_hide_builtin_one(self):
        self.wtp.add_page(
            "মডিউল:t",
            828,
            """return { f = function()
                return require("mw").ustring.upper("é")
                    .. require("মডিউল:mw").f()
            end }""",
            model="Scribunto",
        )
        self.assertEqual(self.wtp.expand("{{#invoke:t|f}}"), "Éwiki")

    def test_invoke_wiki_module(self):
        self.assertEqual(self.wtp.expand("{{#invoke:mw|f}}"), "wiki")

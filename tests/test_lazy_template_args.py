from unittest import TestCase


class TestLazyTemplateArgs(TestCase):
    """Template arguments are substituted in the branches of conditional
    parser functions only when they are expanded: the results must stay the
    same as when they were substituted in the whole template body first."""

    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()
        self.wtp.add_page("Template:echo", 10, "<{{{1|}}}|{{{2|}}}|{{{k|}}}>")
        self.wtp.add_page(
            "Module:test",
            828,
            """
            local export = {}
            function export.args(frame)
              local r = {}
              for k, v in pairs(frame.args) do
                r[#r + 1] = k .. "=" .. v
              end
              table.sort(r)
              return table.concat(r, ",")
            end
            function export.parent(frame)
              return frame:getParent().args[1] or "nil"
            end
            return export
            """,
            model="Scribunto",
        )
        self.wtp.start_page("test")

    def tearDown(self):
        self.wtp.close_db_conn()

    def check(self, body: str, call: str, expected: str) -> None:
        self.wtp.add_page("Template:t", 10, body)
        self.assertEqual(self.wtp.expand(call), expected)

    def test_switch(self):
        body = (
            "{{#switch:{{{1}}}|a={{echo|{{{2}}}}}|b|c={{{3|def}}}"
            "|{{{2}}}=same|#default=[[{{{2}}}]]}}"
        )
        self.check(body, "{{t|a|x}}", "<x||>")
        self.check(body, "{{t|b}}", "def")
        self.check(body, "{{t|c|x|y}}", "y")
        self.check(body, "{{t|x|x}}", "same")
        self.check(body, "{{t|z|x}}", "[[x]]")

    def test_nested_conditions(self):
        body = (
            "{{#if:{{{1|}}}|{{#ifeq:{{{1}}}|{{{2}}}|eq {{{1}}}"
            "|{{#switch:{{{2}}}|y=Y {{{k|}}}|N}}}}|empty}}"
        )
        self.check(body, "{{t|x|x}}", "eq x")
        self.check(body, "{{t|x|y|k=z}}", "Y z")
        self.check(body, "{{t|x|w}}", "N")
        self.check(body, "{{t}}", "empty")

    def test_value_with_equal_sign(self):
        # The argument value is substituted before the call is split into
        # name=value arguments, as before
        body = "{{echo|{{{1}}}}}{{#switch:{{{1}}}|k=v=K|{{{1}}}}}"
        self.check(body, "{{t|1=k=v}}", "<||v>")

    def test_argument_names(self):
        body = "{{echo|{{{1}}}={{{2}}}}}{{{ {{{1}}} |none}}}"
        self.check(body, "{{t|k|x}}", "<||x>none")
        self.check(body, "{{t|2|x}}", "<|x|>x")

    def test_trailing_newline(self):
        self.check(
            "{{echo|{{{1}}}\n}}{{#if:x|{{echo|{{{1}}}\n}}}}",
            "{{t|a}}",
            "<a||><a||>",
        )

    def test_invoke(self):
        body = (
            "{{#if:{{{1|}}}|{{#invoke:test|args|{{{1}}}|k={{{2|}}}}}"
            "|{{#invoke:test|parent}}}}"
        )
        self.check(body, "{{t|a|b}}", "1=a,k=b")
        self.check(body, "{{t||b}}", "")

    def test_link_and_nested_templates(self):
        body = "{{#if:x|[[{{{1}}}|{{echo|{{{2}}}}}]]}}"
        self.check(body, "{{t|p|q}}", "[[p|<q||>]]")

    def test_undefined_argument(self):
        self.check("{{#if:x|{{{1}}}}}", "{{t}}", "{{{1}}}")
        self.check("{{#if:x|{{echo|{{{1}}}}}}}", "{{t}}", "{{{1}}}")

    def test_branches_not_taken(self):
        # The calls of the branches that are not taken are not rebuilt with
        # the template arguments substituted
        branches = "".join(
            f"|{i}={{{{echo|{{{{{{1}}}}}}|{i}}}}}" for i in range(200)
        )
        self.wtp.add_page(
            "Template:t", 10, "{{#switch:{{{2}}}" + branches + "}}"
        )
        self.assertEqual(self.wtp.expand("{{t|a|5}}"), "<a|5|>")
        cookies = len(self.wtp.cookies)
        self.assertEqual(self.wtp.expand("{{t|b|7}}"), "<b|7|>")
        self.assertLess(len(self.wtp.cookies) - cookies, 20)

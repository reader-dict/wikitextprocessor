from unittest import TestCase


class TestLuaNamespace(TestCase):
    def setUp(self):
        from wikitextprocessor import Wtp

        self.wtp = Wtp()
        self.wtp.add_page(
            "Module:ns",
            828,
            """
            local export = {}
            function export.ns(frame)
              local name = frame.args[1]
              if frame.args.number then name = tonumber(name) end
              local ns = mw.site.findNamespace(name)
              return ns and tostring(ns.id) or "nil"
            end
            function export.spaces()
              local out = {}
              local names = {" Template", "Template  ", "  Template"}
              for _, name in ipairs(names) do
                local ns = mw.site.findNamespace(name)
                out[#out + 1] = ns and tostring(ns.id) or "nil"
              end
              return table.concat(out, ",")
            end
            function export.title(frame)
              local title = mw.title.new(frame.args[1])
              return title.nsText .. "|" .. title.text
            end
            return export
            """,
            model="Scribunto",
        )
        self.wtp.start_page("test")

    def tearDown(self):
        self.wtp.close_db_conn()

    def test_find_namespace(self):
        for name, expected in (
            ("Template", "10"),
            ("template", "10"),
            ("TEMPLATE", "10"),
            ("Image", "6"),  # alias of File
            ("image", "6"),
            ("Module", "828"),
            ("Category talk", "15"),
            ("", "nil"),  # no namespace has an empty name
            ("Foo", "nil"),
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    self.wtp.expand(f"{{{{#invoke:ns|ns|{name}}}}}"), expected
                )

    def test_find_namespace_spaces(self):
        # As before: spaces are only stripped after one leading space
        self.assertEqual(self.wtp.expand("{{#invoke:ns|spaces}}"), "10,nil,nil")

    def test_find_namespace_by_id(self):
        for name, expected in (("10", "10"), ("0", "0"), ("12345", "nil")):
            with self.subTest(name=name):
                self.assertEqual(
                    self.wtp.expand(f"{{{{#invoke:ns|ns|{name}|number=1}}}}"),
                    expected,
                )

    def test_title_namespace(self):
        for title, expected in (
            ("template:foo", "Template|foo"),
            ("Image:foo.png", "File|foo.png"),
            ("foo", "|foo"),
            ("Foo:bar", "|Foo:bar"),
        ):
            with self.subTest(title=title):
                self.assertEqual(
                    self.wtp.expand(f"{{{{#invoke:ns|title|{title}}}}}"),
                    expected,
                )

    def test_has_subpages(self):
        from wikitextprocessor import Wtp

        # The data of `bn` does not say which namespaces have subpages
        for lang_code, expected in (
            ("en", "false,true"),
            ("bn", "false,false"),
        ):
            with self.subTest(lang_code=lang_code):
                wtp = Wtp(lang_code=lang_code)
                self.addCleanup(wtp.close_db_conn)
                module_ns = wtp.NAMESPACE_DATA["Module"]["name"]
                wtp.add_page(
                    f"{module_ns}:subpages",
                    828,
                    """
                    local export = {}
                    function export.show()
                      local ns = mw.site.namespaces
                      return tostring(ns[0].hasSubpages) .. ","
                        .. tostring(ns[1].hasSubpages)
                    end
                    return export
                    """,
                    model="Scribunto",
                )
                wtp.start_page("test")
                self.assertEqual(
                    wtp.expand("{{#invoke:subpages|show}}"), expected
                )

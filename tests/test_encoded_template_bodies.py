import unittest
from unittest.mock import patch

from wikitextprocessor import Wtp


class EncodedTemplateBodiesTests(unittest.TestCase):
    """Template bodies are encoded once, and reused between pages."""

    def setUp(self) -> None:
        self.wtp = Wtp()
        self.wtp.add_page(
            "Template:greet",
            10,
            "Hello {{{1|you}}} from {{PAGENAME}}{{nested|{{{1|}}}}}",
        )
        self.wtp.add_page(
            "Template:nested", 10, "{{#if:{{{1|}}}|, {{{1}}}!|.}}"
        )
        self.wtp.add_page(
            "Template:list", 10, "* {{{1}}}<nowiki>{{not expanded}}</nowiki>"
        )

    def tearDown(self) -> None:
        self.wtp.close_db_conn()

    def expand(self, title: str, text: str) -> str:
        self.wtp.start_page(title)
        return self.wtp.expand(text)

    def test_reused_between_pages(self) -> None:
        with patch.object(
            Wtp, "_encode", autospec=True, side_effect=Wtp._encode
        ) as encode:
            self.assertEqual(
                self.expand("Alice", "{{greet|Bob}}"),
                "Hello Bob from Alice, Bob!",
            )
            calls_first_page = encode.call_count
            self.assertEqual(
                self.expand("Carol", "{{greet|Dan}}"),
                "Hello Dan from Carol, Dan!",
            )
            self.assertEqual(
                self.expand("Erin", "{{greet}}"), "Hello you from Erin."
            )
            # Only the page texts are encoded again, not the template bodies
            self.assertEqual(encode.call_count - calls_first_page, 2)
        self.assertEqual(len(self.wtp.encoded_template_bodies), 2)

    def test_list_and_nowiki(self) -> None:
        for title in ("Alice", "Carol"):
            self.assertEqual(
                self.expand(title, "{{list|a}}"),
                "\n* a&lbrace;&lbrace;not expanded&rbrace;&rbrace;",
            )

    def test_cookies_kept_between_pages(self) -> None:
        self.expand("Alice", "{{greet|Bob}}")
        cookies = len(self.wtp.cookies)
        self.assertTrue(cookies)
        self.expand("Carol", "{{greet|Bob}}")
        self.assertEqual(len(self.wtp.cookies), cookies)

    def test_cleared_with_cookies(self) -> None:
        self.expand("Alice", "{{greet|Bob}}")
        self.assertTrue(self.wtp.encoded_template_bodies)
        with patch("wikitextprocessor.core.COOKIES_RESET_THRESHOLD", 0):
            self.wtp.start_page("Carol")
        self.assertFalse(self.wtp.cookies)
        self.assertFalse(self.wtp.encoded_template_bodies)
        self.assertEqual(
            self.wtp.expand("{{greet|Dan}}"), "Hello Dan from Carol, Dan!"
        )

    def test_template_updated(self) -> None:
        self.assertEqual(
            self.expand("Alice", "{{greet|Bob}}"), "Hello Bob from Alice, Bob!"
        )
        self.wtp.add_page("Template:greet", 10, "Bye {{{1}}}")
        # `get_page()` has its own cache, unrelated to the encoded bodies
        Wtp.get_page.cache_clear()
        self.assertEqual(self.expand("Carol", "{{greet|Bob}}"), "Bye Bob")

    def test_not_cached_when_out_of_cookies(self) -> None:
        with patch("wikitextprocessor.core.MAX_MAGICS", 0):
            self.expand("Alice", "{{greet|Bob}}")
        self.assertFalse(self.wtp.encoded_template_bodies)


if __name__ == "__main__":
    unittest.main()

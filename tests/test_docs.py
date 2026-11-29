"""Check that both editions lead to working local guides and screenshots."""
# SPDX-License-Identifier: GPL-2.0-or-later
from html.parser import HTMLParser
from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FENCES = re.compile(r"^```(\w*)\n(.*?)^```[ \t]*$", re.M | re.S)
MARKDOWN_LINK = re.compile(r"\[[^\]\n]*\]\(([^)\s]+)\)")


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        text = path.read_text(encoding="utf-8")
        prose = FENCES.sub("", text)
        self.examples = [code.strip() for lang, code in FENCES.findall(text) if lang in ("sh", "text")]
        self.targets = MARKDOWN_LINK.findall(prose)
        self.images = []
        self.feed(prose)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "href" in attrs:
            self.targets.append(attrs["href"])
        if tag == "img":
            self.images.append((attrs["src"], attrs.get("alt", "")))
            self.targets.append(attrs["src"])


class DocumentationTests(unittest.TestCase):
    def test_translations_and_local_links(self):
        english = DOCS / "en"
        chinese = DOCS / "zh-CN"
        guides = sorted(path.name for path in english.glob("*.md"))
        self.assertEqual(guides, sorted(path.name for path in chinese.glob("*.md")))
        pairs = [(ROOT / "README.md", ROOT / "README.zh-CN.md")]
        pairs.extend((english / name, chinese / name) for name in guides)
        screenshots = set()
        for en, zh in pairs:
            pages = Page(en), Page(zh)
            with self.subTest(page=en.name):
                self.assertEqual(pages[0].examples, pages[1].examples)
                self.assertEqual([src for src, _ in pages[0].images], [src for src, _ in pages[1].images])
            for path, other, page in ((en, zh, pages[0]), (zh, en, pages[1])):
                with self.subTest(page=path.relative_to(ROOT)):
                    local = set()
                    for target in page.targets:
                        url = urlsplit(target)
                        if url.scheme or url.netloc or not url.path:
                            continue
                        dest = (path.parent / unquote(url.path)).resolve()
                        self.assertTrue(dest.is_relative_to(ROOT) and dest.exists(), target)
                        local.add(dest)
                    self.assertIn(other, local)
                    for src, description in page.images:
                        self.assertTrue(description.strip(), src)
                        screenshots.add((path.parent / src).resolve())
        self.assertTrue(screenshots)
        self.assertEqual(screenshots, set((DOCS / "screenshots").glob("*.png")))


if __name__ == "__main__":
    unittest.main()

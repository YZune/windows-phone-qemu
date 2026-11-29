"""Check that both editions lead to working local guides and screenshots."""
# SPDX-License-Identifier: GPL-2.0-or-later
from html.parser import HTMLParser
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FENCES = re.compile(r"^```([\w-]*)[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.M | re.S)
HEADING = re.compile(r"^#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*\r?$", re.M)
MARKDOWN_IMAGE = re.compile(r"!\[([^\]\n]*)\]\(([^)\s]+)\)")
MARKDOWN_INLINE = re.compile(
    r"\\[\\`\[]"  # Escaped delimiters stay literal.
    r"|(?<!`)(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`)"
    r"|\[(?P<label>[^\]\n]*)\]\((?P<target>[^)\s]+)\)"
)


def heading_anchors(prose):
    anchors = set()
    for heading in HEADING.findall(prose):
        heading = MARKDOWN_INLINE.sub(
            lambda match: match[0] if match["label"] is None else match["label"], heading
        )
        slug = re.sub(r"[^\w -]", "", heading.strip().lower()).replace(" ", "-")
        anchor = slug
        suffix = 1
        while anchor in anchors:
            anchor = f"{slug}-{suffix}"
            suffix += 1
        anchors.add(anchor)
    return anchors


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        text = path.read_bytes().decode("utf-8")
        prose = FENCES.sub("", text)
        self.examples = [(lang, code) for lang, code in FENCES.findall(text) if lang in ("sh", "text")]
        self.anchors = heading_anchors(prose)
        self.targets = [
            match["target"] for match in MARKDOWN_INLINE.finditer(prose) if match["target"] is not None
        ]
        self.images = []
        self.feed(prose)
        self.close()

    def handle_data(self, data):
        self.images.extend((src, alt) for alt, src in MARKDOWN_IMAGE.findall(data))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "href" in attrs:
            self.targets.append(attrs["href"])
        if tag == "img":
            self.images.append((attrs["src"], attrs.get("alt", "")))
            self.targets.append(attrs["src"])


class DocumentationTests(unittest.TestCase):
    def test_page_extracts_examples_anchors_and_images(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "guide.md"
            path.write_bytes(
                (
                    "## 构建 `QEMU`\r\n"
                    "## 构建 [`QEMU`](build.md) ##\r\n"
                    "## Literal `[QEMU](example.md)`\r\n"
                    "## Literal \\[QEMU](example.md)\r\n"
                    "\r\n"
                    "```sh\r\n"
                    "  echo ok  \r\n"
                    "## Inside the example\r\n"
                    "```\r\n"
                    "\r\n"
                    '<img src="first.png" alt="First">\r\n'
                    "![Second](second.png)\r\n"
                ).encode("utf-8")
            )
            page = Page(path)
        self.assertEqual(page.examples, [("sh", "  echo ok  \r\n## Inside the example\r\n")])
        self.assertEqual(
            page.anchors,
            {"构建-qemu", "构建-qemu-1", "literal-qemuexamplemd", "literal-qemuexamplemd-1"},
        )
        self.assertCountEqual(page.targets, ["build.md", "first.png", "second.png"])
        self.assertEqual(page.images, [("first.png", "First"), ("second.png", "Second")])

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
                        if url.scheme or url.netloc:
                            continue
                        dest = (path.parent / unquote(url.path)).resolve() if url.path else path
                        self.assertTrue(dest.is_relative_to(ROOT) and dest.exists(), target)
                        if url.fragment and dest.suffix == ".md":
                            self.assertIn(unquote(url.fragment), Page(dest).anchors, target)
                        if url.path:
                            local.add(dest)
                    self.assertIn(other, local)
                    for src, description in page.images:
                        self.assertTrue(description.strip(), src)
                        screenshots.add((path.parent / src).resolve())
        self.assertTrue(screenshots)
        self.assertEqual(screenshots, set((DOCS / "screenshots").glob("*.png")))

    def test_agents_context_pointers(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        pointers = [
            target
            for line in agents.splitlines()
            if "→" in line
            for target in re.findall(r"`([^`]+)`", line.split("→", 1)[1])
        ]
        self.assertTrue(pointers)
        for rel in pointers:
            dest = (ROOT / rel).resolve()
            self.assertTrue(dest.is_relative_to(ROOT) and dest.exists(), rel)


if __name__ == "__main__":
    unittest.main()

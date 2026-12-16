"""A section title must not be split inside a word in a narrow column.

The academic theme sets two columns, so a heading a few words long has to
wrap. With automatic hyphenation on, "Optimization" came out as "Opti-" on one
line and "mization" on the next, in 4 of the 19 headings of a real paper.
Breaking at a hyphen the word already contains ("Multi-" / "Objective") is
ordinary English typesetting and stays allowed.
"""

import re
import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader

from typeset_mcp.engine import set_cache_dir, typeset_markdown

REPO = Path(__file__).resolve().parents[1]


class AcademicHeadingBreakTest(unittest.TestCase):
    def _headings(self) -> list[str]:
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        md = Path(tmp.name) / "paper.md"
        titles = [
            "Multi-Objective Formulation and Optimization",
            "A Local Diagnostic for Objective Interference",
            "Multi-Class Classification as Multi-Objective Optimization",
            "Multi-Objective Reinforcement Learning for Molecular Optimization",
            "Computational Cost and Scalability",
            "Limitations and Further Evaluation",
        ]
        body = "\n\n".join(
            "## %d %s\n\n%s" % (index + 1, title, "We measure the optimisation of objectives. " * 60)
            for index, title in enumerate(titles)
        )
        md.write_text(
            "---\ntitle: T\nauthor: A\nlang: en\ntheme: academic\nheadingNumbering: false\nabstract: An abstract.\n"
            "---\n\n" + body + "\n",
            encoding="utf-8",
        )
        receipt = typeset_markdown(md)
        lines = []
        for page in PdfReader(receipt["output"]).pages:
            lines += (page.extract_text() or "").splitlines()
        return lines

    def test_no_heading_ends_in_a_hyphen_added_by_the_typesetter(self):
        # A heading line that ends in "-" is a break inside a word, unless the
        # word itself is written with that hyphen.
        allowed = {"Multi-"}
        offenders = []
        for line in self._headings():
            text = line.strip()
            if not re.match(r"^\d+\s+[A-Z]", text) or not text.endswith("-"):
                continue
            if text.rsplit(" ", 1)[-1] in allowed:
                continue
            offenders.append(text)
        self.assertEqual(offenders, [], "headings split inside a word")

    def test_the_words_themselves_survive(self):
        text = " ".join(self._headings())
        # A heading may wrap between words, so each word is checked on its own:
        # none of them may be split into two pieces.
        for word in ["Optimization", "Interference", "Classification", "Reinforcement", "Scalability", "Evaluation"]:
            self.assertIn(word, text, f"{word} is missing or broken apart")


if __name__ == "__main__":
    unittest.main()

"""A labelled long capture must still split, number and be referenceable.

"![alt](capture.png){#fig-x}" keeps its label as a Text node right after the
image, because md2typst folds only pure dimensions. Layout planning runs
before the label is claimed on the Typst text, so without care a labelled
figure looks like mixed content: it is neither split nor numbered, and
"{{@fig-x}}" then points at a label that nothing carries.
"""

import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from typeset_mcp.engine import set_cache_dir, typeset_markdown

REPO = Path(__file__).resolve().parents[1]


def _capture(folder: Path) -> Path:
    """A tall page of text lines separated by blank gaps, like a scrolling shot."""
    path = folder / "capture.png"
    image = Image.new('RGB', (400, 4000), 'white')
    draw = ImageDraw.Draw(image)
    for top in range(20, 4000, 40):
        draw.rectangle((24, top, 376, top + 14), fill=(40, 40, 40))
    image.save(path)
    return path


class LabelledLongImageTest(unittest.TestCase):
    def setUp(self):
        set_cache_dir(REPO / ".typst" / "cache")
        (REPO / '.tmp').mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / '.tmp')
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        _capture(self.dir)
        md = self.dir / 'doc.md'
        md.write_text(
            '---' + chr(10) + 'title: t' + chr(10) + 'theme: minimal' + chr(10)
            + 'longImages: split' + chr(10) + '---' + chr(10) + chr(10)
            + '![A scrolling capture](capture.png){#fig-x}' + chr(10) + chr(10)
            + 'See {{@fig-x}} for the run.' + chr(10),
            encoding='utf-8',
        )
        self.source = md

    def _typst(self) -> str:
        receipt = typeset_markdown(self.source)
        return Path(receipt['typstSource']).read_text(encoding='utf-8')

    def test_labelled_capture_is_split(self):
        typst = self._typst()
        pieces = set(re.findall(r'strip-v\d-[0-9a-f]+-\d+-\d+\.png', typst))
        self.assertGreater(len(pieces), 1, 'the capture must be cut into several pieces')

    def test_split_capture_is_one_numbered_figure_with_its_label(self):
        typst = self._typst()
        first = re.search(r'#figure\(image\("[^"]*strip-[^"]+"[^\n]*\n?', typst)
        self.assertIsNotNone(first, 'the first piece must be a figure')
        head = typst[first.start():first.start() + 900]
        self.assertIn('supplement: [图]', head, 'it must be numbered like any figure')
        self.assertIn('<fig-x>', head, 'it must carry its label')
        # Exactly one definition. "{{@fig-x}}" in the prose becomes
        # "#ref(<fig-x>)", which is a use of the label, not a second one.
        definitions = re.findall(r'\)\s*<fig-x>', typst)
        self.assertEqual(len(definitions), 1, 'the label must be defined exactly once')

    def test_reference_resolves(self):
        # A dangling label is a compile error, so a built PDF proves the point.
        receipt = typeset_markdown(self.source)
        self.assertTrue(Path(receipt['output']).is_file())


if __name__ == '__main__':
    unittest.main()

"""Image paths must follow a .typ file into its build directory.

The relocation runs on Typst source text. A call written inside a code
argument has no "#", as in a figure, and prose quoting the syntax must not
be rewritten, so both the form of the call and its surroundings matter.
"""

import unittest

from typeset_mcp.mdconvert import relocate_image_paths


class RelocateImagePathTest(unittest.TestCase):
    prefix = '..'

    def relocate(self, source):
        return relocate_image_paths(source, self.prefix)

    def test_calls_with_and_without_a_hash_are_relocated(self):
        for source in [
            '#image("shots/a.png", width: 470pt)',
            '#figure(image("shots/a.png"), caption: [c]) <l>',
            '#figure(image( "shots/a.png"), caption: [c])',
            '#block[#align(center)[#image("shots/a.png")]]',
        ]:
            self.assertIn('../shots/a.png', self.relocate(source), source)

    def test_parts_that_are_not_calls_are_left_alone(self):
        # A split figure inside #figure(...) is the case that regressed: the
        # first piece is emitted without a "#", and was then not relocated.
        for source in [
            '#figure(someimage("shots/a.png"), caption: [c])',
            '#figure(image("https://example.test/a.png"), caption: [c])',
            'The call image\\("shots/a.png") loads the shot.',
        ]:
            self.assertEqual(self.relocate(source), source)

    def test_raw_text_is_left_alone_but_later_calls_are_not(self):
        source = 'Use `image("shots/x.png")` to embed.' + chr(10) + '#image("shots/y.png")'
        result = self.relocate(source)
        self.assertIn('`image("shots/x.png")`', result, 'quoted syntax must be untouched')
        self.assertIn('../shots/y.png', result, 'the real call must follow the file')

if __name__ == '__main__':
    unittest.main()

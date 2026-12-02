"""Tests for scripts/cfq_lib/sections.py -- the fence-aware "## " section helper. Pure functions
over literal strings, no files.
"""

import sys
import unittest

from cfq_testlib import SCRIPTS_DIR

sys.path.insert(0, str(SCRIPTS_DIR))

from cfq_lib import sections as cfq_lib_sections  # noqa: E402

fence_flags = cfq_lib_sections.fence_flags
h2_matches = cfq_lib_sections.h2_matches


class FenceFlagsTest(unittest.TestCase):
    def test_plain_text_is_never_fenced(self):
        self.assertEqual(fence_flags(["a", "## b", ""]), [False, False, False])

    def test_fence_with_info_string_includes_marker_lines(self):
        lines = ["x", "```markdown", "## in", "```", "y"]
        self.assertEqual(fence_flags(lines), [False, True, True, True, False])

    def test_four_backtick_fence_holds_a_three_backtick_line(self):
        lines = ["````", "```", "## in", "```", "````", "out"]
        self.assertEqual(fence_flags(lines), [True, True, True, True, True, False])

    def test_unterminated_fence_runs_to_the_end(self):
        self.assertEqual(fence_flags(["a", "```", "b", "c"]), [False, True, True, True])

    def test_tilde_fence_is_not_a_fence(self):
        self.assertEqual(fence_flags(["~~~", "## b", "~~~"]), [False, False, False])

    def test_indented_fence(self):
        lines = ["  ```", "  ## in", "  ```", "after"]
        self.assertEqual(fence_flags(lines), [True, True, True, False])

    def test_closing_line_with_text_does_not_close(self):
        lines = ["```", "``` not a close", "```", "out"]
        self.assertEqual(fence_flags(lines), [True, True, True, False])


class H2MatchesTest(unittest.TestCase):
    TEXT = "# T\n\n## A\nbody\n```md\n## B\n```\n## C\nend\n"

    def test_headings_inside_a_fence_are_ignored(self):
        self.assertEqual([m.group(1) for m in h2_matches(self.TEXT)], ["A", "C"])

    def test_match_offsets_slice_the_original_text(self):
        for m in h2_matches(self.TEXT):
            self.assertEqual(self.TEXT[m.start():m.end()], "## " + m.group(1))

    def test_no_headings(self):
        self.assertEqual(h2_matches("just text\n"), [])


if __name__ == "__main__":
    unittest.main()

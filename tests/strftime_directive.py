from .testutils import VerminTest

class VerminStrftimeDirectiveTests(VerminTest):
  @VerminTest.parameterized_args([
    ("%G", (3, 6)),
    ("%u", (3, 6)),
    ("%V", (3, 6)),
    ("%f", ((2, 6), (3, 0))),
    ("%1f", (3, 16)),
    ("%2f", (3, 16)),
    ("%3f", (3, 16)),
    ("%4f", (3, 16)),
    ("%5f", (3, 16)),
    ("%6f", (3, 16)),
  ])
  def test_directives(self, directive, expected):
    self.assertOnlyIn(expected,
                      self.detect("""
from datetime import datetime
datetime.now().strftime('{}')
""".format(directive)))

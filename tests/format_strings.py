# Guard project `.format()` strings against auto-numbering, which is unsupported in Python 3.0. It
# was added in 3.1.

import ast
import os
import string

from .testutils import VerminTest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def string_value(node):
  value = getattr(node, "value", getattr(node, "s", None))
  return value if isinstance(value, str) else None

def has_automatic_fields(fmt):
  return any(
    field_name == "" or (format_spec and has_automatic_fields(format_spec))
    for _, field_name, format_spec, _ in string.Formatter().parse(fmt))

def project_files():
  files = [os.path.join(ROOT_DIR, "vermin.py")]
  for root, _, names in os.walk(os.path.join(ROOT_DIR, "vermin")):
    files.extend(os.path.join(root, name) for name in names if name.endswith(".py"))
  return sorted(files)

class FormatStringTests(VerminTest):
  def test_automatic_field_detection(self):
    for fmt in ("{}", "{:x}", "{!r}", "{:{}}"):
      self.assertTrue(has_automatic_fields(fmt), fmt)
    for fmt in ("{0}", "{0:x}", "{0!r}", "{0:{fill}}", "{{literal}}"):
      self.assertFalse(has_automatic_fields(fmt), fmt)

  def test_project_format_strings_have_explicit_fields(self):
    failures = []
    for path in project_files():
      with open(path, mode="r", encoding="utf-8") as fp:
        source = fp.read()
      tree = ast.parse(source, filename=path)
      for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
          continue
        if node.func.attr != "format":
          continue
        fmt = string_value(node.func.value)
        if fmt is None or not has_automatic_fields(fmt):
          continue
        relpath = os.path.relpath(path, ROOT_DIR)
        failures.append("{}:{}: {!r}".format(relpath, node.lineno, fmt))
    self.assertEqual([], failures, "Automatic format fields found:\n" + "\n".join(failures))

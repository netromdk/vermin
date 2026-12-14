from .testutils import VerminTest

class VerminModuleTests(VerminTest):
  def test_return_annotation(self):
    self.assertOnlyIn((3, 0), self.detect("def foo() -> str:\n\treturn ''"))

  def test_arg_annotation(self):
    self.assertOnlyIn((3, 0), self.detect("def foo(bar: int):\n\tpass"))

  @VerminTest.skipUnlessVersion(3, 6)
  def test_var_annotation(self):
    self.assertOnlyIn((3, 6), self.detect("a: int = 5"))

  @VerminTest.skipUnlessVersion(3, 6)
  def test_Final_annotation(self):
    self.config.set_eval_annotations(True)
    self.assertOnlyIn((3, 8), self.detect("a: Final = 5"))
    self.assertOnlyIn((3, 8), self.detect("a: Final[int] = 5"))
    self.assertOnlyIn((3, 8), self.detect("a: typing.Final[int] = 5"))

  @VerminTest.skipUnlessVersion(3, 6)
  def test_Literal_annotation(self):
    self.config.set_eval_annotations(True)

    visitor = self.visit("a: Literal = 5")
    self.assertTrue(visitor.literal_annotations())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

    visitor = self.visit("a: Literal[int] = 5")
    self.assertTrue(visitor.literal_annotations())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

    visitor = self.visit("def only_four(x: Literal[4]):\n\treturn x")
    self.assertTrue(visitor.literal_annotations())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

    visitor = self.visit("def foo(x: typing.Literal[4]):\n\treturn x")
    self.assertTrue(visitor.literal_annotations())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

    # Detect literal annotations after first annotation.
    visitor = self.visit("def foo(x: L[1], y: Literal[4]):\n\treturn y")
    self.assertTrue(visitor.literal_annotations())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())
    visitor = self.visit("def foo(x: L[1], y: L[1], z: Literal[4]):\n\treturn z")
    self.assertTrue(visitor.literal_annotations())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_maybe_Literal_annotation(self):
    self.config.set_eval_annotations(False)
    visitor = self.visit("def only_four(x: Literal[4]):\n\treturn x")
    self.assertFalse(visitor.literal_annotations())
    self.assertTrue(visitor.maybe_annotations())
    self.assertOnlyIn((3, 0), visitor.minimum_versions())

  def test_return_type_used_for_type_deduction(self):
    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
a = foo()
a.removeprefix('x')"""))

  def test_return_type_not_deduced_without_annotation(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""def foo():
  return ''
a = foo()
a.removeprefix('x')"""))

  def test_return_type_not_deduced_for_unknown_annotation(self):
    self.assertEqual([None, (3, 0)], self.detect("""class Foo:
  pass
def bar() -> Foo:
  return Foo()
a = bar()
a.removeprefix('x')"""))

  def test_return_type_must_not_shadow_module_function(self):
    self.assertOnlyIn((3, 9), self.detect("""def read() -> str:
  return ''
class C:
  def read(self) -> int:
    return 1
a = read()
a.removeprefix('x')"""))

  def test_return_type_not_leaked_from_class_method(self):
    self.assertOnlyIn((3, 0), self.detect("""class C:
  def get(self) -> str:
    return ''
def get():
  return 42
a = get()
a.removeprefix('x')"""))

  def test_return_type_not_leaked_from_nested_function_to_enclosing_scope(self):
    self.assertOnlyIn((3, 0), self.detect("""def outer():
  def inner() -> str:
    return ''
  return inner
def inner():
  return 42
a = inner()
a.removeprefix('x')"""))

  def test_return_type_cleared_on_redefinition(self):
    # A redefinition without a resolvable annotation must not keep a stale return type.
    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
def foo():
  return 42
a = foo()
a.removeprefix('x')"""))

    # But a call made before redefinition keeps the type that was known at that point.
    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
a = foo()
def foo():
  return 42
a.removeprefix('x')"""))

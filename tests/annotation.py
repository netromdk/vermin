from .testutils import VerminTest, current_version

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

  def test_return_type_used_for_direct_call_type_deduction(self):
    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
foo().removeprefix('x')"""))

    self.assertOnlyIn((3, 9), self.detect("""def foo() -> bytes:
  return b''
foo().removeprefix(b'x')"""))

  def test_return_type_used_for_direct_call_result_in_assignment(self):
    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
b = foo().removeprefix('x')"""))

  def test_return_type_uses_member_rule_for_direct_call(self):
    self.assertOnlyIn((3, 7), self.detect("""def foo() -> str:
  return ''
foo().isascii()"""))

  def test_return_type_not_deduced_on_direct_call_without_annotation(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""def foo():
  return ''
foo().removeprefix('x')"""))

  def test_return_type_not_deduced_on_direct_call_for_unknown_annotation(self):
    self.assertEqual([None, (3, 0)], self.detect("""class Foo:
  pass
def bar() -> Foo:
  return Foo()
bar().removeprefix('x')"""))

  def test_return_type_cleared_on_redefinition_for_direct_call(self):
    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
def foo():
  return 42
foo().removeprefix('x')"""))

  def test_return_type_not_leaked_from_class_method_for_direct_call(self):
    self.assertOnlyIn((3, 0), self.detect("""class C:
  def get(self) -> str:
    return ''
get().removeprefix('x')"""))

  def test_return_type_not_leaked_from_nested_function_for_direct_call(self):
    self.assertOnlyIn((3, 0), self.detect("""def outer():
  def inner() -> str:
    return ''
  return inner
inner().removeprefix('x')"""))

  def test_return_type_not_deduced_from_attribute_call_name(self):
    self.assertOnlyIn((3, 0), self.detect("""def read() -> str:
  return ''
class C:
  def read(self):
    return 42
C().read().removeprefix('x')"""))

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

  def test_return_type_cleared_on_for_rebind(self):
    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
for foo, bar in [(1, 2)]:
  pass
a = foo()
a.removeprefix('x')"""))

    # A call made before rebinding keeps the type that was known at that point.
    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
a = foo()
for foo in [1, 2]:
  pass
a.removeprefix('x')"""))

  def test_return_type_cleared_on_with_rebind(self):
    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
with open('x') as foo:
  pass
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
with open('x') as (foo, bar):
  pass
a = foo()
a.removeprefix('x')"""))

    # Multi-context with is detected as 2.7/3.1 only when running on 3.3+.
    expected = (3, 1) if current_version() >= (3, 3) else (3, 0)
    self.assertOnlyIn(expected, self.detect("""def foo() -> str:
  return ''
with open('x') as bar, open('y') as foo:
  pass
a = foo()
a.removeprefix('x')"""))

  def test_return_type_cleared_on_except_as_rebind(self):
    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
try:
  pass
except Exception as foo:
  pass
a = foo()
a.removeprefix('x')"""))

  @VerminTest.skipUnlessVersion(3, 5)
  def test_return_type_cleared_on_async_for_rebind(self):
    self.assertOnlyIn((3, 5), self.detect("""def foo() -> str:
  return ''
async def f(xs):
  async for foo in xs:
    pass
  a = foo()
  a.removeprefix('x')"""))

  @VerminTest.skipUnlessVersion(3, 5)
  def test_return_type_cleared_on_async_with_rebind(self):
    self.assertOnlyIn((3, 5), self.detect("""def foo() -> str:
  return ''
async def f(cm):
  async with cm() as foo:
    pass
  a = foo()
  a.removeprefix('x')"""))

  def test_return_type_cleared_on_import_rebind(self):
    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
import foo
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
import os as foo
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
from os import path as foo
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
from os import foo
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
import os.path as foo
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
import foo.bar
a = foo()
a.removeprefix('x')"""))

    # Importing an unrelated name must not clear an existing return type.
    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
import os as bar
a = foo()
a.removeprefix('x')"""))

  def test_return_type_cleared_on_class_rebind(self):
    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
class foo:
  pass
a = foo()
a.removeprefix('x')"""))

  def test_return_type_cleared_on_del(self):
    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
del foo
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 0), self.detect("""def foo() -> str:
  return ''
del foo, bar
a = foo()
a.removeprefix('x')"""))

    # Deleting an attribute or subscript must not clear a name's return type.
    self.assertOnlyIn((3, 9), self.detect("""class C:
  foo = ''
def foo() -> str:
  return ''
del C.foo
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
d = {}
del d[foo]
a = foo()
a.removeprefix('x')"""))

  @VerminTest.skipUnlessVersion(3, 10)
  def test_return_type_cleared_on_match_rebind(self):
    self.assertOnlyIn((3, 10), self.detect("""def foo() -> str:
  return ''
match 1:
  case foo:
    pass
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 10), self.detect("""def foo() -> str:
  return ''
match [1, 2]:
  case [*foo]:
    pass
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 10), self.detect("""def foo() -> str:
  return ''
match {'k': 1}:
  case {**foo}:
    pass
a = foo()
a.removeprefix('x')"""))

  def test_return_type_not_cleared_by_comprehension_scope(self):
    # Comprehension targets are scoped and do not rebind the enclosing name.
    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
[foo for foo in [1]]
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
{foo for foo in [1]}
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
{foo: 1 for foo in [1]}
a = foo()
a.removeprefix('x')"""))

    self.assertOnlyIn((3, 9), self.detect("""def foo() -> str:
  return ''
list(foo for foo in [1])
a = foo()
a.removeprefix('x')"""))

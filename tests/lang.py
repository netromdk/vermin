from vermin import BUILTIN_GENERIC_ANNOTATION_TYPES, DICT_UNION_SUPPORTED_TYPES, \
  DICT_UNION_MERGE_SUPPORTED_TYPES, dotted_name, Parser, InvalidVersionException

from .testutils import VerminTest, current_version

class VerminLanguageTests(VerminTest):
  def test_printv2(self):
    # Before 3.4 it just said "invalid syntax" and didn't hint at missing parentheses.
    if current_version() >= (3, 4):
      self.assertOnlyIn((2, 0), self.detect("print 'hello'"))

    source = "print 'hello'"
    parser = Parser(source)
    (node, mins, _novermin, _err_msg) = parser.detect(self.config)
    v = current_version()
    if v >= (3, 4):
      self.assertEqual(node, None)
      self.assertOnlyIn((2, 0), mins)
    elif (3, 0) <= v < (3, 4):  # pragma: no cover
      self.assertEqual(node, None)
      self.assertEqual(mins, [(0, 0), (0, 0)])

  def test_printv3(self):
    """Allowed in both v2 and v3."""
    visitor = self.visit("print('hello')")
    v = current_version()
    self.assertFalse(visitor.printv2())
    self.assertTrue(visitor.printv3())
    self.assertIn((v.major, 0), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 4)
  def test_print_v2_v3_mixed(self):
    """When using both v2 and v3 style it must return v2 because v3 is allowed in v2."""
    # Before 3.4 it just said "invalid syntax" and didn't hint at missing parentheses.
    self.assertOnlyIn((2, 0), self.detect("print 'hello'\nprint('hello')"))

  def test_format(self):
    visitor = self.visit("'hello {}!'.format('world')")
    self.assertTrue(visitor.format27())
    self.assertOnlyIn(((2, 7), (3, 0)), visitor.minimum_versions())

    # "{0}" is py 2.6. "{{}}" simply yields "{}" as a string value.
    visitor = self.visit("'{{}} {0}'.format('test')")
    self.assertFalse(visitor.format27())
    self.assertOnlyIn(((2, 6), (3, 0)), visitor.minimum_versions())

    # Ensure regular str formatting is ~2, ~3.
    visitor = self.visit("'%x' % 66")
    self.assertFalse(visitor.format27())
    self.assertFalse(visitor.bytesv3())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

  def test_longv2(self):
    visitor = self.visit("v = long(42)")
    self.assertTrue(visitor.longv2())
    self.assertOnlyIn((2, 0), visitor.minimum_versions())

    visitor = self.visit("v = 1\nv += long(42)")
    self.assertTrue(visitor.longv2())
    self.assertOnlyIn((2, 0), visitor.minimum_versions())

    visitor = self.visit("isinstance(42, long)")
    self.assertTrue(visitor.longv2())
    self.assertOnlyIn((2, 0), visitor.minimum_versions())

  def test_bytesv3(self):
    visitor = self.visit("s = b'hello'")
    self.assertTrue(visitor.bytesv3())
    self.assertEqual([(2, 6), (3, 0)], visitor.minimum_versions())
    visitor = self.visit("s = B'hello'")
    self.assertTrue(visitor.bytesv3())
    self.assertEqual([(2, 6), (3, 0)], visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_fstrings(self):
    visitor = self.visit("name = 'world'\nf'hello {name}'")
    self.assertTrue(visitor.fstrings())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

    visitor = self.visit("f'{f\"{3.1415:.1f}\":*^20}'")
    self.assertTrue(visitor.fstrings())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

    visitor = self.visit("f'''{\n3\n}'''")
    self.assertTrue(visitor.fstrings())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

  def test_fstrings_named_expr(self):
    if current_version() >= (3, 8):
      visitor = self.visit("f'{(x:=1)}'")
      self.assertTrue(visitor.fstrings())
      self.assertTrue(visitor.named_expressions())
      self.assertOnlyIn((3, 8), visitor.minimum_versions())

    if current_version() >= (3, 6):
      visitor = self.visit("f'{x:=10}'")
      self.assertTrue(visitor.fstrings())
      self.assertFalse(visitor.named_expressions())
      self.assertOnlyIn((3, 6), visitor.minimum_versions())

  def assert_self_doc(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_self_doc())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

  def assert_not_self_doc(self, source):
    visitor = self.visit(source)
    self.assertFalse(visitor.fstrings_self_doc())

  @VerminTest.skipUnlessVersion(3, 8)
  @VerminTest.parameterized_args([
    ("a = 1\nf'a={a}'",),
    ("name = 'world'\nf'hello={name}'",),
    ("a = 1\nf'={a}'",),
    ("a = 1\nb = 2\nf'={b}={a}'",),
    ("f'{x:=10}'",),
    ("f'hello {name!r}'",),
    ("f'val={val:.2f}'",),
    ("f'{(a+b)}={x!r}'",),
    ("a = 1\nf'{{x={a}}}'",),
    ("f'{x:.2f}'",),
    ("x = 'x'\ndef foo(shell):pass\nfoo(shell=f'a={x!r}')",),
  ])
  def test_self_doc_not_detected(self, source):
    self.config.enable_feature("fstring-self-doc")
    self.assert_not_self_doc(source)

  @VerminTest.skipUnlessVersion(3, 8)
  @VerminTest.parameterized_args([
    ("a = 1\nf'{a=}'",),
    ("name = 'world'\nf'hello {name=}'",),
    ("a = 1\nb = 2\nf'{b=}={a}'",),
    ("f'{a =}'",),
    ("f'{ a=}'",),
    ("f'{a= }'",),
    ("f'{ a = }'",),
    ("f'{1+1=}'",),
    ("f'{a+b=}'",),
    ("f'{not a=}'",),
    ("f'{10 % 5=}'",),
    ("f'{x << y=}'",),
    ("f'{a or b=}'",),
    ("f'{(1,2,3)=}'",),
    ("f'{[1,2,3]=}'",),
    ("f'{ {1,2,3}=}'",),
    ("f'{ {1:1, 2:2}=}'",),
    ("f'{0==1=}'",),
    ("f'{0<1=}'",),
    ("f'{0==1!=2=}'",),
    ("f'{3.14=:10.10}'",),
    ("f'{3.14=!s:10.10}'",),
    ("f'{x=!r}'",),
    ("f'{x=:.2f}'",),
    ("f'{x=!a:^20}'",),
    ("f'{d[\"foo\"]=:.2f}'",),
    ("f'{f\"{3.1415=:.1f}\":*^20}'",),
    ("f'{f(a=4)=}'",),
    ("f'{f(a=\"3=\")=}'",),
    ("f'{C()=!r:*^20}'",),
    ("f'{delta.days=:,d}'",),
    ("f'{user=!s}  {delta.days=:,d}'",),
    ("f'{cos(radians(theta))=:.3f}'",),
    ("f'{(a+b)=}'",),
    ("f'{d[\"foo\"]=}'",),
    ("f'i:{i=}'",),
    ("f'{1 if True else 2=}'",),
    ("f'{(d[a], None) if 42 != 84 else (1,2,3)=}'",),
    ("f'expr={ {x: y for x, y in [(1, 2) ]} = }'",),
    ("f'''{\na=\n}'''",),
    ("f\"{x = :.2f}\"",),
    ("f\"{(x) = :.2f}\"",),

    # Real-world patterns.
    ("f\"Expected {provider=} to be a class since {provider_kw=} was\"",),
    ("f\"Disposition param parsing is not linear: {d1=} vs {d2=}\"",),
    ("f\"overrun because hit {self.max_length=}\"",),
    ("f'summary: {save_count=} for {len(frames)=}'",),

    # kwarg to a user-defined function.
    ("x = 1\ndef foo(shell):pass\nfoo(shell=f\"{x=}\")",),
    ("x = 1\ndef foo(position=None, **kw):pass\nfoo(position=1, shell=f\"{x=}\")",),
  ])
  def test_self_doc_detected(self, source):
    self.config.enable_feature("fstring-self-doc")
    self.assert_self_doc(source)

  @VerminTest.skipUnlessVersion(3, 8)
  def test_self_doc_feature_flag(self):
    # Enabled by default.
    visitor = self.visit("a = 1\nf'{a=}'")
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_self_doc())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

    self.config.clear_features()
    visitor = self.visit("a = 1\nf'{a=}'")
    self.assertTrue(visitor.fstrings())
    self.assertFalse(visitor.fstrings_self_doc())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

    self.config.enable_feature("fstring-self-doc")
    visitor = self.visit("a = 1\nf'{a=}'")
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_self_doc())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

  def assert_pep701(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

  def assert_not_pep701(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.fstrings())
    self.assertFalse(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 12)
  @VerminTest.parameterized_args([
    ("f\"{chr(10)}\"",),
    ("f\"{'#notacomment'}\"",),
    ("f'hello {name}'",),
    ("f'''{x}'''",),
    ("f'''{\n3\n}'''",),

    # Mixed triple/single (valid pre-3.12).
    ('f"""outer {f"inner"}"""',),

    # Different-quote nesting (valid pre-3.12).
    ('f"outer {f\'inner\'}"',),
    ("f'outer {f\"inner\"}'",),

    # Backslash in literal, not expression.
    ("f'hello\\nworld'",),
  ])
  def test_pep701_not_detected(self, source):
    self.config.enable_feature("fstring-pep701")
    self.assert_not_pep701(source)

  @VerminTest.skipUnlessVersion(3, 12)
  @VerminTest.parameterized_args([
    # Same-quote nesting.
    ('f"outer {f"inner"}"',),
    ("f'outer {f'inner'}'",),
    ('f"""outer {f"""inner"""}"""',),
    ("f'''outer {f'''inner'''}'''",),
    ('f"1 {f"2 {f"3"}"}"',),

    # Format-spec nesting.
    ('f"{x:{f".2f"}}"',),

    # Single outer with triple inner.
    ('f"outer {f"""inner"""}"',),

    # Multi-line expressions.
    ('f"{\n1+2\n}"',),
    ("f\"{\n'''a'''\n}\"",),

    # Backslash.
    ("f\"{'\\n'.join(x)}\"",),
    ("f\"{r'\\n'}\"",),
    ('f"{a \\\n}"',),

    # Comment.
    ('f"{x  # comment\n}"',),
    ('f"{\n# comment\n1+2\n}"',),

    # String literals reusing the outer quote.
    ('f"abc {a["x"]} def"',),
    ("f'ab {a['x']} cd'",),
    ('f"{x:{"ab"}}"',),
    ('f"{x:{w["y"]}}"',),
    ('f"{d["k"]=}"',),
  ])
  def test_pep701_detected(self, source):
    self.config.enable_feature("fstring-pep701")
    self.assert_pep701(source)

  @VerminTest.skipUnlessVersion(3, 12)
  @VerminTest.parameterized_args([
    ("'lit' f\"{f\"{x}\"}\"",),
    ('"""lit""" f"{f"{x}"}"',),
    ("'''lit''' f\"{f\"{x}\"}\"",),
    ("f'{\"lit\" f'{x}'}'",),
    ('f"""{rf"""{x}"""}"""',),
    ('f"{fr"""{x}"""}"',),
    ("f'outer {rf'''{x}'''}'",),
    ('f"{F"é{fr"""{x}"""}config"}"',),
    ("('lit'\n# comment between\n f\"{f\"{x}\"}\")",),
    ("'''lit''' f\"{x\n+y}\"",),
    ('f"""{x  # c\n:>3}"""',),
  ])
  def test_pep701_implicit_concat(self, source):
    self.config.enable_feature("fstring-pep701")
    self.assert_pep701(source)

  @VerminTest.skipUnlessVersion(3, 12)
  @VerminTest.parameterized_args([
    ('f"{x\n# comment\n}"',),
    ('f"""{x\n# comment\n}"""',),
    ('f"""{x  # comment\n}"""',),
    ('f"""{x  # c\n:>3}"""',),
  ])
  def test_pep701_comment_variants(self, source):
    self.config.enable_feature("fstring-pep701")
    self.assert_pep701(source)

  @VerminTest.skipUnlessVersion(3, 12)
  def test_pep701_feature_flag(self):
    # Enabled by default.
    self.config.reset()
    visitor = self.visit('f"outer {f"inner"}"')
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    self.config.clear_features()
    visitor = self.visit('f"outer {f"inner"}"')
    self.assertTrue(visitor.fstrings())
    self.assertFalse(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

    self.config.enable_feature("fstring-pep701")
    visitor = self.visit('f"outer {f"inner"}"')
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

  # Ordinary 3.6+ valid fstrings must never be flagged as PEP 701. Especially important on pre-3.12
  # interpreters.
  @VerminTest.skipUnlessVersion(3, 6)
  @VerminTest.parameterized_args([
    ('f"{x}"',),
    ('f"{x:10}"',),
    ('f"{x:#04x}"',),
    ('f"{x!r}"',),
    ("f'{x}'",),
    ("f'{x:10}'",),
    ("f'{x!s}'",),
    ('f"{x:>#12}"',),
    ('f"{x:#x}"',),
    ('f"{x:{width}}"',),
    ('f"value: {x:#08x}"',),
    ('f"hello {name}"',),

    # Non-ASCII literal text before a field shifts AST byte-based column offsets away from
    # code-point positions. Post-3.12 parsers removed the pinned field positions, exposing the
    # format spec `#x` and similar as a false comment or backslash PEP 701 trigger.
    ('f"é{x}"',),
    ('f"é{x:#x}"',),
    ('f"é{x:#04x}"',),
    ('f"┐{x}"',),
    ('f"┐{p - 8:#x} ◂"',),
    ("f'é{x:#x}'",),
    ('rf"00:0000│\\s+{sp - 8:#x} ◂— 0"',),
    ('f"euro€ {x:#x} ~"',),
    ("f''",),
    ("f'{x}'",),

    # Pre-3.12 parsers pin every `FormattedValue` to the whole fused span, with `lineno=1` and
    # `end_lineno=N`, which previously read as a multi-line implicit string concat expression.
    ('s = (f"got {x}: "\n     f"done")',),
    ('s = (f"done"\n     f"got {x}: ")',),
    ('s = (f"{a}"\n     f"{b}")',),
    ('s = (f"{a}"\n     "literal")\n',),
    ('s = (f"done"\n     f"done")',),
    ('s = f"{a}" f"{b}"',),

    # `#` inside a format spec is spec filler text, not a comment. Valid since 3.6.
    ('f"""{x:>3  # c\n}"""',),
    ('f"""{x:{w}  # c\n}"""',),
    ('f"""{x!r:>3  # c\n}"""',),

    # Leading plain literal hides a differently-quoted nested fstring.
    ('\'pre\' f"{f\'{x}\'}"',),
    ("'''pre''' f\"{f'{x}'}\"",),

    # Format-spec nested fstrings are valid pre-3.12 even when same-quoted.
    ('f"{x:{f\'{y}\'}}"',),
    ('f"""{x:{f"{y}"}}"""',),

    # Multi-line expression in the triple-quoted trailing part of an implicit concatenation.
    ('s = f"lit {a}" f"""{b\n+ c}"""',),

    # A different quote inside a field is valid since 3.6.
    ('f"abc {a[\'x\']} def"',),
    ("f'abc {a[\"x\"]} def'",),
    ('f"{x:{w[\'y\']}}"',),
    ('f"{x:>a\'b}"',),
    ("f'{x:{w[\"y\"]}}'",),

    # Triple-quoted f-strings allow reusing their quote character in a literal.
    ('f"""abc {a["x"]} def"""',),
    ('f"""abc {a[\'x\']} def"""',),
    ("f'''abc {a['x']} def'''",),
  ])
  def test_fstrings_pep701_no_false_positives(self, source):
    self.config.enable_feature("fstring-pep701")
    visitor = self.visit(source)
    self.assertFalse(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 12)
  def test_fstrings_self_doc_and_pep701(self):
    self.config.enable_feature("fstring-self-doc")
    self.config.enable_feature("fstring-pep701")

    visitor = self.visit("a = 1\nf'{a=}'")
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_self_doc())
    self.assertFalse(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

    visitor = self.visit('f"outer {f"inner"}"')
    self.assertTrue(visitor.fstrings())
    self.assertFalse(visitor.fstrings_self_doc())
    self.assertTrue(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    # Self-doc inside PEP 701 nested fstring.
    visitor = self.visit('f"result: {f"{x=}"}"')
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_self_doc())
    self.assertTrue(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    # Same-quote nesting whose inner field is self-doc, and a backslash-in-expression combined with
    # a self-doc marker.
    visitor = self.visit('f"normal {f"{a=}"} normal"')
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_self_doc())
    self.assertTrue(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    visitor = self.visit("t = f\"{'\\InHere'=}\"")
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_self_doc())
    self.assertTrue(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    # The empty-string self-doc form reuses the outer quote for a literal, so it only parses on
    # 3.12+ as a same-quote string literal.
    visitor = self.visit('f"{""=}"')
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.fstrings_self_doc())
    self.assertTrue(visitor.fstrings_pep701())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 7)
  def test_await_in_fstring(self):
    # From 3.7, `await` may be used in expressions within f-strings.
    visitor = self.visit("async def f():\n  return f'{await g()}'")
    self.assertTrue(visitor.fstrings())
    self.assertTrue(visitor.coroutines())
    self.assertTrue(visitor.fstrings_await())
    self.assertOnlyIn((3, 7), visitor.minimum_versions())

    visitor = self.visit("async def f():\n  x = [f'{await g()}']")
    self.assertTrue(visitor.fstrings_await())
    self.assertOnlyIn((3, 7), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_await_without_fstring(self):
    visitor = self.visit("async def f():\n  await g()")
    self.assertFalse(visitor.fstrings_await())
    self.assertOnlyIn((3, 5), visitor.minimum_versions())

    # An f-string without `await` next to one stays at the f-string minimum.
    visitor = self.visit("async def f():\n  await g()\n  return f'{x}'")
    self.assertFalse(visitor.fstrings_await())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 5)
  def test_coroutines_async(self):
    visitor = self.visit("async def func():\n\tpass")
    self.assertTrue(visitor.coroutines())
    self.assertOnlyIn((3, 5), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 5)
  def test_coroutines_await(self):
    visitor = self.visit("async def func():\n\tawait something()")
    self.assertTrue(visitor.coroutines())
    self.assertOnlyIn((3, 5), visitor.minimum_versions())

  def test_async_generator(self):
    if current_version() >= (3, 6):
      visitor = self.visit("async def func():\n"
                           "  yield 42\n"
                           "  await something()")
      self.assertTrue(visitor.async_generator())
      self.assertOnlyIn((3, 6), visitor.minimum_versions())

      visitor = self.visit("async def func():\n"
                           "  yield 42\n"
                           "  async def func2():\n"
                           "    await other()")
      self.assertTrue(visitor.async_generator())
      self.assertOnlyIn((3, 6), visitor.minimum_versions())

    # 3.7 = await in comprehension.
    if current_version() >= (3, 7):
      visitor = self.visit("async def func():\n"
                           "  yield 42\n"
                           "  d = [v for v in await other()]")
      self.assertTrue(visitor.async_generator())
      self.assertTrue(visitor.await_in_comprehension())
      self.assertOnlyIn((3, 7), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_async_generator_without_await(self):
    visitor = self.visit("async def func():\n  yield 42")
    self.assertTrue(visitor.async_generator())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_async_generator_yield_from(self):
    # `yield from` inside `async def` is a syntax error at compile time, but the AST can still be
    # parsed.
    visitor = self.visit("async def func():\n  yield from g()")
    self.assertTrue(visitor.async_generator())
    self.assertTrue(visitor.yield_from())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_async_generator_nested_scopes(self):
    for body in ("  def inner():\n    yield 1",
                 "  return lambda: (yield 1)",
                 "  class C:\n    def method(self):\n      yield 1",
                 "  class C:\n    value = lambda: (yield 1)"):
      for await_statement in ("", "  await other()\n"):
        visitor = self.visit("async def func():\n" + await_statement + body)
        self.assertFalse(visitor.async_generator())
        self.assertOnlyIn((3, 5), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_async_generator_nested_defaults_and_decorators(self):
    for body in ("  inner = lambda x=(yield 1): x",
                 "  def inner(x=(yield 1)):\n    pass",
                 "  async def inner(x=(yield 1)):\n    pass",
                 "  @decorate((yield 1))\n  def inner():\n    pass",
                 "  @decorate((yield 1))\n  async def inner():\n    pass",
                 "  class C((yield object)):\n    pass",
                 "  @decorate((yield 1))\n  class C:\n    pass"):
      visitor = self.visit("async def func():\n" + body)
      self.assertTrue(visitor.async_generator())
      self.assertOnlyIn((3, 6), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_async_generator_nested_annotations(self):
    for evaluate in (False, True):
      self.config.set_eval_annotations(evaluate)
      for signature in ("inner(x: (yield 1))", "inner() -> (yield 1)"):
        visitor = self.visit("async def func():\n  def " + signature + ":\n    pass")
        self.assertTrue(visitor.async_generator())
        self.assertOnlyIn((3, 6), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 12)
  def test_async_generator_nested_type_parameter_bound(self):
    for header in ("def inner[T: (yield 1)]()", "class Inner[T: (yield 1)]"):
      visitor = self.visit("async def func():\n  " + header + ":\n    pass")
      self.assertTrue(visitor.async_generator())

  @VerminTest.skipUnlessVersion(3, 13)
  def test_async_generator_nested_type_parameter_default(self):
    visitor = self.visit("async def func():\n  def inner[T=(yield 1)]():\n    pass")
    self.assertTrue(visitor.async_generator())

  @VerminTest.skipUnlessVersion(3, 6)
  def test_async_generator_excluded_yield(self):
    for body in ("  yield 1  # novermin",
                 "  if condition:  # novermin\n    yield 1"):
      visitor = self.visit("async def func():\n" + body)
      self.assertFalse(visitor.async_generator())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 7)
  def test_async_comprehension(self):
    self.assertOnlyIn((3, 7), self.detect("[i async for i in iter() if i % 2]"))
    self.assertOnlyIn((3, 10), self.detect("[i async for i in aiter() if i % 2]"))

  @VerminTest.skipUnlessVersion(3, 7)
  def test_await_in_comprehension(self):
    visitor = self.visit("[await fun() for fun in funcs if await condition()]")
    self.assertTrue(visitor.await_in_comprehension())
    self.assertOnlyIn((3, 7), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 5)
  def test_async_for(self):
    self.assertOnlyIn((3, 5), self.detect("async def foo():\n\tasync for a in []:pass"))

  @VerminTest.skipUnlessVersion(3, 8)
  def test_continue_in_finally(self):
    visitor = self.visit("try: pass\nfinally: continue")
    self.assertTrue(visitor.continue_in_finally())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

    visitor = self.visit("for i in range(3):\n"
                         "  try:\n"
                         "    pass\n"
                         "  finally:\n"
                         "    continue")
    self.assertTrue(visitor.continue_in_finally())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

    visitor = self.visit("for i in range(3):\n"
                         "  try:\n"
                         "    pass\n"
                         "  finally:\n"
                         "    for j in []:\n"
                         "      continue")  # Skip due to inline for-loop.
    self.assertFalse(visitor.continue_in_finally())

    visitor = self.visit("for i in range(3):\n"
                         "  try:\n"
                         "    pass\n"
                         "  finally:\n"
                         "    while i < 2:\n"
                         "      continue")  # Skip due to inline while-loop.
    self.assertFalse(visitor.continue_in_finally())

    visitor = self.visit("for i in range(3):\n"
                         "  try:\n"
                         "    pass\n"
                         "  finally:\n"
                         "    for j in []:\n"
                         "      continue\n"  # Skip due to inline for-loop.
                         "    while i < 2:\n"
                         "      continue\n"  # Skip due to inline while-loop.
                         "    continue")  # Accept this one.
    self.assertTrue(visitor.continue_in_finally())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 8)
  def test_named_expressions(self):
    visitor = self.visit("a = 1\nif (b := a) == 1:\n\tprint(b)")
    self.assertTrue(visitor.named_expressions())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

  def test_kw_only_args(self):
    visitor = self.visit("def foo(a, *, b): return a + b")
    self.assertTrue(visitor.kw_only_args())
    self.assertOnlyIn((3, 0), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 8)
  def test_pos_only_args(self):
    visitor = self.visit("def foo(a, /, b): return a + b")
    self.assertTrue(visitor.pos_only_args())
    self.assertOnlyIn((3, 8), visitor.minimum_versions())

  def test_nonlocal_stmt(self):
    visitor = self.visit("def foo():\n\tlong = 1\n\tdef bar():\n\t\tnonlocal long")
    self.assertTrue(visitor.nonlocal_stmt())
    self.assertOnlyIn((3, 0), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 3)
  def test_yield_from(self):
    visitor = self.visit("def foo(x): yield from range(x)")
    self.assertTrue(visitor.yield_from())
    self.assertOnlyIn((3, 3), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 0)
  def test_raise_cause(self):
    visitor = self.visit("raise Exception() from ValueError")
    self.assertTrue(visitor.raise_cause())
    self.assertFalse(visitor.raise_from_none())
    self.assertOnlyIn((3, 0), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 3)
  def test_raise_from_none(self):
    visitor = self.visit("raise Exception() from None")
    self.assertTrue(visitor.raise_cause())
    self.assertTrue(visitor.raise_from_none())
    self.assertOnlyIn((3, 3), visitor.minimum_versions())

  def test_set_literals(self):
    visitor = self.visit("{1}")
    self.assertTrue(visitor.set_literals())
    self.assertEqual([(2, 7), (3, 0)], visitor.minimum_versions())

  def test_set_comprehension(self):
    visitor = self.visit("{key for ld in lod for key, value in ld.items()}")
    self.assertTrue(visitor.set_comprehension())
    self.assertEqual([(2, 7), (3, 0)], visitor.minimum_versions())

  def test_dict_comprehension(self):
    visitor = self.visit("{key: value for ld in lod for key, value in ld.items()}")
    self.assertTrue(visitor.dict_comprehension())
    self.assertEqual([(2, 7), (3, 0)], visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 5)
  def test_infix_matrix_multiplication(self):
    visitor = self.visit("M @ N")
    self.assertTrue(visitor.infix_matrix_multiplication())
    self.assertOnlyIn((3, 5), visitor.minimum_versions())

  def test_str_from_type(self):
    visitor = self.visit("\"\".zfill(1)")
    self.assertIn("str.zfill", visitor.members())
    visitor = self.visit("str().zfill(1)")
    self.assertIn("str.zfill", visitor.members())

  def test_list_from_type(self):
    visitor = self.visit("[].clear()")
    self.assertIn("list.clear", visitor.members())
    visitor = self.visit("list().clear()")
    self.assertIn("list.clear", visitor.members())

  def test_dict_from_type(self):
    visitor = self.visit("{}.pop()")
    self.assertIn("dict.pop", visitor.members())
    visitor = self.visit("dict().pop()")
    self.assertIn("dict.pop", visitor.members())

  def test_set_from_type(self):
    visitor = self.visit("{1}.isdisjoint()")
    self.assertIn("set.isdisjoint", visitor.members())
    visitor = self.visit("set().isdisjoint()")
    self.assertIn("set.isdisjoint", visitor.members())

  def test_frozenset_from_type(self):
    visitor = self.visit("frozenset().isdisjoint()")
    self.assertIn("frozenset.isdisjoint", visitor.members())

  def test_int_from_type(self):
    visitor = self.visit("(1).bit_length()")
    self.assertIn("int.bit_length", visitor.members())
    visitor = self.visit("int().bit_length()")
    self.assertIn("int.bit_length", visitor.members())

  def test_float_from_type(self):
    visitor = self.visit("(4.2).hex()")
    self.assertIn("float.hex", visitor.members())
    visitor = self.visit("float().hex()")
    self.assertIn("float.hex", visitor.members())

  def test_bytes_from_type(self):
    visitor = self.visit("b'hello'.hex()")
    self.assertIn("bytes.hex", visitor.members())
    visitor = self.visit("bytes().hex()")
    self.assertIn("bytes.hex", visitor.members())

  def test_bytearray_from_type(self):
    visitor = self.visit("bytearray(b'hello').hex()")
    self.assertIn("bytearray.hex", visitor.members())
    visitor = self.visit("bytearray().hex()")
    self.assertIn("bytearray.hex", visitor.members())

  def test_bool_from_type(self):
    visitor = self.visit("bool()")
    self.assertIn("bool", visitor.members())

  def test_memoryview_from_type(self):
    visitor = self.visit("memoryview(b'hello').release()")
    self.assertIn("memoryview.release", visitor.members())

  @VerminTest.parameterized_args([
    ["with func():\n  pass"],
    ["with a as (b, c): pass"],
    ["with a as b:\n\twith c as d:\n\t\tpass"],
  ])
  def test_with_statement(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.with_statement())
    self.assertFalse(visitor.multi_withitem())
    self.assertFalse(visitor.with_parentheses())
    self.assertOnlyIn([(2, 5), (3, 0)], visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 3)  # See `visit_With` for reason for only testing on 3.3+.
  @VerminTest.parameterized_args([
    ["with a, b: pass"],
    ["with a, b as c: pass"],
    ["with a as b, c: pass"],
    ["with a as b, c as d: pass"],
  ])
  def test_multi_withitem(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.with_statement())
    self.assertTrue(visitor.multi_withitem())
    self.assertFalse(visitor.with_parentheses())
    self.assertOnlyIn([(2, 7), (3, 1)], visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 9)
  @VerminTest.parameterized_args([
    ["with (a, b): pass"],
    ["with (a, b as c): pass"],
    ["with (a as b, c): pass"],
    ["with (a as b, c as d): pass"],
    ["""with \
  (a, b): pass"""],
    ["""with \
  (a, b as c): pass"""],
    ["""with \
  (\
  a, b): pass"""],
    ["""with \
  (\
  a, b as c): pass"""],
    ["""with \
  \
  (a, b): pass"""],
    ["""with \
  \
  (a, b as c): pass"""],
    ["with(a, b): pass"],
    ["with    (a, b): pass"],
  ])
  def test_with_parentheses(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.with_statement())
    self.assertTrue(visitor.multi_withitem())
    self.assertTrue(visitor.with_parentheses())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 9)
  def test_with_parentheses_first_match(self):
    self.config.set_verbose(3)  # show lines
    visitor = self.visit("""with (a as b, c as d): pass
with a as b, c as d: pass""")
    self.assertTrue(visitor.with_statement())
    self.assertTrue(visitor.multi_withitem())
    self.assertTrue(visitor.with_parentheses())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    self.assertEqual(visitor.output_text(), """L1: `with` requires 2.5, 3.0
L1: multiple context expressions in a `with` statement require 2.7, 3.1
L1: multiple context expressions in a `with` statement with parentheses require !2, 3.9
L2: `with` requires 2.5, 3.0
L2: multiple context expressions in a `with` statement require 2.7, 3.1
""")

  @VerminTest.skipUnlessVersion(3, 9)
  def test_with_parentheses_second_match(self):
    self.config.set_verbose(3)  # show lines
    visitor = self.visit("""with a as b, c as d: pass
with (a as b, c as d): pass""")
    self.assertTrue(visitor.with_statement())
    self.assertTrue(visitor.multi_withitem())
    self.assertTrue(visitor.with_parentheses())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    self.assertEqual(visitor.output_text(), """L1: `with` requires 2.5, 3.0
L1: multiple context expressions in a `with` statement require 2.7, 3.1
L2: `with` requires 2.5, 3.0
L2: multiple context expressions in a `with` statement require 2.7, 3.1
L2: multiple context expressions in a `with` statement with parentheses require !2, 3.9
""")

  @VerminTest.skipUnlessVersion(3, 5)
  @VerminTest.parameterized_args([
    ["""async def foo():
  async with func(): pass"""],
    ["""async def foo():
  async with a as (b, c): pass"""],
    ["""async def foo():
  async with a as b:
    with c as d: pass"""],
  ])
  def test_async_with_statement(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.async_with_statement())
    self.assertFalse(visitor.multi_withitem())
    self.assertFalse(visitor.with_parentheses())
    self.assertOnlyIn((3, 5), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 5)
  @VerminTest.parameterized_args([
    ["""async def foo():
  async with a, b: pass"""],
    ["""async def foo():
  async with a, b as c: pass"""],
    ["""async def foo():
  async with a as b, c: pass"""],
    ["""async def foo():
  async with a as b, c as d: pass"""],
  ])
  def test_async_multi_withitem(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.async_with_statement())
    self.assertTrue(visitor.multi_withitem())
    self.assertFalse(visitor.with_parentheses())
    self.assertOnlyIn((3, 5), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 9)
  @VerminTest.parameterized_args([
    ["""async def foo():
  async with (a, b): pass"""],
    ["""async def foo():
  async with (a, b as c): pass"""],
    ["""async def foo():
  async with (a as b, c): pass"""],
    ["""async def foo():
  async with (a as b, c as d): pass"""],
    ["""async def foo():
  async with \
  (a, b): pass"""],
    ["""async def foo():
  async with \
  (a, b as c): pass"""],
    ["""async def foo():
  async with \
  (\
  a, b): pass"""],
    ["""async def foo():
  async with \
  (\
  a, b as c): pass"""],
    ["""async def foo():
  async with \
  \
  (a, b): pass"""],
    ["""async def foo():
  async with \
  \
  (a, b as c): pass"""],
  ])
  def test_async_with_parentheses(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.async_with_statement())
    self.assertTrue(visitor.multi_withitem())
    self.assertTrue(visitor.with_parentheses())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

  def test_generalized_unpacking(self):
    if current_version() >= (3, 5):
      visitor = self.visit("(*range(4), 4)")  # tuple
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("(4, *range(4))")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("(*range(4),)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("(*(1,),)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("(*(1, 2),)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("(0, *(1, 2))")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("(*(1, 2), 3)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("(0, *(1, 2), 3)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("(*(1, 2), *(3, 4))")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[*range(4), 4]")  # list
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[4, *range(4)]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[*range(4)]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[*[1]]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[*[1, 2]]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[0, *[1, 2]]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[*[1, 2], 3]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[0, *[1, 2], 3]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[*[1, 2], *[3, 4]]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{*range(4), 4}")  # set
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{4, *range(4)}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{*range(4)}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{*{1}}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{*{1, 2}}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{0, *{1, 2}}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{*{1, 2}, 3}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{0, *{1, 2}, 3}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{*{1, 2}, *{3, 4}}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{'x': 1, **{'y': 2}}")  # dict
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{**{'y': 2}, 'x': 1}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{**{1: 1}}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{**{1: 1, 2: 2}}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{0: 0, **{1: 1, 2: 2}}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{**{1: 1, 2: 2}, 3: 3}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{0: 0, **{1: 1, 2: 2}, 3: 3}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("{**{1: 1, 2: 2}, **{3: 3, 4: 4}}")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("[*{1,2,3}, *(1,2,3), *[1,2,3], *range(3)]")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("print(*(1,))")
      self.assertFalse(visitor.generalized_unpacking())

      visitor = self.visit("print(*(1, 2))")
      self.assertFalse(visitor.generalized_unpacking())

      visitor = self.visit("print(0, *(1, 2))")
      self.assertFalse(visitor.generalized_unpacking())

      visitor = self.visit("print(*(1, 2), 3)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("print(0, *(1, 2), 3)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("print(*(1, 2), *(3, 4))")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("dict(**{'b': 1, 'c': 2}, d=3)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("dict(a=0, **{'b': 1, 'c': 2}, d=3)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("dict(**{'b': 1, 'c': 2}, **{'d': 3, 'e': 4})")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("foo(0, *(1, 2), 3, a=1, **{'b': 2, 'c': 3})")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("foo(0, *(1, 2), a=1, **{'b': 2, 'c': 3}, d=4)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("function(*arguments, argument)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("function(**kw_arguments, **more_arguments)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("function(**{'x': 42}, arg=84)")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("z = *x, y")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

      visitor = self.visit("*x, y = *u, *v")
      self.assertTrue(visitor.generalized_unpacking())
      self.assertOnlyIn((3, 5), visitor.minimum_versions())

    visitor = self.visit("dict(**{'b': 1})")
    self.assertFalse(visitor.generalized_unpacking())

    visitor = self.visit("dict(**{'b': 1, 'c': 2})")
    self.assertFalse(visitor.generalized_unpacking())

    visitor = self.visit("dict(a=0, **{'b': 1, 'c': 2})")
    self.assertFalse(visitor.generalized_unpacking())

    visitor = self.visit("foo(0, *(1, 2), a=1, **{'b': 2, 'c': 3})")
    self.assertFalse(visitor.generalized_unpacking())

    visitor = self.visit("function(arg=84, **{'x': 42})")
    self.assertFalse(visitor.generalized_unpacking())

    visitor = self.visit("d = {'a': 'b'}\ndict(**d)")
    self.assertFalse(visitor.generalized_unpacking())

  @VerminTest.parameterized_args([
    ["*x, y = [1, 2, 3]"],
    ["a, *b = 'hello'"],
    ["([x, *y], z) = ((1, 2), 3)"],
    ["for *x, in [[1]]: pass"],
    ["for a, *b in [(1, 2, 3), (4, 5, 6, 7)]: pass"],
    ["[x for *x, in [[1]]]"],
    ["{x for *x, in [[1]]}"],
    ["(x for *x, in [[1]])"],
  ])
  def test_unpacking_assignment(self, source):
    # Starred expressions are allowed as assignments targets 3.0+, but generalized unpacking from
    # 3.5+.
    visitor = self.visit(source)
    self.assertTrue(visitor.unpacking_assignment(), msg=source)
    self.assertFalse(visitor.generalized_unpacking(), msg=source)
    self.assertOnlyIn((3, 0), visitor.minimum_versions(), msg=source)

  @VerminTest.skipUnlessVersion(3, 11)
  @VerminTest.parameterized_args([
    ["grid[1, *rest]"],
    ["grid[*rest]"],
    ["grid[:, *rest]"],
    ["grid[(1), *f()]"],
    ["grid[1,\n *rest] = value"],
    ["def f(*args: tuple[int, *Ts]): pass"],
  ])
  def test_starred_subscript(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.starred_subscript(), msg=source)
    self.assertFalse(visitor.starred_vararg_annotation(), msg=source)
    self.assertOnlyIn((3, 11), visitor.minimum_versions(), msg=source)

  @VerminTest.skipUnlessVersion(3, 5)
  @VerminTest.parameterized_args([
    ["grid[(1, *rest)]"],
    ["grid[(*rest,)]"],
    ["grid[((1,\n *rest))]"],
    ["grid[1, (*rest,)]"],
    [b"\xef\xbb\xbfgrid[(1, *rest)]"],
    [b"# coding: latin-1\ngrid[(\"\xe9\", *rest)]"],
  ])
  def test_tuple_unpacking_in_subscript(self, source):
    visitor = self.visit(source)
    self.assertFalse(visitor.starred_subscript(), msg=source)
    self.assertOnlyIn((3, 5), visitor.minimum_versions(), msg=source)

  @VerminTest.skipUnlessVersion(3, 11)
  @VerminTest.parameterized_args([
    ["def f(*args: *tuple[int, str]): return args", False],
    ["def f(*args: *tuple[int, str]): return args", True],
    ["async def f(*args: *Ts): pass", False],
    ["async def f(*args: *Ts): pass", True],
  ])
  def test_starred_vararg_annotation(self, source, evaluate):
    self.config.set_eval_annotations(evaluate)
    visitor = self.visit(source)
    self.assertTrue(visitor.starred_vararg_annotation(), msg=source)
    self.assertFalse(visitor.starred_subscript(), msg=source)
    self.assertOnlyIn((3, 11), visitor.minimum_versions(), msg=source)

  @VerminTest.parameterized_args([
    ["def f(*args: tuple[int, str]): pass"],
    ["def f(**kwargs: tuple[int, str]): pass"],
  ])
  def test_no_starred_vararg_annotation(self, source):
    visitor = self.visit(source)
    self.assertFalse(visitor.starred_vararg_annotation(), msg=source)
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions(), msg=source)

  def test_ellipsis_in_slices(self):
    visitor = self.visit('x[...]')
    self.assertFalse(visitor.ellipsis_out_of_slices())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

    visitor = self.visit('x[a, ..., b]')
    self.assertFalse(visitor.ellipsis_out_of_slices())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

  def test_ellipsis_out_of_slices(self):
    visitor = self.visit('...')
    self.assertTrue(visitor.ellipsis_out_of_slices())
    self.assertOnlyIn((3, 0), visitor.minimum_versions())

    visitor = self.visit('x[[...]]')
    self.assertTrue(visitor.ellipsis_out_of_slices())
    self.assertOnlyIn((3, 0), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 12)
  def test_type_alias_statement(self):
    visitor = self.visit('type X = int')
    self.assertTrue(visitor.type_alias_statement())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    visitor = self.visit('type Point = tuple[float, float]')
    self.assertTrue(visitor.type_alias_statement())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    visitor = self.visit('type(X)')
    self.assertFalse(visitor.type_alias_statement())

    # Plain syntax errors.
    visitor = self.visit('type "X = int"')
    self.assertEqual([(0, 0), (0, 0)], visitor)

    visitor = self.visit('type "Point = tuple[float, float]"')
    self.assertEqual([(0, 0), (0, 0)], visitor)

    visitor = self.visit('type "Po_int = tuple[float, float]"')
    self.assertEqual([(0, 0), (0, 0)], visitor)

  def test_type_alias_statement_invalid_syntax(self):
    """Prior to 3.12 it would yield SyntaxError: invalid syntax for type alias statements."""
    cv = current_version()
    if cv.major == 3 and cv.minor <= 11:
      self.assertOnlyIn((3, 12), self.detect("type X = int"))
      self.assertOnlyIn((3, 12), self.detect("type Point = tuple[float, float]"))

      # Plain syntax errors.
      self.assertEqual([(0, 0), (0, 0)], self.detect("type 'X = int'"))
      self.assertEqual([(0, 0), (0, 0)], self.detect("type 'Point = tuple[float, float]'"))
      self.assertEqual([(0, 0), (0, 0)], self.detect("type 'Po_int = tuple[float, float]'"))

  @VerminTest.skipUnlessVersion(3, 12)
  def test_type_alias_statement_class_scope_lambda(self):
    # Type alias not in a class scope.
    visitor = self.visit("type Alias = lambda: T")
    self.assertTrue(visitor.type_alias_statement())
    self.assertFalse(visitor.type_alias_statement_class_scope_lambda())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())
    visitor = self.visit("type Alias = [l for l in [lambda: T]]")
    self.assertTrue(visitor.type_alias_statement())
    self.assertFalse(visitor.type_alias_statement_class_scope_lambda())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    # Type alias with lambda not in a class scope but with a nested one without.
    visitor = self.visit("""
type Alias = lambda: T
class A[T]:
  type Alias = T
""")
    self.assertTrue(visitor.type_alias_statement())
    self.assertFalse(visitor.type_alias_statement_class_scope_lambda())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    # Type alias in a class scope.
    visitor = self.visit("""
class A[T]:
  type Alias = lambda: T
""")
    self.assertTrue(visitor.type_alias_statement())
    self.assertTrue(visitor.type_alias_statement_class_scope_lambda())
    self.assertOnlyIn((3, 13), visitor.minimum_versions())
    visitor = self.visit("""
class A[T]:
  type Alias = [l for l in [lambda: T]]
""")
    self.assertTrue(visitor.type_alias_statement())
    self.assertTrue(visitor.type_alias_statement_class_scope_lambda())
    self.assertOnlyIn((3, 13), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 14)
  def test_template_string_literal(self):
    visitor = self.visit("t'hello'")
    self.assertTrue(visitor.template_string_literal())
    self.assertOnlyIn((3, 14), visitor.minimum_versions())

    visitor = self.visit("t'hello {var}'")
    self.assertTrue(visitor.template_string_literal())
    self.assertOnlyIn((3, 14), visitor.minimum_versions())

    visitor = self.visit("""
from string.templatelib import Interpolation

def lower_upper(template):
    parts = []
    for part in template:
        if isinstance(part, Interpolation):
            parts.append(str(part.value).upper())
        else:
            parts.append(part.lower())
    return ''.join(parts)

name = 'Wenslydale'
template = t'Mister {name}'
assert lower_upper(template) == 'mister WENSLYDALE'
""")
    self.assertTrue(visitor.template_string_literal())
    self.assertOnlyIn((3, 14), visitor.minimum_versions())

    visitor = self.visit("""
attributes = {'src': 'test.jpg', 'alt': 'test test'}
template = t'<img {attributes}>'
assert html(template) == '<img src="test.jpg" alt="test test" />'
""")
    self.assertTrue(visitor.template_string_literal())
    self.assertOnlyIn((3, 14), visitor.minimum_versions())

    # f-strings are not t-strings
    visitor = self.visit("f'hello'")
    self.assertFalse(visitor.template_string_literal())

  @VerminTest.skipUnlessVersion(3, 15)
  @VerminTest.parameterized_args([
    ("[*x for x in range(10)]",),
    ("{*x for x in range(10)}",),
    ("(*x for x in range(10))",),
    ("{**d for d in items}",),
    ("[[*y for y in x] for x in z]",),
  ])
  def test_unpacking_in_comprehension(self, source):
    visitor = self.visit(source)
    self.assertTrue(visitor.unpacking_in_comprehension(), source)
    self.assertOnlyIn((3, 15), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 5)
  @VerminTest.parameterized_args([
    ("[print(i, *foo) for i in range(5)]",),
    ("[f(*x) for x in y]",),
    ("[x for x in g(*foo)]",),
    ("[[*a, *b] for x in range(3)]",),
    ("[x for x in range(10)]",),
  ])
  def test_unpacking_in_comprehension_false_positives(self, source):
    visitor = self.visit(source)
    self.assertFalse(visitor.unpacking_in_comprehension(), source)

  @VerminTest.skipUnlessVersion(3, 15)
  def test_lazy_imports(self):
    visitor = self.visit("lazy import foo")
    self.assertTrue(visitor.lazy_imports())
    self.assertOnlyIn((3, 15), visitor.minimum_versions())

    visitor = self.visit("lazy from bar import foo")
    self.assertTrue(visitor.lazy_imports())
    self.assertOnlyIn((3, 15), visitor.minimum_versions())

    visitor = self.visit("import foo")
    self.assertFalse(visitor.lazy_imports())

  def test_lazy_modules(self):
    visitor = self.visit("__lazy_modules__ = []")
    self.assertTrue(visitor.lazy_modules())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

    visitor = self.visit("__all__ = []")
    self.assertFalse(visitor.lazy_modules())

  def test_lazy_modules_verbose(self):
    self.config.set_verbose(3)
    visitor = self.visit("__lazy_modules__ = ['json']")
    self.assertTrue(visitor.lazy_modules())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

    # Detected and shown, but without a version requirement.
    self.assertEqual(visitor.output_text(), """L1: `__lazy_modules__`
""")

  def test_slice_subscription(self):
    visitor = self.visit("x = slice[1:2:3]")
    self.assertTrue(visitor.slice_subscription())
    self.assertOnlyIn((3, 15), visitor.minimum_versions())

    visitor = self.visit("x = slice(1, 2, 3)")
    self.assertFalse(visitor.slice_subscription())

  @VerminTest.skipUnlessVersion(3, 5)
  def test_bytes_format(self):
    visitor = self.visit("b'%x' % 10")
    self.assertTrue(visitor.bytes_format())
    self.assertOnlyIn(((2, 6), (3, 5)), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 5)
  def test_bytearray_format(self):
    visitor = self.visit("bytearray(b'%x') % 10")
    self.assertTrue(visitor.bytearray_format())
    self.assertOnlyIn((3, 5), visitor.minimum_versions())

  def test_bytes_directives(self):
    visitor = self.visit("b'%b %x'")
    self.assertOnlyIn(("b", "x"), visitor.bytes_directives())
    visitor = self.visit("b'%4b'")
    self.assertOnlyIn(("b",), visitor.bytes_directives())
    visitor = self.visit("b'%4b'")
    self.assertOnlyIn(("b",), visitor.bytes_directives())
    visitor = self.visit("b'%#4b'")
    self.assertOnlyIn(("b",), visitor.bytes_directives())
    visitor = self.visit("b'%04b'")
    self.assertOnlyIn(("b",), visitor.bytes_directives())
    visitor = self.visit("b'%.4f'")
    self.assertOnlyIn(("f",), visitor.bytes_directives())
    visitor = self.visit("b'%-4f'")
    self.assertOnlyIn(("f",), visitor.bytes_directives())
    visitor = self.visit("b'%  f'")
    self.assertOnlyIn(("f",), visitor.bytes_directives())
    visitor = self.visit("b'%+f'")
    self.assertOnlyIn(("f",), visitor.bytes_directives())

  def test_detect_raise_members(self):
    visitor = self.visit("raise ModuleNotFoundError")
    self.assertOnlyIn("ModuleNotFoundError", visitor.members())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

  def test_detect_except_members(self):
    visitor = self.visit("try: pass\nexcept ModuleNotFoundError: pass")
    self.assertOnlyIn("ModuleNotFoundError", visitor.members())
    self.assertOnlyIn((3, 6), visitor.minimum_versions())

    # Issue 69 example where `file` would get incorrectly seen as Python 2's builtin function
    # instead of a name defined in the for-loop. The fix is to only look for members in the type
    # branch of exception handlers.
    visitor = self.visit("""
for file in ['foo']:
  try:
    1 / 0
  except ZeroDivisionError:
    print(file)
""")
    self.assertNotIn("file", visitor.members())

  def test_dict_union(self):
    visitor = self.visit("{'a':1} | {'b':2}")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = {'a':1}\nb = {'b':2}\na | b")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = {'a':1}\na | {'b':2}")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = {'a':1}\n{'b':2} | a")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("dict() | dict()")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = dict()\nb = dict()\na | b")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = dict()\na | dict()")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = dict()\ndict() | a")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("{} | dict() | {}")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("(lambda: {})() | {}")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("(lambda: {} | dict())()")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("{} | (1,{},'a')[1]")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("{} | (1,{},'a')[0]")
    self.assertFalse(visitor.dict_union())
    visitor = self.visit("{} | [1,{},'a'][1]")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("[1,(lambda:{1:2})(),3][1] | {2:3}")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    # Builtin types were modified to support "|".
    visitor = self.visit("from types import MappingProxyType\nm=MappingProxyType({})\nm|{}")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("from types import MappingProxyType\nm=MappingProxyType({})\n{}|m")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("from types import MappingProxyType\nMappingProxyType({})|{}")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("from types import MappingProxyType\n{}|MappingProxyType({})")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("from types import MappingProxyType as MPT\nMPT({})|{}")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("from types import MappingProxyType as MPT\n{}|MPT({})")
    self.assertTrue(visitor.dict_union())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    for typ in DICT_UNION_SUPPORTED_TYPES:
      names = typ.split(".")
      src = "from {} import {} as X\nX() | dict()".format(dotted_name(names[:-1]), names[-1])
      visitor = self.visit(src)
      self.assertTrue(visitor.dict_union(), msg=src)
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

  def test_dict_union_merge(self):
    visitor = self.visit("a = {'a':1}\na |= {'b':2}")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = {'a':1}\nb = {'b':2}\na |= b")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = dict()\na |= dict()")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = dict()\nb = dict()\na |= b")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = {}\nfor b in ({}, {}, {}):\n\ta |= b")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = {}\nfor b in [{}, {}, {}]:\n\ta |= b")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = {}\nb = {}\nfor c in (b,):\n\ta |= c")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = {}\na |= (lambda:{})()")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("a = 1\nfor a in [{}]:\n\tfor b in ({},):\n\t\ta |= b")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    # Builtin types were modified to also support "|=".
    visitor = self.visit("from os import environ\nos.environ |= {'var':'val'}")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("from os import environ\ne=os.environ\ne |= {}")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())
    visitor = self.visit("from os import environ as e\ne |= {}")
    self.assertTrue(visitor.dict_union_merge())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    for typ in DICT_UNION_MERGE_SUPPORTED_TYPES:
      names = typ.split(".")
      src = "from {} import {} as X\nx = X()\nx |= dict()".\
        format(dotted_name(names[:-1]), names[-1])
      visitor = self.visit(src)
      self.assertTrue(visitor.dict_union_merge(), msg=src)
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

  @VerminTest.parameterized_args([
    ("import contextvars\ncontextvars.ContextVar[str]",),
    ("import contextvars as cv\ncv.ContextVar[str]",),
    ("from contextvars import ContextVar\nContextVar[str]",),
    ("from contextvars import ContextVar as CV\nCV[str]",),
    ("import contextvars\ndef test() -> contextvars.ContextVar[str]: pass",),
  ])
  def test_contextvar_generic_annotation(self, source):
    self.config.set_eval_annotations(True)
    visitor = self.visit(source)
    self.assertFalse(visitor.builtin_generic_type_annotations(), msg=source)
    self.assertOnlyIn((3, 7), visitor.minimum_versions(), msg=source)

  @VerminTest.parameterized_args([
    ("import contextvars\ncontextvars.ContextVar[list[str]]",),
    ("from contextvars import ContextVar\nContextVar[dict[str, int]]",),
    ("import contextvars\ncontextvars.Token[str]",),
  ])
  def test_contextvar_annotation_requires_newer_nested_type(self, source):
    self.config.set_eval_annotations(True)
    visitor = self.visit(source)
    self.assertTrue(visitor.builtin_generic_type_annotations(), msg=source)
    self.assertOnlyIn((3, 9), visitor.minimum_versions(), msg=source)

  def test_contextvar_name_rebound_to_builtin_generic(self):
    self.config.set_eval_annotations(True)
    visitor = self.visit("from contextvars import ContextVar\nContextVar = list\nContextVar[str]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

  @VerminTest.parameterized_args([
    ("import contextvars\ncontextvars.ContextVar = list\ncontextvars.ContextVar[str]",),
    ("import contextvars as cv\ncv.ContextVar = list\ncv.ContextVar[str]",),
    ("import contextvars\ncontextvars.ContextVar = dict\ncontextvars.ContextVar[str, int]",),
    ("import contextvars\ncontextvars.ContextVar = ContextVar = list\n"
     "contextvars.ContextVar[str]",),
  ])
  def test_contextvar_attribute_rebound_to_builtin_generic(self, source):
    self.config.set_eval_annotations(True)
    visitor = self.visit(source)
    self.assertTrue(visitor.builtin_generic_type_annotations(), msg=source)
    self.assertOnlyIn((3, 9), visitor.minimum_versions(), msg=source)

  def test_builtin_generic_type_annotation(self):
    # For each type, either use directly if builtin or import and then use. And the fully-qualified
    # variant.
    # Examples:
    # -  from re import Match
    #    Match[str]
    # -  import re
    #    re.Match[str]
    # -  tuple[str]

    # The following annotations are only requiring 3.9 when evaluated, which doesn't happen at
    # definition time.

    # Spot test without annotations evaluation enabled first.
    self.config.set_eval_annotations(False)
    visitor = self.visit("dict[str, list[int]]")
    self.assertFalse(visitor.builtin_generic_type_annotations())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

    visitor = self.visit("from contextvars import Token as TK\nTK[str]")
    self.assertFalse(visitor.builtin_generic_type_annotations())
    self.assertTrue(visitor.maybe_annotations())
    self.assertEqual([None, (3, 7)], visitor.minimum_versions())

    # Instruct to eval annotations even though they aren't directly since that is
    # what this test is about.
    self.config.set_eval_annotations(True)

    for typ in BUILTIN_GENERIC_ANNOTATION_TYPES:
      names = [typ]
      src = ""
      if "." in typ:
        names = typ.split(".")
        src = "from {} import {}\n".format(dotted_name(names[:-1]), names[-1])
      src += "{}[str]".format(names[-1])
      visitor = self.visit(src)
      self.assertTrue(visitor.builtin_generic_type_annotations(), msg=src)
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      if len(names) > 1:
        src = "import {}\n{}[str]".format(dotted_name(names[:-1]), dotted_name(names))
        visitor = self.visit(src)
        self.assertTrue(visitor.builtin_generic_type_annotations(), msg=src)
        self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("class A: pass\nA[str]")
    self.assertFalse(visitor.builtin_generic_type_annotations())

    # Ignore user-defined types that clash with builtin types.
    visitor = self.visit("class dict: pass\ndict[str]")
    self.assertFalse(visitor.builtin_generic_type_annotations())

    visitor = self.visit("dict[str, list[int]]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("tuple[int, ...]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("from collections import ChainMap\nChainMap[str, list[str]]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    # Aliased imported generic members are resolved via `module_as_name`.
    visitor = self.visit("from contextvars import Token as TK\nTK[str]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("from collections import deque as D\nD[str]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("from collections.abc import Mapping as M\nM[str, int]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("from collections import deque as D\nx = D[str]()")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    # An alias to a non-generic member must not be reported as a generic annotation.
    visitor = self.visit("from contextvars import Context as C\nC[str]")
    self.assertFalse(visitor.builtin_generic_type_annotations())

    # Non-catalog full names still fall through to `name_res_type`.
    visitor = self.visit("from some_module import Thing as T\nT = dict\nT[str]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("from some_module import Thing\nThing = dict\nThing[str]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("l = list[str]()")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("import types\nisinstance(list[str], types.GenericAlias)")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("l = list\nl[-1]")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    # Not a result because a list instance rather than list type is used.
    visitor = self.visit("l = [1,2,3]\nl[-1]")
    self.assertFalse(visitor.builtin_generic_type_annotations())

    visitor = self.visit("""import collections
collections.ChainMap[str]
""")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

    visitor = self.visit("""import collections.abc
collections.abc.Reversible[int]
""")
    self.assertTrue(visitor.builtin_generic_type_annotations())
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

  def test_issue_66_annotations(self):
    self.assertOnlyIn((3, 7), self.detect("""
from __future__ import annotations

def foo() -> list[int]:
    return [0]

foo()"""))

    self.config.set_eval_annotations(True)
    self.assertOnlyIn((3, 9), self.detect("""
from __future__ import annotations
import typing

def foo() -> list[int]:
    return [0]

typing.get_type_hints(foo)"""))

  def test_function_decorators(self):
    visitor = self.visit("def foo(): pass")
    self.assertFalse(visitor.function_decorators())

    visitor = self.visit("@f\ndef foo(): pass")
    self.assertTrue(visitor.function_decorators())
    self.assertOnlyIn(((2, 4), (3, 0)), visitor.minimum_versions())

    visitor = self.visit("@button_0.clicked.connect\ndef foo(): pass")
    self.assertTrue(visitor.function_decorators())
    self.assertOnlyIn(((2, 4), (3, 0)), visitor.minimum_versions())

    visitor = self.visit("@eval('buttons[1].clicked.connect')\ndef foo(): pass")
    self.assertTrue(visitor.function_decorators())
    self.assertOnlyIn(((2, 4), (3, 0)), visitor.minimum_versions())

    visitor = self.visit("@x.y(func)\ndef foo(): pass")
    self.assertTrue(visitor.function_decorators())
    self.assertOnlyIn(((2, 4), (3, 0)), visitor.minimum_versions())

  def test_class_decorators(self):
    visitor = self.visit("class A: pass")
    self.assertFalse(visitor.class_decorators())

    visitor = self.visit("@f\nclass A: pass")
    self.assertTrue(visitor.class_decorators())
    self.assertOnlyIn(((2, 6), (3, 0)), visitor.minimum_versions())

    visitor = self.visit("@button_0.clicked.connect\nclass A: pass")
    self.assertTrue(visitor.class_decorators())
    self.assertOnlyIn(((2, 6), (3, 0)), visitor.minimum_versions())

    visitor = self.visit("@eval('buttons[1].clicked.connect')\nclass A: pass")
    self.assertTrue(visitor.class_decorators())
    self.assertOnlyIn(((2, 6), (3, 0)), visitor.minimum_versions())

    visitor = self.visit("@x.y(func)\nclass A: pass")
    self.assertTrue(visitor.class_decorators())
    self.assertOnlyIn(((2, 6), (3, 0)), visitor.minimum_versions())

  def test_relaxed_decorators(self):
    visitor = self.visit("@f\ndef foo(): pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@button_0.clicked.connect\ndef foo(): pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@eval('buttons[1].clicked.connect')\ndef foo(): pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@_(buttons[0].clicked.connect)\ndef foo(): pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@functools.wraps(func)\ndef foo(): pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@f\nclass foo: pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@button_0.clicked.connect\nclass foo: pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@eval('buttons[1].clicked.connect')\nclass foo: pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@_(buttons[0].clicked.connect)\nclass foo: pass")
    self.assertFalse(visitor.relaxed_decorators())

    visitor = self.visit("@functools.wraps(func)\nclass foo: pass")
    self.assertFalse(visitor.relaxed_decorators())

    if current_version() >= (3, 6):
      visitor = self.visit("@f\nasync def foo(): pass")
      self.assertFalse(visitor.relaxed_decorators())

      visitor = self.visit("@button_0.clicked.connect\nasync def foo(): pass")
      self.assertFalse(visitor.relaxed_decorators())

      visitor = self.visit("@eval('buttons[1].clicked.connect')\nasync def foo(): pass")
      self.assertFalse(visitor.relaxed_decorators())

      visitor = self.visit("@_(buttons[0].clicked.connect)\nasync def foo(): pass")
      self.assertFalse(visitor.relaxed_decorators())

      visitor = self.visit("@functools.wraps(func)\nasync def foo(): pass")
      self.assertFalse(visitor.relaxed_decorators())

    if current_version() >= (3, 9):
      visitor = self.visit("@[bax][0]\ndef foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@[bax][0]  # novm\ndef foo(): pass")
      self.assertFalse(visitor.relaxed_decorators())

      visitor = self.visit("# novm\n@[bax][0]\ndef foo(): pass")
      self.assertFalse(visitor.relaxed_decorators())

      visitor = self.visit("@x[0]()\ndef foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@buttons[1].clicked.connect\ndef foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@(lambda x: 1)\ndef foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@buttons[1].clicked.connect\n@not_relaxed\ndef foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@non_relaxed\n@buttons[1].clicked.connect\ndef foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit(
        "@non_relaxed\n@buttons[1].clicked.connect\n@not_relaxed\ndef foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@[bax][0]\nclass foo: pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@x[0]()\nclass foo: pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@buttons[1].clicked.connect\nclass foo: pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@(lambda x: 1)\nclass foo: pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@buttons[1].clicked.connect\n@not_relaxed\nclass foo: pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@non_relaxed\n@buttons[1].clicked.connect\nclass foo: pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit(
        "@non_relaxed\n@buttons[1].clicked.connect\n@not_relaxed\nclass foo: pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@[bax][0]\nasync def foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@x[0]()\nasync def foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@buttons[1].clicked.connect\nasync def foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@(lambda x: 1)\nasync def foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@buttons[1].clicked.connect\n@not_relaxed\nasync def foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit("@non_relaxed\n@buttons[1].clicked.connect\nasync def foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

      visitor = self.visit(
        "@non_relaxed\n@buttons[1].clicked.connect\n@not_relaxed\nasync def foo(): pass")
      self.assertTrue(visitor.relaxed_decorators())
      self.assertOnlyIn((3, 9), visitor.minimum_versions())

  def test_module_dir_func(self):
    visitor = self.visit("def __dir__(): pass", path="__init__.py")
    self.assertTrue(visitor.module_dir_func())

    visitor = self.visit("def __dir__(): pass")
    self.assertFalse(visitor.module_dir_func())

    visitor = self.visit("def __dir__(a): pass", path="__init__.py")
    self.assertFalse(visitor.module_dir_func())

    visitor = self.visit("def __dir__(a, b=1): pass", path="__init__.py")
    self.assertFalse(visitor.module_dir_func())

    visitor = self.visit("def __dir__(b=1): pass", path="__init__.py")
    self.assertFalse(visitor.module_dir_func())

    visitor = self.visit("""def foo():
  def __dir__(): pass
""", path="__init__.py")
    self.assertFalse(visitor.module_dir_func())

  def test_module_getattr_func(self):
    visitor = self.visit("def __getattr__(name): pass", path="__init__.py")
    self.assertTrue(visitor.module_getattr_func())

    visitor = self.visit("def __getattr__(a): pass", path="__init__.py")
    self.assertTrue(visitor.module_getattr_func())

    visitor = self.visit("def __getattr__(name): pass")
    self.assertFalse(visitor.module_getattr_func())

    visitor = self.visit("def __getattr__(n, b=2): pass", path="__init__.py")
    self.assertFalse(visitor.module_getattr_func())

    visitor = self.visit("def __getattr__(): pass", path="__init__.py")
    self.assertFalse(visitor.module_getattr_func())

    visitor = self.visit("""def foo():
  def __getattr__(name): pass
""", path="__init__.py")
    self.assertFalse(visitor.module_getattr_func())

  def test_for_target_ignore_user_def(self):
    # unpacking assignment requires !2, 3.0
    self.assertEqual([None, (3, 0)], self.detect("""
for a, (*file, c[d+e::f(g)], h.i) in []:
  file()
"""))

    # The user-def passed out of scope, so match `file` as 2, !3.
    self.assertEqual([(2, 0), None], self.detect("""
for a, file, b in []:
  pass
file()
"""))

  def test_with_items_ignore_user_def(self):
    # See `visit_With` for reason for only testing on 3.3+ for first and third test case of this
    # function.

    # Multiple context expressions in a `with` statement is 2.7, 3.1.
    if current_version() >= (3, 3):
      self.assertEqual([(2, 7), (3, 1)], self.detect("""
with False as a, True as file, 42 as b:
  file()
"""))

    self.assertEqual([(2, 5), (3, 0)], self.detect("""
with ctx() as (file,):
  file()
"""))

    # The user-def passed out of scope, so match `file` as 2, !3 -> 2.7, !3 due to
    # multiple context expressions in a `with` statement.
    if current_version() >= (3, 3):
      self.assertEqual([(2, 7), None], self.detect("""
with False as a, True as file, 42 as b:
  pass
file()
"""))

  def test_except_handler_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
try:
  1 / 0
except ZeroDivisionError as file:
  file()
"""))

    # The user-def passed out of scope, so match `file` as 2, !3.
    self.assertEqual([(2, 0), None], self.detect("""
try:
  1 / 0
except ZeroDivisionError as file:
  pass
file()
"""))

  def test_func_name_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
def file():
  file()
"""))

  def test_func_arg_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
def foo(a, file, b):
  file()
"""))

    # The user-def passed out of scope, so match `file` as 2, !3.
    self.assertEqual([(2, 0), None], self.detect("""
def foo(a, file, b):
  pass
file()
"""))

  @VerminTest.skipUnlessVersion(3, 8)
  def test_func_posonlyarg_ignore_user_def(self):
    self.assertEqual([None, (3, 8)], self.detect("""
def foo(file, /, a="Hello"):
  file()
"""))

    # The user-def passed out of scope, and exception because `file` requries 2, !3 and posonlyargs
    # requires !2, 3.8.
    with self.assertRaises(InvalidVersionException):
      self.visit("""
def foo(file, /, a="Hello"):
  pass
file()
""")

  def test_func_kwonlyarg_ignore_user_def(self):
    self.assertEqual([None, (3, 0)], self.detect("""
def foo(a, *, file="Hello"):
  file()
"""))

    # The user-def passed out of scope, and exception because `file` requries 2, !3 and kwonlyargs
    # requires !2, 3.
    with self.assertRaises(InvalidVersionException):
      self.visit("""
def foo(a, *, file="Hello"):
  pass
file()
""")

  def test_func_vararg_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
def foo(*file):
  file()
"""))

  def test_func_kwarg_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
def foo(**file):
  file()
"""))

  def test_lambda_arg_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
(lambda file: file())(print)
"""))

  def test_class_name_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
class file:
  def __init__(self):
    file()
"""))

  def test_assign_target_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
file = None
file()
"""))

    # unpacking assignment requires !2, 3.0
    self.assertEqual([None, (3, 0)], self.detect("""
a, (*file, c[d+e::f(g)], h.i) = [], []
file()
"""))

  def test_aug_assign_target_ignore_user_def(self):
    # Semantically, this AugAssign cannot be without an initial Assign but this tests that AugAssign
    # adds the user-def and not the Assign.
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
file += 1
file()
"""))

  @VerminTest.skipUnlessVersion(3, 6)
  def test_ann_assign_target_ignore_user_def(self):
    # variable annotations requires !2, 3.6
    self.assertEqual([None, (3, 6)], self.detect("""
file: int = 42
file()
"""))

  def test_import_as_target_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
import sys as file
file()
"""))

  def test_import_from_as_target_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
from sys import exit as file
file()
"""))

  @VerminTest.skipUnlessVersion(3, 8)
  def test_named_expr_assign_target_ignore_user_def(self):
    # named expressions requires !2, 3.8
    self.assertEqual([None, (3, 8)], self.detect("""
(file := 42)
file()
"""))

  def test_comprehension_assign_target_ignore_user_def(self):
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
[file() for file in [lambda: None]]
"""))

    # set comprehension requires 2.7, 3.0
    self.assertEqual([(2, 7), (3, 0)], self.detect("""
{file() for file in [lambda: None]}
"""))

    # dict comprehension requires 2.7, 3.0
    self.assertEqual([(2, 7), (3, 0)], self.detect("""
{file(): 1 for file in [lambda: None]}
"""))

    self.assertEqual([(0, 0), (0, 0)], self.detect("""
(file() for file in [lambda: None])
"""))

    self.assertEqual([(0, 0), (0, 0)], self.detect("""
[file() for a, file in [1]]
"""))

    if current_version() >= (3,):
      self.assertEqual([None, (3, 0)], self.detect("""
[file() for a, *file in [1]]
"""))

    # After comprehension, `file` rules apply.
    self.assertEqual([(2, 0), None], self.detect("""
[file() for a, file in [1]], file()
"""))

    # After comprehension, `file` rules apply but unpacking assignment requires !2, 3.
    with self.assertRaises(InvalidVersionException):
      self.visit("""
[file() for a, *file in [1]], file()
""")

    # `file` rules apply because the target is bound in the inner-most comprehension and not the
    # outer-most one.
    self.assertEqual([(2, 0), None], self.detect("""
[file() for w, x[[file for file in [1]][0]] in [(1, 1)]]
"""))

  def test_bare_except_handler(self):
    # Support having a bare except handler: `node.type` in `visit_ExceptHandler`.
    try:
      self.visit("""
try:
  pass
except:
  pass
""")
    except AttributeError:
      self.fail("Crashed while parsing bare except handler.")

  def test_except_handler_name_is_exception(self):
    # The caught exception derives from `BaseException` no matter which type is specified.
    for exc in ("ValueError", "(KeyError, ValueError)", "mod.CustomError"):
      self.assertOnlyIn((3, 11), self.detect("""
try:
  pass
except {0} as ex:
  ex.add_note("note")
""".format(exc)))

    self.assertOnlyIn((3, 11), self.detect("""
try:
  pass
except ValueError as ex:
  print(ex.__notes__)
"""))

    self.assertOnlyIn((3, 3), self.detect("""
try:
  pass
except ValueError as ex:
  foo(ex.__suppress_context__)
"""))

    # Using the exception in other ways yields no requirements.
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
try:
  pass
except ValueError as ex:
  handle(ex, ex.args)
  raise ex
"""))

  def test_except_handler_name_is_exception_only_in_handler(self):
    # The name is not bound to the exception after the handler.
    self.assertEqual([(0, 0), (0, 0)], self.detect("""
try:
  pass
except ValueError as ex:
  pass
ex.add_note("note")
"""))

    # Types of names are not affected by the handler.
    self.assertOnlyIn((3, 9), self.detect("""
ex = "text"
try:
  pass
except ValueError as ex:
  text = "text"
ex.removeprefix("t")
"""))
    self.assertOnlyIn((3, 9), self.detect("""
try:
  pass
except ValueError as ex:
  text = "text"
text.removeprefix("t")
"""))

    # Keyword arguments are not associated with `BaseException`.
    visitor = self.visit("""
try:
  pass
except ValueError as ex:
  ex.foo(bar=1)
""")
    self.assertEqual([("ex.foo", "bar")], visitor.kwargs())

  def assert_except_handler_body(self, expected, body, exc="ValueError", before=""):
    source = "{0}\ntry:\n  pass\nexcept {1} as ex:\n  {2}\n".format(
      before, exc, body.strip().replace("\n", "\n  "))
    members = [m for m in self.visit(source).members() if m.startswith("BaseException.")]
    self.assertEqual(expected, members, msg=source)

  def test_except_handler_name_rebound(self):
    add_note = ["BaseException.add_note"]
    notes = ["BaseException.__notes__"]

    # The name no longer refers to the caught exception.
    for body in (
        "ex = Custom()\nex.add_note('x')",
        "ex, other = foo()\nex.add_note('x')",
        "[*ex] = foo()\nex.add_note('x')",
        "ex += foo()\nex.add_note('x')",
        "if foo():\n  ex = Custom()\nex.add_note('x')",
        "for ex in objects:\n  ex.add_note('x')",
        "for i, ex in objects:\n  ex.add_note('x')",
        "for ex in objects:\n  pass\nex.add_note('x')",
        "with foo() as ex:\n  ex.add_note('x')",
        "with foo() as (a, ex):\n  ex.add_note('x')",
        "import ex\nex.add_note('x')",
        "import ex.foo\nex.add_note('x')",
        "import foo as ex\nex.add_note('x')",
        "from foo import ex\nex.add_note('x')",
        "del ex\nex.add_note('x')",
        "def ex():\n  ex.add_note('x')\nex.add_note('x')",
        "class ex:\n  pass\nex.add_note('x')",
        "[ex.add_note(x) for ex in objects]",
        "[ex.add_note(x) for i in objects for ex in i]",
        "{ex.add_note(x) for ex in objects}",
        "{ex.add_note(x): 1 for ex in objects}",
        "foo(ex.add_note(x) for i, ex in objects)",
        "lambda ex: ex.add_note('x')",
        "lambda *ex: ex.add_note('x')",
        "def foo(ex):\n  ex.add_note('x')",
        "def foo(*, ex=None):\n  ex.add_note('x')",
        "def foo(*ex):\n  ex.add_note('x')",
        "def foo(**ex):\n  ex.add_note('x')",
        "def foo():\n  ex = Custom()\n  ex.add_note('x')",
        "class Foo:\n  ex = Custom()\n  ex.add_note('x')",
    ):
      self.assert_except_handler_body([], body)
    self.assertEqual([], self.visit("""
def foo():
  try:
    pass
  except ValueError as ex:
    def bar():
      nonlocal ex
      ex = Custom()
      ex.add_note("x")
    bar()
    ex.add_note("x")
""").members())

    # Other names never did.
    self.assert_except_handler_body([], "other.add_note('x')\nprint(other.__notes__)")

    # The name still refers to the caught exception.
    for body in (
        "ex = ex.add_note('x')",
        "ex += ex.add_note('x')",
        "ex.add_note('x')\nex = Custom()",
        "other = ex\nex.add_note('x')",
        "for i in objects:\n  ex.add_note('x')",
        "for i in objects:\n  pass\nelse:\n  ex.add_note('x')",
        "for ex in foo(ex.add_note('x')):\n  pass",
        "with foo(ex.add_note('x')) as ex:\n  pass",
        "[ex.add_note(x) for x in objects]",
        "[x for x in objects if ex.add_note(x)]",
        "[x for x in objects for y in ex.add_note(x)]",
        "{ex.add_note(x): x for x in objects}",
        "{x: ex.add_note(x) for x in objects}",
        "[x for ex in foo(ex.add_note('x'))]",
        "[ex for ex in objects]\nex.add_note('x')",
        "lambda: ex.add_note('x')",
        "lambda ex=ex.add_note('x'): ex",
        "lambda ex: ex\nex.add_note('x')",
        "def foo(x):\n  ex.add_note('x')",
        "def foo(ex=ex.add_note('x')):\n  pass",
        "def foo(ex):\n  pass\nex.add_note('x')",
        "def foo():\n  ex = Custom()\nex.add_note('x')",
        "def foo():\n  [ex for ex in objects]\n  ex.add_note('x')",
        "def foo():\n  lambda ex: ex\n  ex.add_note('x')",
        "@foo(ex.add_note('x'))\ndef ex():\n  pass",
        "class Foo(foo(ex.add_note('x'))):\n  pass",
        "class Foo(metaclass=foo(ex.add_note('x'))):\n  pass",
        "@foo(ex.add_note('x'))\nclass Foo:\n  pass",
        "class Foo:\n  ex = Custom()\nex.add_note('x')",
        "foo.ex = Custom()\nex.add_note('x')",
        "foo[ex] = Custom()\nex.add_note('x')",
        "try:\n  pass\nexcept KeyError as ex:\n  pass\nex.add_note('x')",
        "try:\n  pass\nexcept KeyError as other:\n  ex.add_note('x')",
    ):
      self.assert_except_handler_body(add_note, body)
    self.assert_except_handler_body(notes, "for ex in ex.__notes__:\n  print(ex)")

    # Nested comprehensions are only visited once.
    body = "[x for x in " * 30 + "ex.__notes__" + "]" * 30
    self.assert_except_handler_body(notes, body)

    # Nested handlers of the same name each refer to their own exception.
    self.assert_except_handler_body(
      [], "try:\n  pass\nexcept MyError as ex:\n  ex.add_note('x')",
      before="class MyError(Exception):\n  def add_note(self, text): pass")
    self.assert_except_handler_body(
      add_note, "ex = Custom()\ntry:\n  pass\nexcept KeyError as ex:\n  ex.add_note('x')")

  @VerminTest.skipUnlessVersion(3, 5)
  def test_except_handler_name_rebound_async(self):
    source = "async def foo():\n  try:\n    pass\n  except ValueError as ex:\n    "
    for body in (
        "async for ex in objects:\n      ex.add_note('x')",
        "async with foo() as ex:\n      ex.add_note('x')",
        "async def bar(ex):\n      ex.add_note('x')",
    ):
      self.assertEqual([], self.visit(source + body).members(), msg=body)

  @VerminTest.skipUnlessVersion(3, 6)
  def test_except_handler_name_rebound_annotation(self):
    self.assert_except_handler_body([], "ex: Custom = Custom()\nex.add_note('x')")

    self.assert_except_handler_body([], "ex.add_note('x')", exc="Errors", before="""
class MyError(Exception):
  def add_note(self, text): pass
Errors: tuple = (MyError,)
""")

    # Nothing is assigned with only an annotation.
    self.assert_except_handler_body(["BaseException.add_note"], "ex: Custom\nex.add_note('x')")

  @VerminTest.skipUnlessVersion(3, 8)
  def test_except_handler_name_rebound_named_expr(self):
    self.assert_except_handler_body([], "if (ex := Custom()):\n  ex.add_note('x')")
    self.assert_except_handler_body([], "def foo(ex, /):\n  ex.add_note('x')")
    self.assert_except_handler_body([], "[(ex := x) for x in objects]\nex.add_note('x')")
    self.assert_except_handler_body(["BaseException.add_note"], "(ex := ex.add_note('x'))")

  @VerminTest.skipUnlessVersion(3, 10)
  def test_except_handler_name_rebound_pattern_matching(self):
    for pattern in ("ex", "[ex]", "[1, *ex]", "{1: 2, **ex}", "Foo() as ex"):
      self.assert_except_handler_body(
        [], "match foo:\n  case " + pattern + ":\n    ex.add_note('x')")
    self.assert_except_handler_body(
      ["BaseException.add_note"], "match ex:\n  case Foo():\n    ex.add_note('x')")

  def test_except_handler_name_attribute_assigned(self):
    # Assigning attributes works in all versions, and they can be used afterwards.
    for body in (
        "ex.__notes__ = ['x']",
        "ex.__notes__ = ['x']\nprint(ex.__notes__)",
        "if not hasattr(ex, '__notes__'):\n  ex.__notes__ = []\nex.__notes__.append('x')",
        "ex.__notes__, other = foo()\nex.__notes__ += ['x']",
        "ex.add_note = foo\nex.add_note('x')",
        "ex.__suppress_context__ = True",
    ):
      self.assert_except_handler_body([], body)

    # Reading them before they are assigned does not.
    for body in (
        "ex.__notes__ += ['x']",
        "ex.__notes__ = ex.__notes__ + ['x']",
        "ex.__notes__[0] = 'x'",
        "del ex.__notes__",
        "foo.__notes__ = ['x']\nprint(ex.__notes__)",
    ):
      self.assert_except_handler_body(["BaseException.__notes__"], body)

  def test_except_handler_user_defined_members(self):
    my_error = "class MyError(Exception):\n  "
    add_note = my_error + "def add_note(self, text): pass\n"

    # The members are not those of `BaseException` when the caught type has its own.
    for before, exc in (
        (add_note, "MyError"),
        (add_note, "(MyError, MyError)"),
        (add_note + "class SubError(MyError): pass", "SubError"),
        (add_note + "class SubError(MyError): pass", "(MyError, SubError)"),
        (add_note + "class SubError(Foo, MyError): pass", "SubError"),
        (add_note + "Errors = (MyError,)", "Errors"),
        (add_note + "Alias = MyError", "Alias"),
        ("class Foo:\n  " + add_note.replace("\n", "\n  "), "Foo.MyError"),
        (my_error + "if foo:\n    def add_note(self, text): pass", "MyError"),
        (my_error + "add_note = foo", "MyError"),
        (my_error + "from foo import add_note", "MyError"),
        (my_error + "def __init__(self): self.add_note = foo", "MyError"),
        (my_error + "def foo(): bar.x = 1\n  def add_note(self, text): pass", "MyError"),
        (add_note + "class SubError(MyError[int]): pass", "SubError"),
        ("class Sub2(Sub1): pass\nclass Sub1(MyError): pass\n" + add_note, "Sub2"),
        (add_note + "Errors = MyError\nErrors = ValueError", "Errors"),
        (my_error + "pass\n" + add_note, "MyError"),
        (add_note + my_error + "pass", "MyError"),
    ):
      self.assert_except_handler_body([], "ex.add_note('x')", exc=exc, before=before)
    self.assert_except_handler_body([], "print(ex.__notes__)", exc="MyError",
                                    before=my_error + "__notes__ = ()")
    self.assert_except_handler_body([], "print(ex.__notes__)", exc="MyError",
                                    before=my_error + "def __init__(self): self.__notes__ = []")

    # Order of definition doesn't matter.
    self.assertEqual([], self.visit("""
def foo():
  try:
    pass
  except MyError as ex:
    ex.add_note("x")
""" + add_note).members())

    # Otherwise, they are.
    for before, exc in (
        (add_note, "ValueError"),
        (add_note, "Exception"),
        (add_note, "(MyError, ValueError)"),
        (add_note, "foo()"),
        (add_note + "class OtherError(Exception): pass", "OtherError"),
        (add_note + "Errors = (MyError, ValueError)", "Errors"),
        (add_note + "Errors = ()\nErrors = (ValueError,)", "Errors"),
        ("class Foo:\n  def add_note(self, text): pass", "ValueError"),
        ("def add_note(text): pass", "ValueError"),
        (my_error + "pass", "MyError"),
        (my_error + "def foo(self): add_note = 1", "MyError"),
        (my_error + "def foo(self, other): other.add_note = 1", "MyError"),
        ("class MyError(MyError): pass", "MyError"),
    ):
      self.assert_except_handler_body(["BaseException.add_note"], "ex.add_note('x')", exc=exc,
                                      before=before)

    # Only the members that are user-defined are affected.
    self.assert_except_handler_body(["BaseException.__notes__"],
                                    "ex.add_note('x')\nprint(ex.__notes__)",
                                    exc="MyError", before=add_note)

    # The caught exception can be checked to have a user-defined type.
    for check, expected in (
        ("isinstance(ex, MyError)", []),
        ("foo and isinstance(ex, (MyError,))", []),
        ("isinstance(ex, (MyError, ValueError))", ["BaseException.add_note"]),
        ("isinstance(ex, ValueError)", ["BaseException.add_note"]),
        ("isinstance(other, MyError)", ["BaseException.add_note"]),
        ("issubclass(ex, MyError)", ["BaseException.add_note"]),
    ):
      self.assert_except_handler_body(expected, "if " + check + ":\n  ex.add_note('x')",
                                      exc="Exception", before=add_note)

    # Lookups don't depend on each other, not even with cyclic definitions.
    self.assertEqual([], self.visit("""
Base = Error
class Base(Exception):
  def add_note(self, text): pass
class Error(Base): pass
try:
  pass
except Base as ex:
  ex.add_note("x")
except Error as ex:
  ex.add_note("x")
""").members())

  @VerminTest.skipUnlessVersion(3, 10)
  def test_pattern_matching(self):
    visitor = self.visit("""
def http_error(status):
  match status:
    case 400:
      return "Bad request"
    case 404:
      return "Not found"
    case 418:
      return "I'm a teapot"
    case _:
      return "Something's wrong with the internet"
""")
    self.assertTrue(visitor.pattern_matching())

  def test_union_types_enabled(self):
    self.config.enable_feature("union-types")
    visitor = self.visit("int | float")
    self.assertTrue(visitor.union_types())
    self.assertOnlyIn((3, 10), visitor.minimum_versions())

    visitor = self.visit("a = 1 | 0")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
a = {'x':1}
b = {'y':2}
a | b
""")
    self.assertFalse(visitor.union_types())

    visitor = self.visit('isinstance("", int | str)')
    self.assertTrue(visitor.union_types())
    self.assertOnlyIn((3, 10), visitor.minimum_versions())

    visitor = self.visit("issubclass(bool, int | float)")
    self.assertTrue(visitor.union_types())
    self.assertOnlyIn((3, 10), visitor.minimum_versions())

    visitor = self.visit("""
a = str
a |= "test"
""")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
a = "test"
a |= int
""")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
a = str
a |= int
""")
    self.assertTrue(visitor.union_types())
    self.assertOnlyIn((3, 10), visitor.minimum_versions())

    visitor = self.visit("""
class Foo: pass
class Bar: pass
a = Foo() | Bar()
""")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
class Foo: pass
foo = Foo()
class Bar: pass
bar = Bar()
a = foo | bar
""")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
class Foo: pass
class Bar: pass
a = Foo | Bar
""")
    self.assertTrue(visitor.union_types())
    self.assertOnlyIn((3, 10), visitor.minimum_versions())

    visitor = self.visit("""
class Foo: pass
class Bar: pass
a = Foo
a |= Bar
""")
    self.assertTrue(visitor.union_types())
    self.assertOnlyIn((3, 10), visitor.minimum_versions())

    # Issue 103: Don't judge `|` operator applied to values, and not types, as a union of types.
    visitor = self.visit("""
index = 0
c_bitmap = [42]
exec_result = [42]
global_byte = c_bitmap[index]
local_byte = exec_result[index]
if (global_byte | local_byte) != global_byte:
  pass
""")
    self.assertFalse(visitor.union_types())

    if current_version() >= (3, 10):
      # Issue 159: Attributes can also be used for union types.
      visitor = self.visit("""
def function(argument: ipaddress.IPv4Interface | ipaddress.IPv6Interface):
    if isinstance(argument, ipaddress.IPv4Address):
        print("We got an IPv4")
    elif isinstance(argument, ipaddress.IPv6Address):
        print("We got an IPv6")
    else:
        print(f"We got type {type(argument)}")
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())
      visitor = self.visit("""
def function(argument: ipaddress.IPv4Interface | None):
    pass
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())
      visitor = self.visit("""
def function(argument: None | ipaddress.IPv4Interface):
    pass
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())
      visitor = self.visit("""
def function(argument: str | ipaddress.IPv4Interface):
    pass
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      # Issue 109: When not evaluating annotations, returns annotations must not be visited.
      self.config.set_eval_annotations(False)
      visitor = self.visit("""
from __future__ import annotations
def b(s: str) -> str | None:  # <-- don't visit returns node.
  return s
""")
      self.assertFalse(visitor.union_types())
      visitor = self.visit("""
from __future__ import annotations
a: str | None = None
def b(s: str) -> str | None:  # <-- don't visit returns node.
  return s
b(a or '')
""")
      self.assertFalse(visitor.union_types())

      visitor = self.visit("""
def square(number) -> int | float:
  return number ** 2
""")
      self.assertFalse(visitor.union_types())

      # Issue 109: When evaluating annotations, visit returns annotations.
      self.config.set_eval_annotations(True)
      visitor = self.visit("""
from __future__ import annotations
def b(s: str) -> str | None:  # <-- visit returns node.
  return s
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())
      visitor = self.visit("""
from __future__ import annotations
a: str | None = None
def b(s: str) -> str | None:  # <-- visit returns node.
  return s
b(a or '')
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      visitor = self.visit("""
def square(number) -> int | float:
  return number ** 2
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      self.config.set_eval_annotations(False)
      visitor = self.visit("""
def square(number: int | float):
  return number ** 2
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      visitor = self.visit("""
def square(number: int | float) -> int | float:
  return number ** 2
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      self.config.set_eval_annotations(False)
      visitor = self.visit("a: int | float = 1")
      self.assertFalse(visitor.union_types())
      self.assertTrue(visitor.maybe_annotations())
      # variable annotations requires !2, 3.6
      self.assertOnlyIn((3, 6), visitor.minimum_versions())

      self.config.set_eval_annotations(True)
      visitor = self.visit("a: int | float = 1")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      self.config.set_eval_annotations(False)
      visitor = self.visit("""
a = int
b = str
c: a | b = 1
""")
      self.assertFalse(visitor.union_types())
      self.assertTrue(visitor.maybe_annotations())
      self.assertOnlyIn((3, 6), visitor.minimum_versions())

      self.config.set_eval_annotations(True)
      visitor = self.visit("""
a = int
b = str
c: a | b = 1
""")
      self.assertTrue(visitor.union_types())
      self.assertFalse(visitor.maybe_annotations())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      visitor = self.visit("a: int | None")
      self.assertTrue(visitor.union_types())
      self.assertFalse(visitor.maybe_annotations())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      visitor = self.visit("a: None | int")
      self.assertTrue(visitor.union_types())
      self.assertFalse(visitor.maybe_annotations())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      visitor = self.visit("a: None | None")
      self.assertTrue(visitor.union_types())
      self.assertFalse(visitor.maybe_annotations())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      visitor = self.visit("""
def foo(n: int | None):
  return n
""")
      self.assertTrue(visitor.union_types())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

      visitor = self.visit("""
a = int
b = None
c: a | b = 1  # though in this case `b` is a Name and not Constant.
""")
      self.assertTrue(visitor.union_types())
      self.assertFalse(visitor.maybe_annotations())
      self.assertOnlyIn((3, 10), visitor.minimum_versions())

  def test_union_types_disabled(self):
    self.assertFalse(self.config.has_feature("union-types"))

    # --- Normally true but false because the feature is disabled. ---

    visitor = self.visit("int | float")
    self.assertFalse(visitor.union_types())

    visitor = self.visit('isinstance("", int | str)')
    self.assertFalse(visitor.union_types())

    visitor = self.visit("issubclass(bool, int | float)")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
a = str
a |= int
""")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
class Foo: pass
class Bar: pass
a = Foo | Bar
""")
    self.assertFalse(visitor.union_types())

    if current_version() >= (3, 10):
      # Issue 159: Attributes can also be used for union types.
      visitor = self.visit("""
def function(argument: ipaddress.IPv4Interface | ipaddress.IPv6Interface):
    if isinstance(argument, ipaddress.IPv4Address):
        print("We got an IPv4")
    elif isinstance(argument, ipaddress.IPv6Address):
        print("We got an IPv6")
    else:
        print(f"We got type {type(argument)}")
""")
      self.assertFalse(visitor.union_types())

    # --- False in all cases, disabled or not. ---

    visitor = self.visit("a = 1 | 0")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
a = {'x':1}
b = {'y':2}
a | b
""")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
a = str
a |= "test"
""")
    self.assertFalse(visitor.union_types())

    visitor = self.visit("""
a = "test"
a |= int
""")
    self.assertFalse(visitor.union_types())

    # Issue 103: Don't judge `|` operator applied to values, and not types, as a union of types.
    visitor = self.visit("""
index = 0
c_bitmap = [42]
exec_result = [42]
global_byte = c_bitmap[index]
local_byte = exec_result[index]
if (global_byte | local_byte) != global_byte:
  pass
""")
    self.assertFalse(visitor.union_types())

  def test_super_no_args(self):
    # Without arguments, it's v3.0.
    visitor = self.visit("""
class Foo:
  def test(self):
    super()
""")
    self.assertTrue(visitor.super_no_args())
    self.assertOnlyIn((3, 0), visitor.minimum_versions())

    # With arguments, the mininmum of super() is v2.2/3.0.
    visitor = self.visit("""
class Foo:
  def test(self):
    super(Foo, self)
""")
    self.assertFalse(visitor.super_no_args())
    self.assertOnlyIn(((2, 2), (3, 0)), visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 11)
  def test_except_star(self):
    visitor = self.visit("""
try:
  pass
except* OSError as ex:
  pass
""")
    self.assertTrue(visitor.except_star())
    self.assertOnlyIn((3, 11), visitor.minimum_versions())

    visitor = self.visit("""
try:
  pass
except  *  OSError as ex:
  pass
""")
    self.assertTrue(visitor.except_star())
    self.assertOnlyIn((3, 11), visitor.minimum_versions())

    visitor = self.visit("""
def foo():
  try:
    pass
  except* OSError as ex:
    pass
""")
    self.assertTrue(visitor.except_star())
    self.assertOnlyIn((3, 11), visitor.minimum_versions())

    visitor = self.visit("""
try:
  pass
except OSError as ex:
  pass
""")
    self.assertFalse(visitor.except_star())

  def test_False_constant(self):
    self.assertOnlyIn(((2, 3), (3, 0)), self.detect("False"))

  def test_True_constant(self):
    self.assertOnlyIn(((2, 3), (3, 0)), self.detect("True"))

  def test_issue_168_keyword_values(self):
    visitor = self.visit("""
ret = subparser.add_parser("qemu")
ret.add_argument("--efi", action=argparse.BooleanOptionalAction, help="...")
""")

    # `argparse.BooleanOptionalAction` requires !2, 3.9 but the keyword values weren't visited
    # before.
    self.assertOnlyIn((3, 9), visitor.minimum_versions())

  def test_metaclass_class_keyword(self):
    visitor = self.visit("""
class Foo(metaclass="foo"):
  pass
""")
    self.assertTrue(visitor.metaclass_class_keyword())
    self.assertOnlyIn((3, 0), visitor.minimum_versions())

    visitor = self.visit("""
class Foo(other="foo"):
  pass
""")
    self.assertFalse(visitor.metaclass_class_keyword())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

    visitor = self.visit("class Foo: pass")
    self.assertFalse(visitor.metaclass_class_keyword())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

    # Py2 variant not using keyword.
    visitor = self.visit("""
class Foo:
  __metaclass__ = "foo"
""")
    self.assertFalse(visitor.metaclass_class_keyword())
    self.assertEqual([(0, 0), (0, 0)], visitor.minimum_versions())

  @VerminTest.skipUnlessVersion(3, 12)
  def test_generic_class_keyword(self):
    visitor = self.visit("""
class Foo[T]:
  pass
""")
    self.assertTrue(visitor.generic_class())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    visitor = self.visit("""
class Car[Tire]:
  def __init__(self, tire: Tire):
    self.tire = tire

  def change_tire(self, tire: Tire):
    self.tire = tire
""")
    self.assertTrue(visitor.generic_class())
    self.assertOnlyIn((3, 12), visitor.minimum_versions())

    visitor = self.visit("""
class Foo:
  pass
""")
    self.assertFalse(visitor.generic_class())

  @VerminTest.skipUnlessVersion(3, 12)
  def test_generic_function(self):
    for code in ("def foo[T](x: T) -> T:\n  return x",
                 "async def foo[T]():\n  pass",
                 "def foo[*Ts]():\n  pass",
                 "def foo[**P]():\n  pass",
                 "class A:\n  def foo[T: int](self):\n    pass"):
      visitor = self.visit(code)
      self.assertTrue(visitor.generic_function(), msg=code)
      self.assertOnlyIn((3, 12), visitor.minimum_versions())

    visitor = self.visit("def foo():\n  pass")
    self.assertFalse(visitor.generic_function())

    visitor = self.visit("def foo[T]():  # novermin\n  pass")
    self.assertFalse(visitor.generic_function())

  @VerminTest.skipUnlessVersion(3, 10)
  def test_unary_plus_match_pattern(self):
    self.assertEqual([None, (3, 15)], self.detect("""
match x:
  case +1:
    pass
"""))
    self.assertEqual([None, (3, 15)], self.detect("""
match x:
  case [1, +2]:
    pass
"""))
    self.assertEqual([None, (3, 15)], self.detect("""
match x:
  case +2 - 3j:
    pass
"""))
    # Binary `+` must not be flagged.
    self.assertEqual([None, (3, 10)], self.detect("""
match x:
  case 0.25 + 1.75j:
    pass
"""))

  @VerminTest.skipUnlessVersion(3, 15)
  def test_unary_plus_match_pattern_visitor_flag(self):
    visitor = self.visit("""
match x:
  case +1:
    pass
""")
    self.assertTrue(visitor.unary_plus_match_pattern())

  @VerminTest.skipUnlessVersion(3, 10)
  def test_unary_minus_match_pattern_not_flagged(self):
    visitor = self.visit("""
match x:
  case -1:
    pass
""")
    self.assertFalse(visitor.unary_plus_match_pattern())

  @VerminTest.parameterized_args([
    ("""
try:
  pass
except ExcA, ExcB, ExcC:
  pass
""",),
    ("""
try:
  pass
except* ExcA, ExcB, ExcC:
  pass
""",),
  ])
  def test_except_multiple_types_without_parens(self, source):
    self.assertOnlyIn((3, 14), self.detect(source))

  @VerminTest.skipUnlessVersion(3, 14)
  @VerminTest.parameterized_args([
    ("""
try:
  pass
except ExcA, ExcB, ExcC:
  pass
""", True),
    ("""
try:
  pass
except (ExcA, ExcB, ExcC):
  pass
""", False),
    ("""
try:
  pass
except   (ExcA, ExcB, ExcC):
  pass
""", False),
    ("""
try:
  pass
except (ExcA, ExcB, ExcC):
  pass
except ExcD, ExcE, ExcF:
  pass
""", True),
    ("""
try:
  pass
except   ExcA, ExcB, ExcC:
  pass
""", True),
    ("""
try:
  pass
except* ExcA, ExcB, ExcC:
  pass
""", True),
    ("""
try:
  pass
except* (ExcA, ExcB, ExcC):
  pass
""", False),
    ("""
try:
  pass
except* (ExcA, ExcB, ExcC):
  pass
except* ExcD, ExcE, ExcF:
  pass
""", True),
    ("""
try:
  pass
except ExcA:
  pass
""", False),
  ])
  def test_except_multiple_types_without_parens_visit(self, source, expected):
    visitor = self.visit(source)
    self.assertEqual(expected, visitor.except_multi_without_parens(), msg=source)
    if expected:
      self.assertOnlyIn((3, 14), visitor.minimum_versions(), msg=source)

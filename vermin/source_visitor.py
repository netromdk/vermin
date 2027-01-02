import ast
import io
import re
from collections import deque
import sys
import tokenize

from .source_state import SourceState
from .fstring_detector import FStringDetector
from .rules import STRFTIME_REQS, BYTES_REQS, ARRAY_TYPECODE_REQS, CODECS_ERROR_HANDLERS, \
  CODECS_ERRORS_INDICES, CODECS_ENCODINGS, CODECS_ENCODINGS_INDICES, \
  BUILTIN_GENERIC_ANNOTATION_TYPES, DICT_UNION_SUPPORTED_TYPES, DICT_UNION_MERGE_SUPPORTED_TYPES, \
  DECORATOR_USER_FUNCTIONS
from .utility import dotted_name, reverse_range, combine_versions, compare_requirements

STRFTIME_DIRECTIVE_REGEX = re.compile(r"%(?:[-\.\d#\s\+])*(\w)")
BYTES_DIRECTIVE_REGEX = STRFTIME_DIRECTIVE_REGEX
STR_27_FORMAT_REGEX = re.compile(r"(?<!{){}(?!})")
WITH_PAREN_REGEX = re.compile(r"with[\s\\]*\(")

# `AnnAssign` was added in Python 3.6. When used with `isinstance()`, an empty tuple is employed
# such that it, correctly, fails the check on older versions.
ANN_ASSIGN = getattr(ast, "AnnAssign", ())

def is_int_node(node):
  if sys.version_info >= (3, 8):
    return (isinstance(node, getattr(ast, "Constant")) and isinstance(node.value, int)) or \
      (isinstance(node, ast.UnaryOp) and isinstance(node.operand, getattr(ast, "Constant")) and
       isinstance(node.operand.value, int))
  return (isinstance(node, ast.Num) and isinstance(node.n, int)) or \
    (isinstance(node, ast.UnaryOp) and isinstance(node.operand, ast.Num) and
      isinstance(node.operand.n, int))

def is_neg_int_node(node):
  if sys.version_info >= (3, 8):
    return (isinstance(node, getattr(ast, "Constant")) and
            isinstance(node.value, int) and node.value < 0) or \
      (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and
       isinstance(node.operand, getattr(ast, "Constant")) and isinstance(node.operand.value, int))
  return (isinstance(node, ast.Num) and isinstance(node.n, int) and node.n < 0) or \
    (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and
      isinstance(node.operand, ast.Num) and isinstance(node.operand.n, int))

def is_none_node(node):  # pragma: no cover
  if isinstance(node, ast.Name) and node.id == 'None':
    return True
  if sys.version_info >= (3, 8):
    if isinstance(node, getattr(ast, "Constant")) and node.value is None:
      return True
  elif sys.version_info >= (3, 4):
    if isinstance(node, ast.NameConstant) and node.value is None:
      return True
  return False

def is_ellipsis_node(node):  # pragma: no cover
  if sys.version_info >= (3, 8):
    return isinstance(node, getattr(ast, "Constant")) and node.value is Ellipsis
  return hasattr(ast, 'Ellipsis') and isinstance(node, ast.Ellipsis)

# Generalized unpacking, or starred expressions, are allowed when used with assignment targets prior
# to 3.5. That means that generalized unpacking expressions are only on the right-hand side of the
# assignment, they're ctx=ast.Load for 3.5+ but ctx=ast.Store are allowed prior to 3.5.
def is_valid_star_unpack(node):
  return hasattr(ast, "Starred") and isinstance(node, ast.Starred) and\
    isinstance(node.ctx, ast.Load)

def assign_target_walk(node):
  """Walker used for determining assignment target nodes. It ignores all `ast.Subscript` and
`ast.Attribute` nodes.
  """
  todo = deque([node])
  while todo:
    node = todo.popleft()
    if not isinstance(node, (ast.Subscript, ast.Attribute)):
      todo.extend(ast.iter_child_nodes(node))
      yield node

class SourceVisitor(ast.NodeVisitor):
  # Dispatch visitor cache used by visit() and generic_visit():
  #   (type(self), type(node)) -> type(self).("visit_" + type(node).__name__)(self, node)
  _visit_cache = {}

  def __init__(self, config, path=None, source=None):
    super().__init__()
    self.__s = SourceState(config, path, source)
    self.__fstr = FStringDetector(self.__s.source)
    self.__source = source
    self.__utf8_lines = None

  def modules(self):
    return self.__s.modules

  def members(self):
    return self.__s.members

  def printv2(self):
    return self.__s.printv2

  def printv3(self):
    return self.__s.printv3

  def format27(self):
    return self.__s.format27

  def longv2(self):
    return self.__s.longv2

  def bytesv3(self):
    return self.__s.bytesv3

  def fstrings(self):
    return self.__s.fstrings

  def fstrings_self_doc(self):
    return self.__s.fstrings_self_doc

  def fstrings_pep701(self):
    return self.__s.fstrings_pep701

  def fstrings_await(self):
    return self.__s.fstrings_await

  def bool_const(self):
    return self.__s.bool_const

  def named_expressions(self):
    return self.__s.named_exprs

  def kwargs(self):
    return self.__s.kwargs

  def user_function_decorators(self):
    return self.__s.user_func_decorators

  def annotations(self):
    return self.__s.annotations

  def var_annotations(self):
    return self.__s.var_annotations

  def final_annotations(self):
    return self.__s.final_annotations

  def literal_annotations(self):
    return self.__s.literal_annotations

  def coroutines(self):
    return self.__s.coroutines

  def async_generator(self):
    return self.__s.async_generator

  def async_comprehension(self):
    return self.__s.async_comprehension

  def await_in_comprehension(self):
    return self.__s.await_in_comprehension

  def async_for(self):
    return self.__s.async_for

  def kw_only_args(self):
    return self.__s.kw_only_args

  def pos_only_args(self):
    return self.__s.pos_only_args

  def nonlocal_stmt(self):
    return self.__s.nonlocal_stmt

  def strftime_directives(self):
    return self.__s.strftime_directives

  def bytes_directives(self):
    return self.__s.bytes_directives

  def user_defined(self):
    return list(self.__s.user_defs)

  def array_typecodes(self):
    return self.__s.array_typecodes

  def codecs_error_handlers(self):
    return self.__s.codecs_error_handlers

  def codecs_encodings(self):
    return self.__s.codecs_encodings

  def yield_from(self):
    return self.__s.yield_from

  def raise_cause(self):
    return self.__s.raise_cause

  def raise_from_none(self):
    return self.__s.raise_from_none

  def set_literals(self):
    return self.__s.set_literals

  def set_comprehension(self):
    return self.__s.set_comp

  def dict_comprehension(self):
    return self.__s.dict_comp

  def infix_matrix_multiplication(self):
    return self.__s.mat_mult

  def continue_in_finally(self):
    return self.__s.continue_in_finally

  def modular_inverse_pow(self):
    return self.__s.mod_inverse_pow

  def with_statement(self):
    return self.__s.with_statement

  def async_with_statement(self):
    return self.__s.async_with_statement

  def multi_withitem(self):
    return self.__s.multi_withitem

  def with_parentheses(self):
    return self.__s.with_parentheses

  def generalized_unpacking(self):
    return self.__s.generalized_unpacking

  def unpacking_assignment(self):
    return self.__s.unpacking_assignment

  def ellipsis_out_of_slices(self):
    return self.__s.ellipsis_out_of_slices

  def type_alias_statement(self):
    return self.__s.type_alias_statement

  def type_alias_statement_class_scope_lambda(self):
    return self.__s.type_alias_statement_class_scope_lambda

  def template_string_literal(self):
    return self.__s.template_string_literal

  def bytes_format(self):
    return self.__s.bytes_format

  def bytearray_format(self):
    return self.__s.bytearray_format

  def dict_union(self):
    return self.__s.dict_union

  def dict_union_merge(self):
    return self.__s.dict_union_merge

  def builtin_generic_type_annotations(self):
    return self.__s.builtin_generic_type_annotations

  def function_decorators(self):
    return self.__s.function_decorators

  def class_decorators(self):
    return self.__s.class_decorators

  def relaxed_decorators(self):
    return self.__s.relaxed_decorators

  def module_dir_func(self):
    return self.__s.module_dir_func

  def module_getattr_func(self):
    return self.__s.module_getattr_func

  def union_types(self):
    return self.__s.union_types

  def pattern_matching(self):
    return self.__s.pattern_matching

  def super_no_args(self):
    return self.__s.super_no_args

  def maybe_annotations(self):
    return self.__s.maybe_annotations

  def metaclass_class_keyword(self):
    return self.__s.metaclass_class_keyword

  def generic_class(self):
    return self.__s.generic_class

  def generic_function(self):
    return self.__s.generic_function

  def unpacking_in_comprehension(self):
    return self.__s.unpacking_in_comprehension

  def unpacking_in_return_yield(self):
    return self.__s.unpacking_in_return_yield

  def unpacking_in_for_iterable(self):
    return self.__s.unpacking_in_for_iterable

  def lazy_imports(self):
    return self.__s.lazy_imports

  def lazy_modules(self):
    return self.__s.lazy_modules

  def slice_subscription(self):
    return self.__s.slice_subscription

  def unary_plus_match_pattern(self):
    return self.__s.unary_plus_match_pattern

  def except_multi_without_parens(self):
    return self.__s.except_multi_without_parens

  def __get_source_line(self, line, col=0):
    if self.__s.source is None:
      return None  # pragma: no cover
    if self.__s.lines is None:
      self.__s.lines = self.__s.source.splitlines()
    if 0 < line <= len(self.__s.lines):
      cur = self.__s.lines[line - 1]
      if col >= 0:
        return cur[col:]
      return cur  # pragma: no cover
    return None

  def __get_source_lines(self, line_begin, amount):
    res = []
    for line in range(line_begin, line_begin + amount + 1):
      value = self.__get_source_line(line)
      if value is not None:
        res.append(value)
    return "\n".join(res)

  def except_star(self):
    return self.__s.except_star

  def starred_subscript(self):
    return self.__s.starred_subscript

  def starred_vararg_annotation(self):
    return self.__s.starred_vararg_annotation

  def __is_violation(self, versions):
    """Check if versions violate targets. Versions being None indicates a verbose message, and
    version violations are not checked.
    """
    # versions none indicates verbose message, not that no compatible versions found
    if versions is None:
      return False
    # If all version entries are sentinels or `None`, no real constraints exist.
    if all(v is None or v == (0, 0) for v in versions):
      return False
    # compare_requirements considers violation if no targets, which we don't want
    targets = self.__s.config.targets()
    if not targets:
      return False
    # exactness only relevant after performing a min-reduction across all found requirements
    violation = not compare_requirements(versions, targets, ignore_exact=True)
    if violation:
      self.__s.found_violation = True
    return violation

  def found_violation(self):
    """Whether any violations were found during the visit."""
    return self.__s.found_violation

  def __show_analysis(self, violation):
    """Whether to show analysis results. We only show violations in show-only-violations mode."""
    return violation or not self.__s.config.only_show_violations()

  def __add_versions_entity(self, mins, versions, info=None, vvprint=False, entity=None,
                            plural=None):
    # Whether to show verbose print/version info
    violation = self.__is_violation(versions)
    show = self.__show_analysis(violation)
    if show and info is not None:
      if versions in self.__s.info_versions:
        self.__s.info_versions[versions].append(info)
      else:
        self.__s.info_versions[versions] = [info]
      if vvprint:
        self.__vvprint(info, entity=entity, versions=versions, plural=plural, violation=violation)
    return combine_versions(mins, versions, self.__s.config, self.__s.info_versions)

  def minimum_versions(self):
    mins = [(0, 0), (0, 0)]

    if self.printv2():
      # Must be like this, not `combine_versions(2.0, None)`, since in py2 all print statements call
      # `visit_Print()` but in py3 it's just a regular function via
      # `Call(func=Name(id="print"..)..)`. Otherwise it will say not compatible with 3 when run on
      # py3. The reason for now using `combine_versions(2.0, 3.0)` is that in py2 we cannot
      # distinguish `print x` from `print(x)` - the first fails in py3 but not the second form.
      mins[0] = (2, 0)  # pragma: no cover

    if self.printv3():
      # print() is used so often that we only want to show it once, and with no line.
      self.__vvprint("print(expr)", line=-1, versions=[(2, 0), (3, 0)])
      mins = self.__add_versions_entity(mins, ((2, 0), (3, 0)))

    if self.format27():
      mins = self.__add_versions_entity(mins, ((2, 7), (3, 0)), "`\"..{}..\".format(..)`")

    if self.longv2():
      # `long` is also in `MOD_MEM_REQS`, which means it will trigger below, so we don't put an
      # entity description here.
      mins = self.__add_versions_entity(mins, ((2, 0), None))

    if self.bytesv3():
      # Since byte strings are a `str` synonym as of 2.6+, (2, 6) is returned instead of None.
      # Ref: https://github.com/netromdk/vermin/issues/32
      mins = self.__add_versions_entity(mins, ((2, 6), (3, 0)), "'bytes' type")

    if self.fstrings():
      mins = self.__add_versions_entity(mins, (None, (3, 6)), "f-strings")

    if self.fstrings_self_doc():
      mins = self.__add_versions_entity(mins, (None, (3, 8)), "self-documenting f-strings")

    if self.fstrings_pep701():
      mins = self.__add_versions_entity(mins, (None, (3, 12)), "f-strings (PEP 701)")

    if self.fstrings_await():
      mins = self.__add_versions_entity(mins, (None, (3, 7)), "`await` in f-string")

    if self.bool_const():  # pragma: no cover
      mins = self.__add_versions_entity(mins, ((2, 3), (3, 0)), "'bool' constant")

    if self.annotations():
      mins = self.__add_versions_entity(mins, (None, (3, 0)), "annotations")

    if self.var_annotations():
      mins = self.__add_versions_entity(mins, (None, (3, 6)), "variable annotations")

    if self.final_annotations():
      mins = self.__add_versions_entity(mins, (None, (3, 8)), "Final annotations")

    if self.literal_annotations():
      mins = self.__add_versions_entity(mins, (None, (3, 8)), "Literal annotations")

    if self.coroutines():
      mins = self.__add_versions_entity(mins, (None, (3, 5)), "coroutines")

    if self.async_generator():
      mins = self.__add_versions_entity(mins, (None, (3, 6)), "async generators")

    # NOTE: While async comprehensions and await in comprehensions should be in 3.6, they were first
    # put into 3.7 for some reason!

    if self.async_comprehension():
      mins = self.__add_versions_entity(mins, (None, (3, 7)), "async comprehensions")

    if self.await_in_comprehension():
      mins = self.__add_versions_entity(mins, (None, (3, 7)), "await in comprehension")

    if self.async_for():
      mins = self.__add_versions_entity(mins, (None, (3, 5)), "async for-loop")

    if self.named_expressions():
      mins = self.__add_versions_entity(mins, (None, (3, 8)), "named expressions")

    if self.kw_only_args():
      mins = self.__add_versions_entity(mins, (None, (3, 0)), "keyword-only arguments")

    if self.pos_only_args():
      mins = self.__add_versions_entity(mins, (None, (3, 8)), "position only arguments")

    if self.nonlocal_stmt():
      mins = self.__add_versions_entity(mins, (None, (3, 0)), "'nonlocal' statement")

    if self.yield_from():
      mins = self.__add_versions_entity(mins, (None, (3, 3)), "yield from")

    if self.raise_cause():
      mins = self.__add_versions_entity(mins, (None, (3, 0)), "exception cause")

    if self.raise_from_none():
      mins = self.__add_versions_entity(mins, (None, (3, 3)), "raise ... from None")

    if self.set_literals():
      mins = self.__add_versions_entity(mins, ((2, 7), (3, 0)), "set literals")

    if self.set_comprehension():
      mins = self.__add_versions_entity(mins, ((2, 7), (3, 0)), "set comprehension")

    if self.dict_comprehension():
      mins = self.__add_versions_entity(mins, ((2, 7), (3, 0)), "dict comprehension")

    if self.infix_matrix_multiplication():
      mins = self.__add_versions_entity(mins, (None, (3, 5)), "infix matrix multiplication")

    if self.continue_in_finally():
      mins = self.__add_versions_entity(mins, (None, (3, 8)), "'continue' in 'finally'")

    if self.modular_inverse_pow():
      mins = self.__add_versions_entity(mins, (None, (3, 8)), "modular inverse 'pow()'")

    if self.with_statement():
      mins = self.__add_versions_entity(mins, ((2, 5), (3, 0)), "'with' statement")

    if self.async_with_statement():
      mins = self.__add_versions_entity(mins, (None, (3, 5)), "'async with' statement")

    if self.multi_withitem():
      mins = self.__add_versions_entity(mins, ((2, 7), (3, 1)),
                                        "multiple context expressions in a 'with' statement",
                                        plural=True)

    if self.with_parentheses():
      msg = "multiple context expressions in a `with` statement with parentheses"
      mins = self.__add_versions_entity(mins, (None, (3, 9)), msg)

    if self.generalized_unpacking():
      mins = self.__add_versions_entity(mins, (None, (3, 5)), "generalized unpacking")

    if self.unpacking_assignment():
      mins = self.__add_versions_entity(mins, (None, (3, 0)), "unpacking assignment")

    if self.unpacking_in_return_yield():
      mins = self.__add_versions_entity(mins, (None, (3, 8)),
                                        "unparenthesized unpacking in `return`/`yield`")

    if self.unpacking_in_for_iterable():
      mins = self.__add_versions_entity(mins, (None, (3, 9)),
                                        "unparenthesized unpacking in `for` iterable")

    if self.ellipsis_out_of_slices():
      mins = self.__add_versions_entity(mins, (None, (3, 0)),
                                        "ellipsis literal (`...`) out of slices", plural=False)

    if self.type_alias_statement():
      mins = self.__add_versions_entity(mins, (None, (3, 12)),
                                        "type alias statement (`type X = SomeType`)", plural=False)

    if self.type_alias_statement_class_scope_lambda():
      mins = self.__add_versions_entity(mins, (None, (3, 13)),
                                        "type alias statement using lambda/comp in class scope",
                                        plural=False)

    if self.template_string_literal():
      mins = self.__add_versions_entity(mins, (None, (3, 14)),
                                        "template string literal (`t'text {var}'`)",
                                        plural=False)

    if self.bytes_format():
      # Since byte strings are a `str` synonym as of 2.6+, and thus also supports `%` formatting,
      # (2, 6) is returned instead of None.
      mins = self.__add_versions_entity(mins, ((2, 6), (3, 5)), "bytes format")

    if self.bytearray_format():
      mins = self.__add_versions_entity(mins, (None, (3, 5)), "bytearray format")

    if self.dict_union():
      mins = self.__add_versions_entity(mins, (None, (3, 9)), "dict union")
    if self.dict_union_merge():
      mins = self.__add_versions_entity(mins, (None, (3, 9)), "dict union merge")

    if self.builtin_generic_type_annotations():
      mins = self.__add_versions_entity(mins, (None, (3, 9)), "builtin generic type annotations")

    if self.function_decorators():
      mins = self.__add_versions_entity(mins, ((2, 4), (3, 0)), "function decorators")

    if self.class_decorators():
      mins = self.__add_versions_entity(mins, ((2, 6), (3, 0)), "class decorators")

    if self.relaxed_decorators():
      mins = self.__add_versions_entity(mins, (None, (3, 9)), "relaxed decorators")

    if self.pattern_matching():
      mins = self.__add_versions_entity(mins, (None, (3, 10)), "pattern matching")

    if self.union_types():
      mins = self.__add_versions_entity(mins, (None, (3, 10)), "union types as `X | Y`",
                                        plural=True)

    if self.super_no_args():
      mins = self.__add_versions_entity(mins, (None, (3, 0)), "super() without arguments",
                                        plural=False)

    if self.except_star():
      mins = self.__add_versions_entity(mins, (None, (3, 11)), "`except*`")

    if self.starred_subscript():
      mins = self.__add_versions_entity(mins, (None, (3, 11)),
                                        "starred subscript (`a[1, *rest]`)", plural=False)

    if self.starred_vararg_annotation():
      mins = self.__add_versions_entity(mins, (None, (3, 11)),
                                        "starred vararg annotation (`def f(*args: *Ts)`)",
                                        plural=False)

    if self.metaclass_class_keyword():
      mins = self.__add_versions_entity(mins, (None, (3, 0)), "'metaclass' class keyword")

    if self.generic_class():
      mins = self.__add_versions_entity(mins, (None, (3, 12)), "generic class `class C[T]: ...`")

    if self.generic_function():
      mins = self.__add_versions_entity(mins, (None, (3, 12)),
                                        "generic function `def f[T](): ...`")

    if self.unpacking_in_comprehension():
      mins = self.__add_versions_entity(mins, (None, (3, 15)),
                                        "unpacking in comprehension (PEP 798)")

    if self.lazy_imports():
      mins = self.__add_versions_entity(mins, (None, (3, 15)),
                                        "lazy imports (PEP 810)")

    if self.slice_subscription():
      mins = self.__add_versions_entity(mins, (None, (3, 15)),
                                        "slice subscription")

    if self.unary_plus_match_pattern():
      mins = self.__add_versions_entity(mins, (None, (3, 15)),
                                        "unary `+` in match literal pattern")

    if self.except_multi_without_parens():
      mins = self.__add_versions_entity(
        mins, (None, (3, 14)), "`except` or `except*` with multiple types without parentheses"
      )

    for directive in self.strftime_directives():
      if directive in STRFTIME_REQS:
        vers = STRFTIME_REQS[directive]
        mins = self.__add_versions_entity(mins, vers, "strftime directive '{0}'".format(directive),
                                          vvprint=True, entity=directive)

    for directive in self.bytes_directives():
      if directive in BYTES_REQS:
        vers = BYTES_REQS[directive]
        mins = self.__add_versions_entity(mins, vers, "bytes directive '{0}'".format(directive),
                                          vvprint=True, entity=directive)

    for typecode in self.array_typecodes():
      if typecode in ARRAY_TYPECODE_REQS:
        vers = ARRAY_TYPECODE_REQS[typecode]
        mins = self.__add_versions_entity(mins, vers, "array typecode '{0}'".format(typecode),
                                          vvprint=True, entity=typecode)

    for name in self.codecs_error_handlers():
      if name in CODECS_ERROR_HANDLERS:
        vers = CODECS_ERROR_HANDLERS[name]
        mins = self.__add_versions_entity(
          mins, vers, "codecs error handler name '{0}'".format(name), vvprint=True, entity=name)

    for encoding in self.codecs_encodings():
      for (encs, vers) in CODECS_ENCODINGS.items():
        if encoding.lower() in encs:
          mins = self.__add_versions_entity(mins, vers, "codecs encoding '{0}'".format(encoding),
                                            vvprint=True, entity=encoding)

    mods = self.modules()
    for mod in mods:
      if mod in self.__s.mod_rules:
        vers = self.__s.mod_rules[mod]
        mins = self.__add_versions_entity(mins, vers, "'{0}' module".format(mod), vvprint=True,
                                          entity=mod)

    mems = self.members()
    for mem in mems:
      if mem in self.__s.mod_mem_reqs_rules:
        vers = self.__s.mod_mem_reqs_rules[mem]
        mins = self.__add_versions_entity(mins, vers, "'{0}' member".format(mem), vvprint=True,
                                          entity=mem)

    kwargs = self.kwargs()
    for fn_kw in kwargs:
      if fn_kw in self.__s.kwargs_reqs_rules:
        vers = self.__s.kwargs_reqs_rules[fn_kw]
        mins = self.__add_versions_entity(mins, vers, "'{0}({1})'".format(fn_kw[0], fn_kw[1]),
                                          vvprint=True, entity=fn_kw)

    for user_func_deco in self.user_function_decorators():
      if user_func_deco in DECORATOR_USER_FUNCTIONS:
        vers = DECORATOR_USER_FUNCTIONS[user_func_deco]
        mins = self.__add_versions_entity(mins, vers, "'{0}' user function decorator".
                                          format(user_func_deco), vvprint=True,
                                          entity=user_func_deco)
    return mins

  def output_text(self):
    # Sort the output lines.
    text = self.__s.output_text
    self.__s.output_text = self.__s.config.format().sort_output_lines(text)

    text = "\n".join(self.__s.output_text)
    if len(text) > 0:
      text += "\n"
    return text

  def add_error_message(self, line):
    """Manually add an error message line to the output text."""
    # treat as a violation
    self.__s.found_violation = True
    self.__s.output_text.append(line)

  def set_no_lines(self, lines):
    self.__no_lines = lines

  def no_lines(self):
    return self.__no_lines

  def __nprint(self, msg):
    if not self.__s.config.quiet():  # pragma: no cover
      self.__s.output_text.append(msg)

  # pragma: no cover
  def __verbose_print(self, msg, level, entity=None, line=None,
                      versions=None, plural=None, violation=None):
    """Violation bool is inferred if not provided."""
    if violation is None:
      violation = self.__is_violation(versions)
    if not self.__show_analysis(violation):
      return

    fmt = self.__s.config.format()
    config_level = self.__s.config.verbose()
    if fmt.skip_output_line() or config_level < level:
      return

    col = None

    # Line/column numbers start at level 3+ or for parsable format.
    entity = entity if config_level > 2 else None
    if entity is not None and entity in self.__s.line_col_entities:
      (line, col) = self.__s.line_col_entities[entity]

    if line == -1:
      line = None
    elif line is None and config_level > 2:
      line = self.__s.line

    msg = fmt.format_output_line(msg, self.__s.path, line, col, versions, plural, violation)

    # Deduplicate output by feature identity to avoid same feature producing multiple lines.
    versions_key = None
    if versions is not None:
      versions_key = tuple(tuple(v) if v is not None else None for v in versions)
    fingerprint = (msg, versions_key, entity)
    if fingerprint in self.__s.output_seen:
      return
    self.__s.output_seen.add(fingerprint)
    self.__s.output_text.append(msg)

  def __vvprint(self, msg, entity=None, line=None,
                versions=None, plural=None, violation=None):  # pragma: no cover
    self.__verbose_print(msg, 2, entity, line, versions, plural=plural, violation=violation)

  def __vvvprint(self, msg, entity=None, line=None,
                 versions=None, plural=None, violation=None):  # pragma: no cover
    self.__verbose_print(msg, 3, entity, line, versions, plural=plural, violation=violation)

  # pragma: no cover
  def __vvvvprint(self, msg, entity=None, line=None,
                  versions=None, plural=None, violation=None):
    self.__verbose_print(msg, 4, entity, line, versions, plural=plural, violation=violation)

  def __add_module(self, module, line=None, col=None):
    if module in self.__s.user_defs:  # pragma: no cover
      self.__vvvvprint("Ignoring module '{0}' because it's user-defined!".format(module))
      return

    if self.__s.config.is_excluded(module):
      self.__vvprint("Excluding module: {0}".format(module))
      return

    if module not in self.__s.modules:
      self.__s.modules.append(module)
      self.__add_line_col(module, line, col)

  def __add_member(self, member, line=None, col=None):
    """Add member if fully-qualified name is known."""
    if member in self.__s.user_defs:
      self.__vvvvprint("Ignoring member '{0}' because it's user-defined!".format(member))
      return

    if self.__s.config.is_excluded(member):
      self.__vvprint("Excluding member: {0}".format(member))
      return

    if member in self.__s.mod_mem_reqs_rules:
      self.__s.members.append(member)
      self.__add_line_col(member, line, col)

  def __add_kwargs(self, function, keyword, line=None, col=None):
    if function in self.__s.user_defs:  # pragma: no cover
      self.__vvvvprint("Ignoring function '{0}' because it's user-defined!".format(function))
      return False

    if self.__s.config.is_excluded_kwarg(function, keyword):
      self.__vvprint("Excluding kwarg: {0}({1})".format(function, keyword))
      return None

    fn_kw = (function, keyword)
    if fn_kw not in self.__s.kwargs:
      self.__s.kwargs.append(fn_kw)
      self.__add_line_col(fn_kw, line, col)
    return True

  def __add_user_func_deco(self, ufd, line=None, col=None):
    if ufd in self.__s.user_defs:  # pragma: no cover
      self.__vvvvprint("Ignoring user function decorator '{0}' because it's user-defined!".
                       format(ufd))
      return

    if self.__s.config.is_excluded(ufd):  # pragma: no cover
      self.__vvprint("Excluding user function decorator: {0}".format(ufd))
      return

    if ufd in DECORATOR_USER_FUNCTIONS:
      self.__s.user_func_decorators.append(ufd)
      self.__add_line_col(ufd, line, col)

  def __add_strftime_directive(self, group, line=None, col=None):
    self.__s.strftime_directives.append(group)
    self.__add_line_col(group, line, col)

  def __add_bytes_directive(self, group, line=None, col=None):
    self.__s.bytes_directives.append(group)
    self.__add_line_col(group, line, col)

  def __add_codecs_error_handler(self, func, node):
    if func in CODECS_ERRORS_INDICES:
      idx = CODECS_ERRORS_INDICES[func]

      # Check indexed arguments.
      if 0 <= idx < len(node.args):
        arg = node.args[idx]
        name = None
        if sys.version_info >= (3, 8) and isinstance(arg, getattr(ast, "Constant")):
          name = arg.value
        elif hasattr(arg, "s"):
          name = arg.s
        if name is not None:
          if self.__s.config.is_excluded_codecs_error_handler(name):
            self.__vvprint("Excluding codecs error handler: {0}".format(name))
          else:
            self.__s.codecs_error_handlers.append(name)
            self.__add_line_col(name, node.lineno)

      # Check for "errors" keyword arguments.
      for kw in node.keywords:
        if kw.arg == "errors":
          if sys.version_info >= (3, 8) and isinstance(kw.value, getattr(ast, "Constant")):
            name = kw.value.value
          elif hasattr(kw.value, "s"):
            name = kw.value.s
          else:
            continue
          if self.__s.config.is_excluded_codecs_error_handler(name):
            self.__vvprint("Excluding codecs error handler: {0}".format(name))
            continue
          self.__s.codecs_error_handlers.append(name)
          self.__add_line_col(name, node.lineno)

  def __add_codecs_encoding(self, func, node):
    if func in CODECS_ENCODINGS_INDICES:
      for idx in CODECS_ENCODINGS_INDICES[func]:
        # Check indexed arguments.
        if 0 <= idx < len(node.args):
          arg = node.args[idx]
          if sys.version_info >= (3, 8) and isinstance(arg, getattr(ast, "Constant")):
            name = arg.value
          elif hasattr(arg, "s"):
            name = arg.s
          else:
            continue
          if self.__s.config.is_excluded_codecs_encoding(name):
            self.__vvprint("Excluding codecs encoding: {0}".format(name))
            continue
          self.__s.codecs_encodings.append(name)
          self.__add_line_col(name, node.lineno)

        # Check for "encoding", "data_encoding", "file_encoding" keyword arguments.
        for kw in node.keywords:
          if kw.arg in self.__s.codecs_encodings_kwargs:
            if sys.version_info >= (3, 8) and isinstance(kw.value, getattr(ast, "Constant")):
              name = kw.value.value
            elif hasattr(kw.value, "s"):
              name = kw.value.s
            else:
              continue
            if self.__s.config.is_excluded_codecs_encoding(name):
              self.__vvprint("Excluding codecs encoding: {0}".format(name))
              continue
            self.__s.codecs_encodings.append(name)
            self.__add_line_col(name, node.lineno)

  def __check_codecs_function(self, func, node):
    self.__add_codecs_error_handler(func, node)
    self.__add_codecs_encoding(func, node)

  def __add_user_def(self, name):
    self.__s.user_defs.add(name)

  def __add_user_def_node(self, node):
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Param)):
      self.__add_user_def(node.id)
    elif isinstance(node, str):
      self.__add_user_def(node)

  def __add_name_res(self, source, target):
    self.__s.name_res[source] = target

  def __add_name_res_type(self, source, target):
    """Keep source -> target in a dictionary. If source already exists then convert target to a set
    and add the new target value to it (if different).
    """
    if source not in self.__s.name_res_type:
      self.__s.name_res_type[source] = {target}
    else:
      self.__s.name_res_type[source].add(target)

  def __remove_function_return(self, name):
    self.__s.function_returns.pop(name, None)

  def __clear_function_returns_for_target(self, target):
    if isinstance(target, str):
      self.__remove_function_return(target)
      return
    if isinstance(target, ast.Name):
      self.__remove_function_return(target.id)
      return
    for n in assign_target_walk(target):
      if isinstance(n, ast.Name):
        self.__remove_function_return(n.id)

  def __resolve_annotation_type(self, node):
    """Resolve a type annotation node to a builtin type name, or None if it cannot be resolved.

    Supports plain builtin names (`-> str`) as well as subscripted generics whose base is a builtin
    (`-> list[str]` -> "list"). Non-builtin annotations (`-> MyClass`, `-> Optional[str]`) return
    None so that no assumptions are made about the deduced type.
    """
    while isinstance(node, ast.Subscript):
      node = node.value
    if isinstance(node, ast.Name):
      name = node.id
    elif isinstance(node, ast.Attribute):
      # e.g. `typing.List` or `collections.abc.Sequence`; only the leaf matters for builtins.
      name = dotted_name(self.__get_attribute_name(node)).rsplit(".", 1)[-1]
    else:
      return None
    if name in self.__s.builtin_types:
      return name
    return None

  def __is_builtin_type(self, name):
    return name in self.__s.builtin_types

  def __resolve_module_name(self, name):
    return self.__s.module_as_name[name] if name in self.__s.module_as_name else name

  def __resolve_class_base(self, node):
    if isinstance(node, ast.Name):
      name = node.id
      if name in self.__s.module_as_name:
        return self.__s.module_as_name[name]
      if name in self.__s.name_res:
        return self.__s.name_res[name]
      if name in self.__s.import_mem_mod:
        return dotted_name([self.__s.import_mem_mod[name], name])
      return None
    parts = self.__get_attribute_name(node)
    return dotted_name(parts) if parts else None

  def __get_attribute_name(self, node):
    """Retrieve full attribute name path, like ["ipaddress", "IPv4Address"] from:
    `Attribute(value=Name(id='ipaddress', ctx=Load()), attr='IPv4Address', ctx=Load())`
    Or ["Fraction", "as_integer_ratio"] from:
    `Attribute(value=Call(func=Name(id='Fraction', ctx=Load()), args=[Num(n=42)], keywords=[]),
               attr='as_integer_ratio', ctx=Load())`
    """
    # Avoid the BFS of ast.walk for fast paths of common `a.b.c` chains and `a.b.c()` calls.
    if isinstance(node, ast.Attribute):
      full_name = []
      cur = node
      while isinstance(cur, ast.Attribute):
        if hasattr(cur, "attr"):
          full_name.append(cur.attr)
        val = getattr(cur, "value", None)
        if isinstance(val, ast.Attribute):
          cur = val
          continue
        if val is not None and hasattr(val, "id"):
          full_name.append(self.__resolve_module_name(val.id))
          full_name.reverse()
          return full_name
        if isinstance(val, ast.Call) and hasattr(val, "func") and hasattr(val.func, "id") and \
           not val.args and not val.keywords:
          full_name.append(val.func.id)
          full_name.reverse()
          return full_name
        break

    full_name = []
    primi_type = False
    for attr in ast.walk(node):
      if len(full_name) > 0 and self.__is_builtin_type(full_name[0]):
        primi_type = True
      if isinstance(attr, ast.Attribute):
        if hasattr(attr, "attr"):
          full_name.append(attr.attr)
        if hasattr(attr, "value") and hasattr(attr.value, "id"):
          full_name.append(self.__resolve_module_name(attr.value.id))
      elif isinstance(attr, ast.Call):
        if hasattr(attr, "func") and hasattr(attr.func, "id"):
          full_name.append(attr.func.id)
      elif not primi_type:
        if isinstance(attr, ast.Dict):
          if len(full_name) == 0 or (full_name[0] != "dict" and full_name[-1] != "dict"):
            full_name.append("dict")
        elif isinstance(attr, ast.Set):
          if len(full_name) == 0 or (full_name[0] != "set" and full_name[-1] != "set"):
            full_name.append("set")
        elif isinstance(attr, ast.List):
          if len(full_name) == 0 or (full_name[0] != "list" and full_name[-1] != "list"):
            full_name.append("list")
        elif sys.version_info >= (3, 8):
          if isinstance(attr, getattr(ast, "Constant")):
            if isinstance(attr.value, str):
              name = "str"
              if len(full_name) == 0 or (full_name[0] != name and len(full_name) == 1):
                full_name.append(name)
            elif isinstance(attr.value, (int, float)):
              name = "int" if isinstance(attr.value, int) else "float"
              if name is not None and (len(full_name) == 0 or
                                       (full_name[0] != name and len(full_name) == 1)):
                full_name.append(name)
            elif isinstance(attr.value, bytes):
              if len(full_name) == 0 or (full_name[0] != "bytes" and len(full_name) == 1):
                full_name.append("bytes")
        else:
          if isinstance(attr, ast.Str):
            name = "str"
            if len(full_name) == 0 or (full_name[0] != name and len(full_name) == 1):
              full_name.append(name)
          elif isinstance(attr, ast.Num):
            t = type(attr.n)
            name = None
            if t is int:
              name = "int"
            elif t is float:
              name = "float"
            if name is not None and (len(full_name) == 0 or
                                     (full_name[0] != name and len(full_name) == 1)):
              full_name.append(name)
          elif hasattr(ast, "Bytes") and isinstance(attr, ast.Bytes):
            if len(full_name) == 0 or (full_name[0] != "bytes" and len(full_name) == 1):
              full_name.append("bytes")
    full_name.reverse()
    return full_name

  def __resolve_call_return_type(self, node):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and \
       node.func.id in self.__s.function_returns:
      return self.__s.function_returns[node.func.id]
    return None

  def __add_name_res_assign_node(self, node):
    if not hasattr(node, "value"):
      return  # pragma: no cover

    value_name = None
    type_name = None

    # If rvalue is a Call.
    if isinstance(node.value, ast.Call):
      # If the called function is user-defined and has a resolvable return type annotation, use
      # that type instead of the function name for type deduction (e.g. `def foo() -> str`).
      value_name = self.__resolve_call_return_type(node.value)
      if value_name is None:
        if isinstance(node.value.func, ast.Name):
          value_name = node.value.func.id
        elif isinstance(node.value.func, ast.Attribute):
          value_name = dotted_name(self.__get_attribute_name(node.value.func))

    # If rvalue is an Attribute list
    elif isinstance(node.value, ast.Attribute):
      value_name = dotted_name(self.__get_attribute_name(node.value))

    elif isinstance(node.value, ast.Dict):
      value_name = "dict"
    elif isinstance(node.value, ast.Set):
      value_name = "set"
    elif isinstance(node.value, ast.List):
      value_name = "list"

    # If rvalue is None
    elif sys.version_info >= (3, 8) and \
         isinstance(node.value, getattr(ast, "Constant")) and node.value.value is None:
      type_name = "None"
    elif ((3, 8) > sys.version_info >= (3, 4)) and \
         isinstance(node.value, ast.NameConstant) and node.value.value is None:
      type_name = "None"
    elif ((3, 4) > sys.version_info) and \
         isinstance(node.value, ast.Name) and node.value.id == "None":
      type_name = "None"

    # When a type name is used, and not a type instance.
    elif isinstance(node.value, ast.Name):
      type_name = node.value.id

    elif sys.version_info >= (3, 8):
      if isinstance(node.value, getattr(ast, "Constant")):
        v = node.value.value
        if isinstance(v, str):
          value_name = "str"
        elif isinstance(v, int):
          value_name = "int"
        elif isinstance(v, float):
          value_name = "float"
        elif isinstance(v, bytes):
          value_name = "bytes"
    else:
      if isinstance(node.value, ast.Str):
        value_name = "str"
      elif isinstance(node.value, ast.Num):
        n = node.value.n
        if isinstance(n, int):
          value_name = "int"
        elif isinstance(n, float):
          value_name = "float"
      elif hasattr(ast, "Bytes") and isinstance(node.value, ast.Bytes):
        value_name = "bytes"

    if value_name is None and type_name is None:
      return

    targets = []
    if hasattr(node, "targets"):
      targets = node.targets
    elif hasattr(node, "target"):
      targets.append(node.target)
    for target in targets:
      if isinstance(target, ast.Name):
        target_name = target.id
      elif isinstance(target, ast.Attribute) and type_name is not None and \
           not isinstance(node, ast.AugAssign):
        target_name = dotted_name(self.__get_attribute_name(target))
      else:
        continue
      if value_name is not None:
        self.__add_name_res(target_name, value_name)
      elif type_name is not None:
        self.__add_name_res_type(target_name, type_name)

  def __add_line_col(self, entity, line, col=None):
    if line is not None:
      self.__s.line_col_entities[entity] = (line, col)

  def __add_array_typecode(self, typecode, line=None, col=None):
    if typecode not in self.__s.array_typecodes:
      self.__s.array_typecodes.append(typecode)
      self.__add_line_col(typecode, line, col)

  def __is_no_line(self, line):
    return line in self.__no_lines

  def __check_unpacking_in_comprehension(self, value):
    # Via PEP 798, check for `*x`/`**x` as the leading value expr of a comprehension. Dict `**`
    # comprehensions are represented with `value=None`.
    if value is None or isinstance(value, ast.Starred):
      if not self.__s.unpacking_in_comprehension:
        self.__s.unpacking_in_comprehension = True
        self.__vvprint("unpacking in comprehension (PEP 798)", versions=[None, (3, 15)])

  def __after_visit_all(self):
    # Remove any modules and members that were added before any known user-definitions. Do it in
    # reverse so the indices are kept while traversing!
    for ud in self.__s.user_defs:
      for i in reverse_range(self.__s.modules):
        if self.__s.modules[i] == ud:  # pragma: no cover
          self.__vvvvprint("Ignoring module '{0}' because it's user-defined!".format(ud))
          del self.__s.modules[i]

      for i in reverse_range(self.__s.members):
        if self.__s.members[i] == ud:  # pragma: no cover
          self.__vvvvprint("Ignoring member '{0}' because it's user-defined!".format(ud))
          del self.__s.members[i]

  # Entry point of source visitor.
  def tour(self, node):
    self.visit(node)
    self.__after_visit_all()

  def visit(self, node):
    cache = SourceVisitor._visit_cache
    key = (type(self), type(node))
    method = cache.get(key)
    if method is None:
      method = getattr(type(self), "visit_" + type(node).__name__, type(self).generic_visit)
      cache[key] = method
    return method(self, node)

  def generic_visit(self, node):
    if hasattr(node, "lineno"):
      self.__s.line = node.lineno
    self.__s.depth += 1
    if self.__s.config.print_visits():
      self.__nprint("| " * self.__s.depth + ast.dump(node))  # pragma: no cover
    for field in node._fields:
      value = getattr(node, field, None)
      if isinstance(value, ast.AST):
        self.visit(value)
      elif isinstance(value, list):
        for item in value:
          if isinstance(item, ast.AST):
            self.visit(item)
    self.__s.depth -= 1

  def visit_Import(self, node):
    if self.__is_no_line(node.lineno):
      return

    # PEP 810: `lazy import` (3.15+).
    if hasattr(node, "is_lazy") and node.is_lazy:
      self.__s.lazy_imports = True
      self.__vvprint("lazy imports (PEP 810)", line=node.lineno,
                     versions=[None, (3, 15)])

    for name in node.names:
      line = node.lineno
      col = node.col_offset + 7  # "import" = 6 + 1
      self.__add_module(name.name, line, col)
      self.__add_member(name.name, line, col)
      bound_name = name.asname if name.asname is not None else name.name.split(".")[0]
      self.__remove_function_return(bound_name)
      if hasattr(name, "asname") and name.asname is not None:
        self.__s.module_as_name[name.asname] = name.name
        self.__add_user_def(name.asname)

  def visit_ImportFrom(self, node):
    if node.module is None:
      return  # pragma: no cover

    # Ignore modules that aren't top-level, such as `.typing` and `..typing` that are relative and
    # might be files in local packages.
    if hasattr(node, "level") and node.level > 0:
      return

    if self.__is_no_line(node.lineno):
      return

    # PEP 810: `lazy from ... import` (3.15+).
    if hasattr(node, "is_lazy") and node.is_lazy:
      self.__s.lazy_imports = True
      self.__vvprint("lazy imports (PEP 810)", line=node.lineno,
                     versions=[None, (3, 15)])

    from_col = 5  # "from" = 4 + 1
    self.__add_module(node.module, node.lineno, node.col_offset + from_col)

    # Remember module members and full module paths, like "ABC" member of module "abc" and "abc.ABC"
    # module.
    for name in node.names:
      if name.name == "*":
        # Ignore star import.
        pass
      elif name.name is not None:
        self.__s.import_mem_mod[name.name] = node.module
        comb_name = "{0}.{1}".format(node.module, name.name)
        line = node.lineno
        col = node.col_offset + from_col
        self.__add_module(comb_name, line, col)
        self.__add_member(comb_name, line, col)
        self.__add_member(name.name, line, col)
        bound_name = name.asname if name.asname is not None else name.name
        self.__remove_function_return(bound_name)
      if hasattr(name, "asname") and name.asname is not None:
        self.__s.module_as_name[name.asname] = node.module + "." + name.name
        self.__add_user_def(name.asname)

  def visit_Name(self, node):
    if node.id == "long":
      if self.__s.config.is_excluded("long"):
        self.__vvprint("Excluding long type")
      elif "long" in self.__s.user_defs:
        self.__vvvvprint("Ignoring member 'long' because it's user-defined!")
      else:
        self.__s.longv2 = True
        self.__vvprint("long is a v2 feature")
    elif node.id in ("True", "False"):
      self.__s.bool_const = True
      self.__vvvprint("True/False constant", versions=[(2, 3), (3, 0)])
    elif node.id == "__lazy_modules__":
      # Detected but no version requirement because earlier Python versions ignore it.
      self.__s.lazy_modules = True
      self.__vvprint("`__lazy_modules__`", line=node.lineno)

  def visit_Print(self, node):  # pragma: no cover
    self.__s.printv2 = True
    self.generic_visit(node)

  def visit_Starred(self, node):
    # Unpacking assignment is when a starred expression `*` is used on the left-hand side of an
    # assignment, like `*a, b = [1, 2, 3]`.
    if isinstance(node.ctx, ast.Store):
      self.__s.unpacking_assignment = True
      self.__vvprint("unpacking assignment", versions=[None, (3, 0)])
    self.generic_visit(node)

  def __set_generalized_unpacking(self):
    self.__s.generalized_unpacking = True
    self.__vvprint("generalized unpacking", versions=[None, (3, 5)])

  def __check_generalized_unpacking(self, node):
    # Call arguments and keywords: Check if more than one unpacking is used or if unpacking is used
    # before the end. This is so because in 3.4, unpacking in function call parameter list is only
    # allowed at the end of the parameter list, and only one unpacking is allowed.
    if isinstance(node, ast.Call):
      if not node.args and not node.keywords:
        return

      if hasattr(node, "args") and hasattr(ast, "Starred"):
        total = len(node.args)
        pos = []
        for i in range(total):
          if is_valid_star_unpack(node.args[i]):
            pos.append(i)
        if len(pos) > 1 or any(p < total - 1 for p in pos):
          self.__set_generalized_unpacking()
          return

      if hasattr(node, "keywords"):
        total = len(node.keywords)
        pos = []
        for i in range(total):
          kw = node.keywords[i]
          if kw.arg is None and kw.value is not None:
            pos.append(i)
        if len(pos) > 1 or any(p < total - 1 for p in pos):
          self.__set_generalized_unpacking()
          return

    # Any unpacking in tuples, sets, or lists is generalized unpacking.
    elif isinstance(node, (ast.Tuple, ast.Set, ast.List)) and hasattr(ast, "Starred"):
      if any(is_valid_star_unpack(elt) for elt in node.elts):
        self.__set_generalized_unpacking()
        return

    # Any unpacking in dicts is generalized unpacking.
    elif isinstance(node, ast.Dict):
      if any(key is None and value is not None
             for (key, value) in zip(node.keys, node.values)):
        self.__set_generalized_unpacking()

  def __push_function_name(self, name):
    self.__s.function_name = name
    self.__s.function_name_stack.append(name)

  def __pop_function_name(self):
    self.__s.function_name = self.__s.function_name_stack.pop() \
      if len(self.__s.function_name_stack) > 0 else None

  def visit_Call(self, node):
    if self.__is_no_line(node.lineno):
      return

    if hasattr(node, "func"):
      func = node.func

      if hasattr(func, "id"):
        self.__push_function_name(func.id)
        self.__add_member(func.id, node.lineno, node.col_offset)

        if func.id in self.__s.import_mem_mod:
          name = self.__s.import_mem_mod[func.id] + "." + func.id
          self.__check_codecs_function(name, node)
        elif func.id in self.__s.module_as_name:
          name = self.__s.module_as_name[func.id]
          self.__check_codecs_function(name, node)

        if func.id == "print":
          self.__s.printv3 = True
        elif func.id == "array" or\
             (func.id in self.__s.module_as_name and
              self.__s.module_as_name[func.id] == "array.array"):
          for arg in node.args:
            if sys.version_info >= (3, 8):
              if isinstance(arg, getattr(ast, "Constant")) and isinstance(arg.value, str):
                # "array" = 5 + 1 = 6
                self.__add_array_typecode(arg.value, node.lineno, node.col_offset + 6)
            else:
              if isinstance(arg, ast.Str) and hasattr(arg, "s"):
                # "array" = 5 + 1 = 6
                self.__add_array_typecode(arg.s, node.lineno, node.col_offset + 6)
        elif func.id == "pow" and len(node.args) == 3:
          # Check if the second of three arguments of pow() is negative.
          if is_int_node(node.args[0]) and is_neg_int_node(node.args[1]) and \
             is_int_node(node.args[2]):
            self.__s.mod_inverse_pow = True
            self.__vvprint("modular inverse pow()", versions=[None, (3, 8)])
        elif func.id == "super" and len(node.args) == 0:
          self.__s.super_no_args = True
          self.__vvprint("super() without arguments", versions=[None, (3, 0)], plural=False)
      elif hasattr(func, "attr"):
        attr = func.attr
        if (sys.version_info >= (3, 8) and attr == "format" and hasattr(func, "value") and
             isinstance(func.value, getattr(ast, "Constant")) and
             isinstance(func.value.value, str) and
             "{}" in func.value.value) \
           or \
           (sys.version_info < (3, 8) and attr == "format" and hasattr(func, "value") and
             isinstance(func.value, ast.Str) and
             "{}" in func.value.s):
          # There cannot be "{" before or "}" after an occurrence of "{}" since "{{}}" means simply
          # an escaped "{}" and won't be replaced.
          if (sys.version_info >= (3, 8) and
              STR_27_FORMAT_REGEX.search(func.value.value) is not None) \
               or \
               (sys.version_info < (3, 8) and STR_27_FORMAT_REGEX.search(func.value.s) is not None):
            self.__vvprint("`\"..{}..\".format(..)`", versions=[(2, 7), (3, 0)])
            self.__s.format27 = True
        elif attr in ("strftime", "strptime") and hasattr(node, "args"):
          for arg in node.args:
            look_for = None
            if sys.version_info >= (3, 8) and isinstance(arg, getattr(ast, "Constant")):
              look_for = arg.value
            elif hasattr(arg, "s"):
              look_for = arg.s
            if look_for is not None:
              for directive in STRFTIME_DIRECTIVE_REGEX.findall(look_for):
                self.__add_strftime_directive(directive, node.lineno)

      if isinstance(func, ast.Attribute):
        self.__push_function_name(dotted_name(self.__get_attribute_name(func)))
        self.__check_codecs_function(self.__s.function_name, node)
        if self.__s.function_name == "array.array":
          for arg in node.args:
            if sys.version_info >= (3, 8):
              if isinstance(arg, getattr(ast, "Constant")) and isinstance(arg.value, str):
                # "array.array" = 5 + 1 + 5 + 1 = 12
                self.__add_array_typecode(arg.value, node.lineno, node.col_offset + 12)
            else:
              if isinstance(arg, ast.Str) and hasattr(arg, "s"):
                # "array.array" = 5 + 1 + 5 + 1 = 12
                self.__add_array_typecode(arg.s, node.lineno, node.col_offset + 12)

    self.__check_generalized_unpacking(node)
    self.generic_visit(node)
    self.__pop_function_name()

  def visit_Attribute(self, node):
    full_name = self.__get_attribute_name(node)
    line = node.lineno

    # Resolve members on direct calls with a resolvable return annotation.
    ret_type = self.__resolve_call_return_type(node.value)
    if ret_type is not None:
      self.__add_member(dotted_name([ret_type, node.attr]), line)

    if len(full_name) > 0:
      dotted = dotted_name(full_name)
      for mod in self.__s.modules:
        if full_name[0] == mod:
          self.__add_module(dotted, line)
        elif full_name[0] in self.__s.import_mem_mod:
          self.__add_member(dotted_name([self.__s.import_mem_mod[full_name[0]], full_name]),
                            line)
      self.__add_member(dotted, line)

      if full_name[0] in self.__s.name_res:
        res = self.__s.name_res[full_name[0]]
        if res in self.__s.import_mem_mod:
          mod = self.__s.import_mem_mod[res]
          self.__add_member(dotted_name([mod, res, full_name[1:]]), line)

        # Try as a fully-qualified name.
        else:
          self.__add_member(dotted_name([res, full_name[1:]]), line)

        # Check for two-tier names, like
        #   d = {}        <- "dict"
        #   i = d.items() <- "dict.items"
        #   i.mapping     <- "dict.items.mapping"
        parts = res.split(".")
        if len(parts) > 0 and parts[0] in self.__s.name_res:
          res2 = self.__s.name_res[parts[0]]
          self.__add_member(dotted_name([res2, parts[1:], full_name[1:]]), line)
    self.generic_visit(node)

  def visit_keyword(self, node):
    excluded = False
    for func_name in self.__s.function_name_stack:
      # kwarg related.
      exp_name = func_name.split(".")

      # Check if function is imported from module.
      if func_name in self.__s.import_mem_mod:
        mod = self.__s.import_mem_mod[func_name]
        excluded |= \
          self.__add_kwargs(dotted_name([mod, func_name]), node.arg, self.__s.line) is None

      # When having "ElementTree.tostringlist", for instance, and include mapping "{'ElementTree':
      # 'xml.etree'}" then try piecing them together to form a match.
      elif exp_name[0] in self.__s.import_mem_mod:
        mod = self.__s.import_mem_mod[exp_name[0]]
        excluded |= \
          self.__add_kwargs(dotted_name([mod, func_name]), node.arg, self.__s.line) is None

      # Lookup indirect names via variables.
      elif exp_name[0] in self.__s.name_res:
        res = self.__s.name_res[exp_name[0]]
        if res in self.__s.import_mem_mod:
          mod = self.__s.import_mem_mod[res]
          excluded |= \
            self.__add_kwargs(dotted_name([mod, res, exp_name[1:]]), node.arg,
                              self.__s.line) is None

        # Try as FQN.
        else:
          excluded |= \
            self.__add_kwargs(dotted_name([res, exp_name[1:]]), node.arg, self.__s.line) is None

      # Only add direct function if not found via module/class/member.
      else:
        excluded |= self.__add_kwargs(func_name, node.arg, self.__s.line) is None

      # A chained receiver, like `Path.cwd().exists(follow_symlinks=True)`, yields intermediate
      # call(s) in the name (`Path.cwd.exists`) that hide the real method being called. When the
      # full name didn't match a known kwarg rule, retry with the intermediate call(s) collapsed
      # away, keeping the receiver plus the final method (`Path.exists`). The receiver root may
      # already be resolved and span several segments (e.g. `pathlib.Path.cwd.exists`), so try
      # every receiver-length prefix joined with the final method. Only accept a collapsed form
      # that corresponds to an actual kwarg rule, to avoid false matches.
      if len(exp_name) > 2:
        method = exp_name[-1]
        for end in range(len(exp_name) - 1, 0, -1):
          collapsed = exp_name[:end] + [method]

          # Resolve the receiver root the same way as the primary lookups above.
          if collapsed[0] in self.__s.import_mem_mod:
            collapsed = [self.__s.import_mem_mod[collapsed[0]]] + collapsed
          elif collapsed[0] in self.__s.name_res:
            res = self.__s.name_res[collapsed[0]]
            if res in self.__s.import_mem_mod:
              collapsed = [self.__s.import_mem_mod[res], res] + collapsed[1:]
            else:
              collapsed = [res] + collapsed[1:]

          collapsed_name = dotted_name(collapsed)
          if (collapsed_name, node.arg) in self.__s.kwargs_reqs_rules:
            excluded |= self.__add_kwargs(collapsed_name, node.arg, self.__s.line) is None
            break

    # Visit keyword values unless the keyword rule was explicitly excluded.
    if not excluded:
      self.generic_visit(node)

  def visit_Bytes(self, node):
    self.__s.bytesv3 = True
    self.__vvprint("byte string (b'..') or `str` synonym", versions=[(2, 6), (3, 0)])

    if sys.version_info >= (3, 12):
      for directive in BYTES_DIRECTIVE_REGEX.findall(str(node.value)):
        self.__add_bytes_directive(directive, node.lineno)
    else:
      if hasattr(node, "s"):
        for directive in BYTES_DIRECTIVE_REGEX.findall(str(node.s)):
          self.__add_bytes_directive(directive, node.lineno)

  def __is_dict(self, node):
    """Checks if node is a dict either by direct instance, name, constructor, function/lambda body,
    or subscript index value."""
    if isinstance(node, ast.Dict):
      return True
    if isinstance(node, ast.Name) and\
       node.id in self.__s.name_res and self.__s.name_res[node.id] == "dict":
      return True
    if isinstance(node, ast.Call):
      if isinstance(node.func, ast.Name) and node.func.id == "dict":
        return True
      if isinstance(node.func, ast.Lambda) and self.__is_dict(node.func.body):
        return True
    elif isinstance(node, ast.Subscript):
      n = None
      if sys.version_info >= (3, 9):
        if isinstance(node.slice, getattr(ast, "Constant")) and isinstance(node.slice.value, int):
          n = node.slice.value
      elif sys.version_info >= (3, 8):
        if isinstance(node.slice, ast.Index) and \
           isinstance(node.slice.value, getattr(ast, "Constant")) and \
           isinstance(node.slice.value.value, int):
          n = node.slice.value.value
      else:
        if isinstance(node.slice, ast.Index) and isinstance(node.slice.value, ast.Num):
          n = node.slice.value.n
      if isinstance(n, int):
        for tup in ast.iter_fields(node.value):
          if (tup[0] == "elts" or tup[0] == "values") and n < len(tup[1]) and\
             self.__is_dict(tup[1][n]):
            return True
    return False

  def __resolve_full_name(self, name):
    """Tries to resolve name into a fully dotted name. Takes name as a string, ast.Name or
ast.Call(func=ast.Name)."""
    if isinstance(name, ast.Name):
      name = name.id
    elif isinstance(name, ast.Call) and isinstance(name.func, ast.Name):
      name = name.func.id
    elif isinstance(name, ast.Attribute):
      name = dotted_name(self.__get_attribute_name(name))
    name = self.__s.name_res[name] if name in self.__s.name_res else name
    if name in self.__s.module_as_name:
      return self.__s.module_as_name[name]
    if name in self.__s.import_mem_mod:
      return dotted_name([self.__s.import_mem_mod[name], name])
    return name

  def __is_none_or_name(self, node):
    if is_none_node(node):
      return True
    name = None
    if isinstance(node, ast.Name):
      name = node.id
    elif isinstance(node, ast.Attribute):
      name = dotted_name(self.__get_attribute_name(node))
    return name is not None and \
      ((name not in self.__s.name_res and name not in self.__s.user_defs) or
       (name in self.__s.name_res_type))

  def visit_BinOp(self, node):
    # Examples:
    #   BinOp(left=Bytes(s=b'%4x'), op=Mod(), right=Num(n=10))
    #   BinOp(left=Call(func=Name(id='bytearray', ctx=Load()), args=[Bytes(s=b'%x')], keywords=[]),
    #         op=Mod(), right=Num(n=10))
    if (sys.version_info >= (3, 8) and isinstance(node.left, getattr(ast, "Constant")) and
         isinstance(node.left.value, bytes) and
         isinstance(node.op, ast.Mod)) or \
       (sys.version_info < (3, 8) and
         hasattr(ast, "Bytes") and isinstance(node.left, ast.Bytes) and
         isinstance(node.op, ast.Mod)):
      self.__s.bytes_format = True
      self.__vvprint("bytes `%` formatting or `str` synonym", versions=[(2, 6), (3, 5)])

    if (isinstance(node.left, ast.Call) and isinstance(node.left.func, ast.Name) and
         node.left.func.id == "bytearray") and isinstance(node.op, ast.Mod):
      self.__s.bytearray_format = True
      self.__vvprint("bytearray `%` formatting", versions=[None, (3, 5)])

    # Example:
    # BinOp(left=Dict(keys=[Constant(value='a')], values=[Constant(value=1)]),
    #       op=BitOr(),
    #       right=Dict(keys=[Constant(value='b')], values=[Constant(value=2)]))
    if isinstance(node.op, ast.BitOr):
      left_dict = self.__is_dict(node.left)
      right_dict = self.__is_dict(node.right)
      left_special = self.__resolve_full_name(node.left) in DICT_UNION_SUPPORTED_TYPES
      right_special = self.__resolve_full_name(node.right) in DICT_UNION_SUPPORTED_TYPES
      if (left_dict or left_special) and (right_dict or right_special):
        self.__s.dict_union = True
        self.__vvprint("dict union (dict | dict)", line=node.lineno, versions=[None, (3, 9)])

      if self.__s.union_types_enabled and self.__is_none_or_name(node.left) and \
        self.__is_none_or_name(node.right):
        self.__s.union_types = True
        self.__vvprint("union types as `X | Y`", line=node.lineno, versions=[None, (3, 10)],
                       plural=True)

    self.generic_visit(node)

  def visit_Constant(self, node):
    if hasattr(node, "value"):
      # From 3.8, Bytes(s=b'%x') is represented as Constant(value=b'%x', kind=None) instead.
      if isinstance(node.value, bytes):
        self.__s.bytesv3 = True
        self.__vvprint("byte string (b'..') or `str` synonym", versions=[(2, 6), (3, 0)])

        for directive in BYTES_DIRECTIVE_REGEX.findall(str(node.value)):
          self.__add_bytes_directive(directive, node.lineno)

      if node.value is True or node.value is False:
        self.__s.bool_const = True
        self.__vvvprint("True/False constant", versions=[(2, 3), (3, 0)])

    # From 3.8, Ellipsis() is represented as Constant(value=Ellipsis)
    if is_ellipsis_node(node):
      self.visit_Ellipsis(node)

  def visit_JoinedStr(self, node):
    self.__s.fstrings = True
    self.__vvprint("f-strings", versions=[None, (3, 6)])

    if self.__s.fstring_self_doc_enabled and hasattr(node, "values") and \
       hasattr(node, "end_lineno"):
      if self.__fstr.is_self_doc(node):
        self.__s.fstrings_self_doc = True
        self.__vvprint("self-documenting f-strings", versions=[None, (3, 8)])

    # PEP 701 fstrings detection requires Python 3.12+ to parse the syntax in the first place, and
    # avoids both false positives and false negatives.
    if self.__s.fstrings_pep701_enabled and sys.version_info >= (3, 12) and \
       hasattr(node, "values") and hasattr(node, "end_lineno"):
      if self.__fstr.pep701_violation(node) is not None:
        self.__s.fstrings_pep701 = True
        self.__vvprint("f-strings (PEP 701)", versions=[None, (3, 12)])

    # `await` was only allowed within f-string expressions from 3.7.
    if hasattr(node, "values") and self.__fstring_has_await(node):
      self.__s.fstrings_await = True
      self.__vvprint("`await` in f-string", versions=[None, (3, 7)])

    self.generic_visit(node)

  def __fstring_has_await(self, node):
    for value in node.values:
      if isinstance(value, ast.FormattedValue) and self.__contains_await(value):
        return True
    return False

  def __contains_await(self, node):
    if isinstance(node, ast.Await):
      return True
    for child in ast.iter_child_nodes(node):
      if self.__contains_await(child):
        return True
    return False

  # Mark variable names as aliases.
  def visit_Assign(self, node):
    if self.__is_no_line(node.lineno):
      return
    for target in node.targets:
      self.__clear_function_returns_for_target(target)
      for n in assign_target_walk(target):
        self.__add_user_def_node(n)
    self.__add_name_res_assign_node(node)
    self.generic_visit(node)

  def __is_union_type(self, node):
    name = None
    if isinstance(node, ast.Name):
      name = node.id
    elif isinstance(node, ast.Attribute):
      name = dotted_name(self.__get_attribute_name(node))
    return name is not None and \
       ((name not in self.__s.name_res and name not in self.__s.user_defs) or
        # AugAssign: both variable names are the same so require two types.
        (name in self.__s.name_res_type and len(self.__s.name_res_type[name]) > 1) or
        # Unless it's the target value, then require not name res, is user def and res type.
        (name not in self.__s.name_res and name in self.__s.user_defs and
         name in self.__s.name_res_type))

  def visit_AugAssign(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__add_user_def_node(node.target)
    self.__clear_function_returns_for_target(node.target)
    self.__add_name_res_assign_node(node)

    # |=
    if isinstance(node.op, ast.BitOr):
      # Example:
      # AugAssign(target=Name(id='d', ctx=Store()),
      #           op=BitOr(),
      #           value=Dict(keys=[Constant(value='b')], values=[Constant(value=2)]))
      if self.__is_dict(node.value):
        full_name = self.__resolve_full_name(node.target)
        if full_name in DICT_UNION_MERGE_SUPPORTED_TYPES or self.__is_dict(node.target):
          self.__s.dict_union_merge = True
          self.__vvprint("dict union merge (dict var |= dict)", line=node.lineno,
                         versions=[None, (3, 9)])

      # Example:
      # Assign(targets=[Name(id='a', ctx=Store())],
      #        value=Name(id='str', ctx=Load()))
      # AugAssign(target=Name(id='a', ctx=Store()),
      #           op=BitOr(),
      #           value=Name(id='int', ctx=Load()))
      elif self.__s.union_types_enabled and self.__is_union_type(node.target) and \
        self.__is_union_type(node.value):
        self.__s.union_types = True
        self.__vvprint("union types as `a = X; a |= Y`", line=node.lineno, versions=[None, (3, 10)],
                       plural=True)

    self.generic_visit(node)

  def visit_AnnAssign(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__add_user_def_node(node.target)
    self.__clear_function_returns_for_target(node.target)
    self.__add_name_res_assign_node(node)
    if self.__s.config.eval_annotations():
      self.generic_visit(node)
    else:
      self.__s.maybe_annotations = True
    self.__s.annotations = True
    self.__s.var_annotations = True
    self.__vvprint("variable annotations", line=node.lineno, versions=[None, (3, 6)])
    if hasattr(node, "annotation"):
      ann = node.annotation
      if (isinstance(ann, ast.Name) and ann.id == "Final") or \
         (isinstance(ann, ast.Subscript) and hasattr(ann.value, "id") and
           ann.value.id == "Final"):
        self.__s.final_annotations = True
        self.__vvprint("final variable annotations", line=node.lineno, versions=[None, (3, 8)])
      elif (isinstance(ann, ast.Name) and ann.id == "Literal") or \
         (isinstance(ann, ast.Subscript) and hasattr(ann.value, "id") and
           ann.value.id == "Literal"):
        self.__s.literal_annotations = True
        self.__vvprint("literal variable annotations", line=node.lineno, versions=[None, (3, 8)])

  def __check_relaxed_decorators(self, node):
    # Checking for relaxed decorators, i.e. decorators that aren't a dotted name (name or attribute)
    # or a function call. `Load()` is also ignored since they occur all over the place for
    # non-relaxed decorators, too.
    for decorator in node.decorator_list:
      if self.__is_no_line(decorator.lineno):
        continue
      # If decorator is a function call, then only look in the body branch, not arguments and
      # such.
      for n in ast.walk(decorator if not isinstance(decorator, ast.Call) else decorator.func):
        if not isinstance(n, (ast.Name, ast.Attribute, ast.Load)):
          self.__s.relaxed_decorators = True
          self.__vvprint("relaxed decorators", line=decorator.lineno, versions=[None, (3, 9)])
          break

  def __check_user_func_decorators(self, node):
    # Checking for user function decorators, i.e. decorators that aren't used as function calls but
    # names, and they take the docorated function as argument in the decorator.
    for decorator in node.decorator_list:
      if self.__is_no_line(decorator.lineno):
        continue
      # Not ast.Call.
      if isinstance(decorator, (ast.Name, ast.Attribute)):
        if isinstance(decorator, ast.Name):
          name = decorator.id
        elif isinstance(decorator, ast.Attribute):
          name = dotted_name(self.__get_attribute_name(decorator))
        if name in self.__s.import_mem_mod:
          name = dotted_name([self.__s.import_mem_mod[name], name])
        elif name in self.__s.module_as_name:
          name = self.__s.module_as_name[name]
        self.__add_user_func_deco(name, line=decorator.lineno)

  def __set_annotations(self, node):
    self.__s.annotations = True
    self.__vvprint("annotations", line=node.lineno, versions=[None, (3, 0)])

  def __set_literal_annotations(self, node):
    if self.__s.config.eval_annotations():
      self.__s.literal_annotations = True
      self.__vvprint("literal variable annotations", line=node.lineno, versions=[None, (3, 8)])
    else:
      self.__s.maybe_annotations = True

  def __handle_FunctionDef(self, node):
    if self.__is_no_line(node.lineno):
      return False

    # Add function name and argument names as user-defs.
    self.__add_user_def(node.name)

    # Remember a statically-resolvable return type annotation so that calls to this function can
    # take part in type deduction. E.g. `def foo() -> str` allows `foo().removeprefix()` to be
    # recognized as a `str` member. A redefinition without a resolvable annotation clears any stale
    # entry so calls no longer assume the previous function's return type.
    ret_type = None
    if hasattr(node, "returns") and node.returns:
      ret_type = self.__resolve_annotation_type(node.returns)
    if ret_type is not None:
      self.__s.function_returns[node.name] = ret_type
    else:
      self.__remove_function_return(node.name)

    # Module-level `__dir__()` is supported by `dir()` and `__getattr__(name)` through lookup since
    # 3.7 but it isn't a version requirement because it has always been possible to define such
    # functions.
    args = node.args
    if self.__s.depth == 1 and self.__s.is_init_file and\
       (not hasattr(args, "posonlyargs") or len(args.posonlyargs) == 0) and\
       (not hasattr(args, "kwonlyargs") or len(args.kwonlyargs) == 0) and\
       (not hasattr(args, "kwarg") or args.kwarg is None):
      if node.name == "__dir__" and len(args.args) == 0:
        self.__s.module_dir_func = True
        self.__vvprint("module `__dir__()` supported by `dir()` since 3.7", line=node.lineno)
      elif node.name == "__getattr__" and len(args.args) == 1:
        self.__s.module_getattr_func = True
        self.__vvprint("module `__getattr__(name)` supported through lookup since 3.7",
                       line=node.lineno)

    if getattr(node, "decorator_list", None):
      decos = node.decorator_list
      # Exclude only if all decorators are excluded, otherwise the function decorator version
      # requirement should still be in effect.
      if not all(self.__is_no_line(deco.lineno) for deco in decos):
        deco_line = [deco.lineno for deco in decos if not self.__is_no_line(deco.lineno)][0]
        self.__s.function_decorators = True
        self.__vvprint("function decorators", line=deco_line, versions=[(2, 4), (3, 0)])
        self.__check_relaxed_decorators(node)
        self.__check_user_func_decorators(node)

    if sys.version_info >= (3, 12) and len(node.type_params) > 0:
      self.__s.generic_function = True
      self.__vvprint("generic function `def f[T](): ...`", line=node.lineno,
                     versions=[None, (3, 12)])

    user_defs_copy = self.__s.user_defs.copy()
    function_returns_copy = self.__s.function_returns.copy()

    # Don't visit returns annotations if not evaluating annotations. It is only possible by setting
    # it as None since it always will be visited via the AST functions.
    returns_copy = None
    if not self.__s.config.eval_annotations() and hasattr(node, "returns") and node.returns:
      returns_copy, node.returns = node.returns, None

    self.generic_visit(node)

    self.__s.user_defs = user_defs_copy
    self.__s.function_returns = function_returns_copy
    if returns_copy:
      node.returns = returns_copy

    # Check if the return annotation is set
    if hasattr(node, "returns") and node.returns:
      self.__set_annotations(node)
      return True

    for arg in node.args.args:
      if not hasattr(arg, "annotation") or not arg.annotation:
        continue

      self.__set_annotations(node)

      ann = arg.annotation
      if (isinstance(ann, ast.Name) and ann.id == "Literal") or \
         (isinstance(ann, ast.Subscript) and
         hasattr(ann.value, "id") and ann.value.id == "Literal"):
        self.__set_literal_annotations(node)
        break

      attr_name = dotted_name(self.__get_attribute_name(ann))
      if attr_name in ("Literal", "typing.Literal"):
        self.__set_literal_annotations(node)
        break

    return True

  def visit_FunctionDef(self, node):
    self.__handle_FunctionDef(node)

  def __has_yield_in_scope(self, node):
    if hasattr(node, "lineno") and self.__is_no_line(node.lineno):
      return False
    if isinstance(node, (ast.Yield, ast.YieldFrom)):
      return True

    # Skip nested bodies, but scan the full definition header for yields, including annotations
    # and type parameters. This syntax check is independent of annotation evaluation.
    nested_scope = isinstance(node, (ast.FunctionDef, ast.Lambda, ast.ClassDef,
                                     getattr(ast, "AsyncFunctionDef", ast.FunctionDef)))
    for field, value in ast.iter_fields(node):
      if nested_scope and field == "body":
        continue
      values = value if isinstance(value, list) else [value]
      if any(isinstance(child, ast.AST) and self.__has_yield_in_scope(child) for child in values):
        return True
    return False

  def visit_AsyncFunctionDef(self, node):
    seen_await = self.__s.seen_await
    if self.__handle_FunctionDef(node):
      self.__s.coroutines = True
      self.__vvprint("coroutines (async)", line=node.lineno, versions=[None, (3, 5)], plural=True)
      if any(self.__has_yield_in_scope(statement) for statement in node.body):
        self.__s.async_generator = True
        self.__vvprint("async generators (yield in async function)",
                       line=node.lineno, versions=[None, (3, 6)], plural=True)

      # Reset to seen awaits before async function.
      self.__s.seen_await = seen_await

  def visit_Lambda(self, node):
    user_defs_copy = self.__s.user_defs.copy()
    self.generic_visit(node)
    self.__s.user_defs = user_defs_copy

  def visit_Await(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__s.coroutines = True
    self.__vvprint("coroutines (await)", versions=[None, (3, 5)], plural=True)
    self.__s.seen_await += 1
    self.generic_visit(node)

  def visit_ClassDef(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__add_user_def(node.name)
    self.__add_name_res_type(node.name, node.name)

    if getattr(node, "decorator_list", None):
      decos = node.decorator_list
      # Exclude only if all decorators are excluded, otherwise the class decorator version
      # requirement should still be in effect.
      if not all(self.__is_no_line(deco.lineno) for deco in decos):
        deco_line = [deco.lineno for deco in decos if not self.__is_no_line(deco.lineno)][0]
        self.__s.class_decorators = True
        self.__vvprint("class decorators", line=deco_line, versions=[(2, 6), (3, 0)])
        self.__check_relaxed_decorators(node)

    if getattr(node, "keywords", None):
      for keyword in node.keywords:
        if keyword.arg == "metaclass":
          self.__s.metaclass_class_keyword = True
          self.__vvprint("'metaclass' class keyword", versions=[None, (3, 0)])
        elif keyword.arg in ("closed", "extra_items"):
          for base in node.bases:
            base_name = self.__resolve_class_base(base)
            if base_name is None or \
               (base_name, keyword.arg) not in self.__s.kwargs_reqs_rules:
              continue
            self.__s.function_name_stack.append(base_name)
            try:
              self.visit_keyword(keyword)
            finally:
              self.__s.function_name_stack.pop()

    if sys.version_info >= (3, 12) and len(node.type_params) > 0:
      self.__s.generic_class = True
      self.__vvprint("generic class `class C[T]: ...`", versions=[None, (3, 12)])

    function_returns_copy = self.__s.function_returns.copy()

    self.__s.seen_class += 1
    self.generic_visit(node)
    # `visit_AnnAssign` doesn't call `generic_visit` when annotations aren't evaluated, so annotated
    # assignment values inside class bodies would otherwise be missed.
    for n in node.body:
      if isinstance(n, ANN_ASSIGN):
        self.generic_visit(n)
    self.__s.seen_class -= 1
    self.__s.function_returns = function_returns_copy

    # Clear after restore because a class name binds in the enclosing scope.
    self.__remove_function_return(node.name)

  def visit_NameConstant(self, node):
    if node.value is True or node.value is False:  # pragma: no cover
      self.__s.bool_const = True
      self.__vvvprint("True/False constant", versions=[(2, 3), (3, 0)])

  def visit_NamedExpr(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__add_user_def_node(node.target)
    self.__clear_function_returns_for_target(node.target)
    self.__s.named_exprs = True
    self.__vvprint("named expressions", versions=[None, (3, 8)])
    self.generic_visit(node)

  def visit_arguments(self, node):
    all_args = []
    if hasattr(node, "args"):
      all_args += node.args

    if hasattr(node, "posonlyargs") and len(node.posonlyargs) > 0:
      self.__s.pos_only_args = True
      self.__vvprint("positional-only parameters", versions=[None, (3, 8)])
      all_args += node.posonlyargs

    if hasattr(node, "kwonlyargs") and len(node.kwonlyargs) > 0:
      self.__s.kw_only_args = True
      self.__vvprint("keyword-only parameters", versions=[None, (3, 0)])
      all_args += node.kwonlyargs

    if hasattr(node, "vararg"):
      all_args.append(node.vararg)
      if is_valid_star_unpack(getattr(node.vararg, "annotation", None)):
        self.__s.starred_vararg_annotation = True
        self.__vvprint("starred vararg annotation (`def f(*args: *Ts)`)", line=node.vararg.lineno,
                       versions=[None, (3, 11)])
    if hasattr(node, "kwarg"):
      all_args.append(node.kwarg)

    for arg in all_args:
      if arg:
        self.__add_user_def_node(arg)
        self.__clear_function_returns_for_target(arg)
        if hasattr(arg, "arg"):
          self.__add_user_def_node(arg.arg)
          self.__clear_function_returns_for_target(arg.arg)

    self.generic_visit(node)

  def visit_Nonlocal(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__s.nonlocal_stmt = True
    self.__vvprint("`nonlocal`", versions=[None, (3, 0)])
    self.generic_visit(node)

  def visit_YieldFrom(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__s.yield_from = True
    self.__vvprint("`yield from`", versions=[None, (3, 3)])
    self.generic_visit(node)

  def __is_unparenthesized_unpacking(self, node):
    """`*a, b` without enclosing parentheses, like in `return *a, b`."""
    if sys.version_info < (3, 8) or not isinstance(node, ast.Tuple) or\
       not any(is_valid_star_unpack(elt) for elt in node.elts):
      return False
    # The position of a parenthesized tuple includes its parentheses, so it neither starts at its
    # first element nor ends at its last.
    first, last = node.elts[0], node.elts[-1]
    if (node.lineno, node.col_offset) == (first.lineno, first.col_offset) or\
       (node.end_lineno, node.end_col_offset) == (last.end_lineno, last.end_col_offset):
      return True

    # Otherwise the span starts with a `(`, which can still belong to the first element, like in
    # `return (a), *b, (c)` or `return (a), *b,`. The tuple is parenthesized only if that `(` is
    # closed by a `)` ending the span. Positions are UTF-8 byte offsets into the source as given to
    # `ast.parse()`, which honors a BOM or coding cookie.
    try:
      if self.__utf8_lines is None:
        src = self.__source
        if isinstance(src, bytes):
          src = src.decode(tokenize.detect_encoding(io.BytesIO(src).readline)[0])
        self.__utf8_lines = src.encode("utf-8").splitlines(True)
      lines = self.__utf8_lines[node.lineno - 1:node.end_lineno]
      lines[-1] = lines[-1][:node.end_col_offset]
      lines[0] = lines[0][node.col_offset:]
      span = b"".join(lines).decode("utf-8")
      # Tokens, so that parentheses in strings and comments do not count.
      parens = [tok[1] for tok in tokenize.generate_tokens(io.StringIO(span, None).readline)
                if tok[0] == tokenize.OP and tok[1] in ("(", ")")]
    except (SyntaxError, UnicodeError, tokenize.TokenError):  # pragma: no cover
      return False
    depth = 0
    for paren in parens[:-1]:
      depth += 1 if paren == "(" else -1
      if depth == 0:
        return True
    return not span.endswith(")")

  def __check_unpacking_in_return_yield(self, node):
    if self.__is_unparenthesized_unpacking(node.value):
      self.__s.unpacking_in_return_yield = True
      self.__vvprint("unparenthesized unpacking in `return`/`yield`", line=node.lineno,
                     versions=[None, (3, 8)])

  def visit_Return(self, node):
    if not self.__is_no_line(node.lineno):
      self.__check_unpacking_in_return_yield(node)
    self.generic_visit(node)

  def visit_Yield(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__check_unpacking_in_return_yield(node)
    self.generic_visit(node)

  def visit_Raise(self, node):
    if self.__is_no_line(node.lineno):
      return
    if hasattr(node, "cause") and node.cause is not None:
      self.__s.raise_cause = True
      self.__vvprint("exception cause", line=node.lineno, versions=[None, (3, 0)])
      if is_none_node(node.cause):
        self.__s.raise_from_none = True
        self.__vvprint("raise ... from None", line=node.lineno, versions=[None, (3, 3)])

    # Names used within `raise ..` should be detected as members being used.
    branches = []
    if hasattr(node, "exc"):
      branches.append(node.exc)
    if hasattr(node, "cause"):
      branches.append(node.cause)
    if hasattr(node, "type"):  # pragma: no cover
      branches.append(node.type)
    for branch in branches:
      if branch is not None:
        for n in ast.walk(branch):
          if isinstance(n, ast.Name):
            self.__add_member(n.id, n.lineno, n.col_offset)

    self.generic_visit(node)

  def visit_ExceptHandler(self, node):
    if self.__is_no_line(node.lineno):
      return

    line = self.__get_source_line(node.lineno, node.col_offset)
    if line is not None and line.startswith("except") and line[6:].lstrip().startswith("*"):
      self.__s.except_star = True
      self.__vvprint("`except*`", line=node.lineno, versions=[None, (3, 11)])

    # Copy current user-defs and add scoped ones. Note that except handler name is an `ast.Name` in
    # py2 and `str` in py3.
    user_defs_copy = self.__s.user_defs.copy()
    if hasattr(node, "name") and node.name is not None:
      self.__add_user_def_node(node.name)
      self.__clear_function_returns_for_target(node.name)

    # Names used within `except ..:` should be detected as members being used.
    if node.type is not None:
      for n in ast.walk(node.type):
        if isinstance(n, ast.Name):
          self.__add_member(n.id, n.lineno, n.col_offset)

    self.generic_visit(node)
    self.__s.user_defs = user_defs_copy

  # Comprehensions:
  #
  # Target assignments must be handled first because elements of comprehensions will be visited
  # first! But they aren't handled in `visit_comprehension()` because they'd be evaluated twice
  # then.

  def __handle_comprehensions(self, comps):
    """Expects a list of `ast.comprehension` nodes. Returns previous user-defs."""
    user_defs_copy = self.__s.user_defs.copy()
    for comp in comps:
      for target in assign_target_walk(comp.target):
        self.__add_user_def_node(target)
    return user_defs_copy

  def visit_ListComp(self, node):
    self.__check_unpacking_in_comprehension(node.elt)
    user_defs_copy = self.__handle_comprehensions(node.generators)
    self.generic_visit(node)
    self.__s.user_defs = user_defs_copy

  def visit_SetComp(self, node):
    self.__check_unpacking_in_comprehension(node.elt)
    self.__s.set_comp = True
    self.__vvprint("set comprehensions", versions=[(2, 7), (3, 0)])

    user_defs_copy = self.__handle_comprehensions(node.generators)
    self.generic_visit(node)
    self.__s.user_defs = user_defs_copy

  def visit_GeneratorExp(self, node):
    self.__check_unpacking_in_comprehension(node.elt)
    user_defs_copy = self.__handle_comprehensions(node.generators)
    self.generic_visit(node)
    self.__s.user_defs = user_defs_copy

  def visit_DictComp(self, node):
    self.__check_unpacking_in_comprehension(node.value)
    self.__s.dict_comp = True
    self.__vvprint("dict comprehensions", versions=[(2, 7), (3, 0)])

    user_defs_copy = self.__handle_comprehensions(node.generators)
    self.generic_visit(node)
    self.__s.user_defs = user_defs_copy

  def visit_comprehension(self, node):
    if hasattr(node, "is_async") and node.is_async == 1:
      self.__s.async_comprehension = True
      self.__vvprint("async comprehensions", versions=[None, (3, 7)])

    seen_await = self.__s.seen_await
    self.generic_visit(node)
    if self.__s.seen_await > seen_await:
      self.__s.await_in_comprehension = True
      self.__vvprint("await in comprehensions", versions=[None, (3, 7)])

    # Reset to seen awaits before comprehension.
    self.__s.seen_await = seen_await

  # <Comprehensions

  def visit_MatMult(self, node):
    self.__s.mat_mult = True
    self.__vvprint("infix matrix multiplication", versions=[None, (3, 5)])
    self.generic_visit(node)

  def visit_Continue(self, node):
    # Only accept continue in try-finally if no intermediary loops have been encountered.
    if len(self.__s.try_finally) > 0:
      (seen_for, seen_while) = self.__s.try_finally[-1]
      if seen_for == self.__s.seen_for and seen_while == self.__s.seen_while:
        self.__s.continue_in_finally = True
        self.__vvprint("continue in finally block", line=node.lineno, versions=[None, (3, 8)])

  def __handle_with(self, node):
    if self.__is_no_line(node.lineno):  # pragma: no cover
      return

    # Copy current user-defs and add scoped ones.
    user_defs_copy = self.__s.user_defs.copy()
    if hasattr(node, "items"):
      for withitem in node.items:
        if hasattr(withitem, "optional_vars") and withitem.optional_vars is not None:
          self.__clear_function_returns_for_target(withitem.optional_vars)
          for n in assign_target_walk(withitem.optional_vars):
            self.__add_user_def_node(n)
      if len(node.items) > 1:
        # This feature can only be reliably detected when vermin is running on Python 3.3+.
        # On older versions of Python, multiple context expressions in a `with` statement are
        # automatically unrolled by the built-in `ast` module into
        # With(
        #   context_expr=<expr1>,
        #   optional_vars=<target1>,
        #   body=[
        #     With(
        #       context_expr=<expr2>,
        #       optional_vars=<target2>,
        #       body=...)
        #   ]
        # )
        # and cannot be differentiated from manually writing multiple layers of `with` statements.
        self.__s.multi_withitem = True
        self.__vvprint("multiple context expressions in a `with` statement",
                       line=node.lineno, versions=[(2, 7), (3, 1)], plural=True)

        # Check for "with (" with "with" part on the first line such that it doesn't match with
        # "with (" further down. Note that we don't check for the ending parenthesis because that
        # would yield a syntax error if missing anyway. This feature is supposed to work from 3.10+
        # but it works from 3.9+.
        lines = self.__get_source_lines(node.lineno, node.lineno + 10)
        match = WITH_PAREN_REGEX.search(lines)
        if match is not None and match.start() < len(lines.splitlines()[0]):
          self.__s.with_parentheses = True
          self.__vvprint("multiple context expressions in a `with` statement with parentheses",
                         line=node.lineno, versions=[None, (3, 9)])
    elif hasattr(node, "optional_vars") and node.optional_vars is not None:  # pragma: no cover
      self.__clear_function_returns_for_target(node.optional_vars)
      for n in assign_target_walk(node.optional_vars):
        self.__add_user_def_node(n)

    self.generic_visit(node)

    # This is to minimize false positives, though the vars lives after the scope.
    self.__s.user_defs = user_defs_copy

  def visit_With(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__s.with_statement = True
    self.__vvprint("`with`", line=node.lineno, versions=[(2, 5), (3, 0)])
    self.__handle_with(node)

  def visit_AsyncWith(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__s.async_with_statement = True
    self.__vvprint("`async with`", line=node.lineno, versions=[None, (3, 5)])
    self.__handle_with(node)

  def visit_Dict(self, node):
    self.__check_generalized_unpacking(node)
    self.generic_visit(node)

  def visit_Tuple(self, node):
    self.__check_generalized_unpacking(node)
    self.generic_visit(node)

  def visit_List(self, node):
    self.__check_generalized_unpacking(node)
    self.generic_visit(node)

  def visit_Set(self, node):
    self.__s.set_literals = True
    self.__vvprint("set literals", line=node.lineno, versions=[(2, 7), (3, 0)])
    self.__check_generalized_unpacking(node)
    self.generic_visit(node)

  def __check_builtin_generic_annotation(self, name):
    if self.__s.config.eval_annotations():
      if name in self.__s.user_defs:
        self.__vvvvprint("Ignoring type '{0}' because it's user-defined!".format(name))
      else:
        self.__s.builtin_generic_type_annotations = True
        self.__vvprint("builtin generic type annotation ({0}[..])".format(name),
                       versions=[None, (3, 9)])
    else:
      self.__s.maybe_annotations = True

  def __is_starred_subscript(self, node):
    # a[1, *r] and a[(1, *r)] have the same AST. Only the former needs 3.11.
    if sys.version_info < (3, 11) or not any(is_valid_star_unpack(e) for e in node.elts):
      return False
    first = node.elts[0]
    if (node.lineno, node.col_offset) == (first.lineno, first.col_offset):
      return True
    if self.__s.source is None:
      return False
    try:
      text = ast.get_source_segment(self.__s.source, node)  # novermin
      if not text:
        return False

      # The parentheses may enclose only the first index, as in a[(1), *r].
      depth = 0
      for token in tokenize.generate_tokens(io.StringIO("[" + text + "]").readline):
        if token.type != tokenize.OP:
          continue
        if token.string == "(":
          depth += 1
        elif token.string == ")":
          depth -= 1
        elif token.string == "," and depth == 0:
          return True
    except (tokenize.TokenError, SyntaxError, UnicodeError, IndexError):
      return False
    return False

  def visit_Subscript(self, node):
    if self.__is_no_line(node.lineno):
      return

    if isinstance(node.value, (ast.Name, ast.Attribute)):
      if isinstance(node.value, ast.Name):
        coll_name = node.value.id
      else:
        coll_name = dotted_name(self.__get_attribute_name(node.value))
      full_coll_name = None
      if coll_name in self.__s.import_mem_mod:
        full_coll_name = dotted_name([self.__s.import_mem_mod[coll_name], coll_name])
      if coll_name in BUILTIN_GENERIC_ANNOTATION_TYPES:
        self.__check_builtin_generic_annotation(coll_name)
      elif full_coll_name in BUILTIN_GENERIC_ANNOTATION_TYPES:
        self.__check_builtin_generic_annotation(full_coll_name)
      else:
        if coll_name in self.__s.module_as_name:
          full_coll_name = self.__s.module_as_name[coll_name]
        if full_coll_name in BUILTIN_GENERIC_ANNOTATION_TYPES:
          self.__check_builtin_generic_annotation(full_coll_name)
        elif coll_name in self.__s.name_res_type:
          for t in self.__s.name_res_type[coll_name]:
            if t in BUILTIN_GENERIC_ANNOTATION_TYPES:
              self.__check_builtin_generic_annotation(t)

    slices_node = node.slice
    if hasattr(ast, 'ExtSlice') and isinstance(slices_node, ast.ExtSlice):  # pragma: no cover
      for n in slices_node.dims:
        if is_ellipsis_node(n):
          self.__s.ellipsis_nodes_in_slices.add(n)
    else:
      if sys.version_info < (3, 9) and hasattr(ast, 'Index') and isinstance(slices_node, ast.Index):
        slices_node = slices_node.value
      if is_ellipsis_node(slices_node):
        self.__s.ellipsis_nodes_in_slices.add(slices_node)
      if isinstance(slices_node, ast.Tuple):
        if self.__is_starred_subscript(slices_node):
          self.__s.starred_subscript = True
          self.__vvprint("starred subscript (`a[1, *rest]`)", line=node.lineno,
                         versions=[None, (3, 11)])
        for n in slices_node.elts:
          if is_ellipsis_node(n):
            self.__s.ellipsis_nodes_in_slices.add(n)

    # `slice[...]` subscript support (3.15+).
    if isinstance(node.value, ast.Name) and node.value.id == "slice" \
       and "slice" not in self.__s.user_defs:
      self.__s.slice_subscription = True
      self.__vvprint("slice subscription", line=node.lineno,
                     versions=[None, (3, 15)])

    self.generic_visit(node)

  def visit_Match(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__s.pattern_matching = True
    self.__vvprint("pattern matching", line=node.lineno, versions=[None, (3, 10)])
    self.generic_visit(node)

  def visit_MatchAs(self, node):
    if node.name is not None:
      self.__remove_function_return(node.name)
    self.generic_visit(node)

  def visit_MatchStar(self, node):
    if node.name is not None:
      self.__remove_function_return(node.name)
    self.generic_visit(node)

  def visit_MatchMapping(self, node):
    if node.rest is not None:
      self.__remove_function_return(node.rest)
    self.generic_visit(node)

  def visit_MatchValue(self, node):
    has_unary_plus = any(isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.UAdd)
                         for n in ast.walk(node))

    # In early 3.15 builds, the folded `+` survives only in the source at the pattern's start.
    if not has_unary_plus:
      line = self.__get_source_line(node.lineno, node.col_offset)
      has_unary_plus = line is not None and line.startswith("+")

    if has_unary_plus:
      self.__s.unary_plus_match_pattern = True
      self.__vvprint("unary `+` in match literal pattern", line=node.lineno,
                     versions=[None, (3, 15)])
    self.generic_visit(node)

  # Comment-excluded lines skip conditional blocks if enabled.

  def visit_If(self, node):
    if not self.__is_no_line(node.lineno):
      self.generic_visit(node)

  def visit_IfExp(self, node):
    if not self.__is_no_line(node.lineno):
      self.generic_visit(node)

  def __handle_for(self, node):
    if not self.__is_no_line(node.lineno):
      self.__s.seen_for += 1

      if self.__is_unparenthesized_unpacking(node.iter):
        self.__s.unpacking_in_for_iterable = True
        self.__vvprint("unparenthesized unpacking in `for` iterable", line=node.lineno,
                       versions=[None, (3, 9)])

      # Copy current user-defs and add scoped ones.
      user_defs_copy = self.__s.user_defs.copy()
      self.__clear_function_returns_for_target(node.target)
      for n in assign_target_walk(node.target):
        self.__add_user_def_node(n)

      # Check if any value of the for-iterable is a dictionary, then associate for-target variable
      # with a ditionary type such that sub-levels of the for-loop can use it for dict union merge
      # detection.
      old_name_res = self.__s.name_res
      if hasattr(node.target, "id"):
        for tup in ast.iter_fields(node.iter):
          if tup[0] == "elts" or tup[0] == "values":
            if any(self.__is_dict(elm) for elm in tup[1]):
              self.__s.name_res[node.target.id] = "dict"
              break

      self.generic_visit(node)
      self.__s.seen_for -= 1
      self.__s.name_res = old_name_res

      # This is to minimize false positives, though the vars lives after the scope.
      self.__s.user_defs = user_defs_copy

  def visit_For(self, node):
    self.__handle_for(node)

  def visit_AsyncFor(self, node):
    if self.__is_no_line(node.lineno):
      return
    self.__s.async_for = True
    self.__vvprint("async for-loops", line=node.lineno, versions=[None, (3, 5)])
    self.__handle_for(node)

  def visit_While(self, node):
    if not self.__is_no_line(node.lineno):
      self.__s.seen_while += 1
      self.generic_visit(node)
      self.__s.seen_while -= 1

  def visit_Delete(self, node):
    if self.__is_no_line(node.lineno):
      return
    for target in node.targets:
      self.__clear_function_returns_for_target(target)
    self.generic_visit(node)

  def __handle_Try(self, node):
    if self.__is_no_line(node.lineno):
      return

    if sys.version_info >= (3, 14) and hasattr(node, "handlers"):
      for handler in node.handlers:
        if isinstance(handler, ast.ExceptHandler) and isinstance(handler.type, ast.Tuple) \
          and len(handler.type.elts) > 1:
          seg = ast.get_source_segment(self.__s.source, handler.type)  # novm
          if seg is not None and not seg.strip().startswith("("):
            self.__s.except_multi_without_parens = True
            self.__vvprint("`except` or `except*` with multiple types without parentheses",
                           line=handler.type.lineno, versions=[None, (3, 14)])

    if hasattr(node, "finalbody"):
      self.__s.try_finally.append((self.__s.seen_for, self.__s.seen_while))
      for stm in node.finalbody:
        self.visit(stm)
      if len(self.__s.try_finally) > 0:
        self.__s.try_finally.pop()

    self.generic_visit(node)

  def visit_Try(self, node):
    self.__handle_Try(node)

  def visit_TryStar(self, node):
    self.__handle_Try(node)

  def visit_TryExcept(self, node):
    self.__handle_Try(node)  # pragma: no cover

  def visit_TryFinally(self, node):
    self.__handle_Try(node)  # pragma: no cover

  def visit_BoolOp(self, node):
    if not self.__is_no_line(node.lineno):
      self.generic_visit(node)

  def visit_Ellipsis(self, node):
    # Force identity testing instead of equality testing.
    if not any(n is node for n in self.__s.ellipsis_nodes_in_slices):
      self.__s.ellipsis_out_of_slices = True
      self.__vvprint("ellipsis literal (`...`) out of slices", versions=[None, (3, 0)],
                     plural=False)

  def visit_TypeAlias(self, node):
    if not self.__is_no_line(node.lineno):
      self.__s.type_alias_statement = True
      self.__vvprint("type alias statement (`type X = SomeType`)", versions=[None, (3, 12)],
                     plural=False)
      if self.__s.seen_class > 0:
        for n in ast.walk(node.value):
          if isinstance(n, ast.Lambda) or \
            (hasattr(ast, "comprehension") and isinstance(n, ast.comprehension)):
            self.__s.type_alias_statement_class_scope_lambda = True
            self.__vvprint("type alias statement using lambda/comp in class scope",
                           versions=[None, (3, 13)], plural=False)
            break
      self.generic_visit(node)

  def visit_TemplateStr(self, node):
    if not self.__is_no_line(node.lineno):
      self.__s.template_string_literal = True
      self.__vvprint("template string literal (`t'text {var}'`)", versions=[None, (3, 14)],
                     plural=False)

  # Ignore unused nodes as a speed optimization.

  def visit_alias(self, node):
    pass  # pragma: no cover

  def visit_Load(self, node):
    pass  # pragma: no cover

  def visit_Store(self, node):
    pass  # pragma: no cover

  def visit_Pass(self, node):
    pass  # pragma: no cover

  def visit_Num(self, node):
    pass  # pragma: no cover

  def visit_Not(self, node):
    pass  # pragma: no cover

  def visit_Add(self, node):
    pass  # pragma: no cover

  def visit_Sub(self, node):
    pass  # pragma: no cover

  def visit_Mult(self, node):
    pass  # pragma: no cover

  def visit_Div(self, node):
    pass  # pragma: no cover

  def visit_BitAnd(self, node):
    pass  # pragma: no cover

  def visit_Or(self, node):
    pass  # pragma: no cover

  def visit_BitOr(self, node):
    pass  # pragma: no cover

  def visit_Eq(self, node):
    pass  # pragma: no cover

  def visit_NotEq(self, node):
    pass  # pragma: no cover

  def visit_Lt(self, node):
    pass  # pragma: no cover

  def visit_Gt(self, node):
    pass  # pragma: no cover

  def visit_In(self, node):
    pass  # pragma: no cover

  def visit_Is(self, node):
    pass  # pragma: no cover

  def visit_Break(self, node):
    pass  # pragma: no cover

  def visit_Mod(self, node):
    pass  # pragma: no cover

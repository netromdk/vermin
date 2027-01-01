import io
import sys
import os
import tokenize
from collections import deque

from .formats import ParsableFormat
from .rules import MOD_REQS, MOD_MEM_REQS, KWARGS_REQS

class SourceState:
  """Source file visitation state."""

  def __init__(self, config, path=None, source=None):
    assert config is not None, "Config must be specified!"
    self.config = config
    self.parsable = isinstance(config.format(), ParsableFormat)

    self.path = "<unknown>" if path is None else path

    if isinstance(source, bytes):
      # Source segments must use the same encoding as the parser for AST column offsets.
      try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(source).readline)
        self.source = source.decode(encoding)
      except (SyntaxError, LookupError, UnicodeError):
        self.source = source.decode(errors="replace")
    else:
      self.source = source

    if self.parsable and not sys.platform.startswith("win32"):
      for c in (":", "\n"):
        assert c not in self.path, "Path '{0}' cannot contain '{1}'".format(self.path, c)

    self.is_init_file = os.path.basename(self.path) == "__init__.py"

    self.depth = 0
    self.line = 1
    self.lines = None

    # List of lines of output text.
    self.output_text = []

    # Set of (msg, versions, entity) fingerprints to avoid duplicate output lines.
    self.output_seen = set()

    # Whether violations were found while visiting
    self.found_violation = False

    # Line/column of entities for vvv-printing.
    self.line_col_entities = {}

    self.modules = []
    self.members = []
    self.printv2 = False
    self.printv3 = False
    self.format27 = False  # If format is used so that it requires 2.7+, like '{}' etc.
    self.longv2 = False
    self.bytesv3 = False
    self.fstrings = False
    self.fstrings_self_doc = False
    self.fstrings_pep701 = False
    self.fstrings_await = False
    self.bool_const = False
    self.annotations = False
    self.var_annotations = False
    self.final_annotations = False
    self.literal_annotations = False
    self.coroutines = False
    self.async_generator = False
    self.async_comprehension = False
    self.async_generator_expression = False
    self.nested_async_comprehension = False
    self.async_for = False
    self.await_in_comprehension = False

    # Whether the innermost function is `async def`, and the comprehensions already checked for
    # `async for` and `await`.
    self.in_async_function = False
    self.async_checked_comprehensions = set()
    self.named_exprs = False
    self.kw_only_args = False
    self.pos_only_args = False
    self.nonlocal_stmt = False
    self.yield_from = False
    self.raise_cause = False
    self.raise_from_none = False
    self.set_literals = False
    self.set_comp = False
    self.dict_comp = False
    self.mat_mult = False
    self.continue_in_finally = False
    self.seen_for = 0
    self.seen_while = 0
    self.seen_class = 0
    self.try_finally = []
    self.mod_inverse_pow = False
    self.function_name = None
    self.function_name_stack = deque()
    self.kwargs = []
    self.user_func_decorators = []
    self.strftime_directives = []
    self.bytes_directives = []
    self.codecs_error_handlers = []
    self.codecs_encodings = []
    self.with_statement = False
    self.async_with_statement = False
    self.multi_withitem = False
    self.with_parentheses = False
    self.generalized_unpacking = False
    self.unpacking_assignment = False
    self.ellipsis_out_of_slices = False
    self.bytes_format = False
    self.bytearray_format = False
    self.dict_union = False
    self.dict_union_merge = False
    self.builtin_generic_type_annotations = False
    self.function_decorators = False
    self.class_decorators = False
    self.relaxed_decorators = False
    self.module_dir_func = False
    self.module_getattr_func = False
    self.pattern_matching = False
    self.union_types = False
    self.builtin_types = {"dict", "set", "list", "unicode", "str", "int", "float", "long", "bytes",
                          "bytearray", "frozenset", "tuple", "bool", "memoryview"}
    self.codecs_encodings_kwargs = ("encoding", "data_encoding", "file_encoding")
    self.super_no_args = False
    self.except_star = False
    self.starred_subscript = False
    self.starred_vararg_annotation = False
    self.metaclass_class_keyword = False

    # `type X = SomeType`.
    self.type_alias_statement = False

    # `type X = SomeType` with lambda or comprehension in `SomeType` with the annotation being
    # defined in a class scope.
    self.type_alias_statement_class_scope_lambda = False

    # `class C[T]: ...`
    self.generic_class = False

    # `def f[T](): ...`
    self.generic_function = False

    # `t'text {var}'`
    self.template_string_literal = False

    # `*x` unpacking in comprehension value expressions (PEP 798).
    self.unpacking_in_comprehension = False

    # `lazy import` statement (PEP 810).
    self.lazy_imports = False

    # `__lazy_modules__` module attribute.
    self.lazy_modules = False

    # `slice` type subscript support, e.g. `slice[1:2:3]`.
    self.slice_subscription = False

    # Unary `+` in match literal patterns, e.g. `case +1:`.
    self.unary_plus_match_pattern = False

    # `except` or `execpt*` with multiple types without parentheses.
    self.except_multi_without_parens = False

    # Imported members of modules, like "exc_clear" of "sys".
    self.import_mem_mod = {}

    # Name -> name resolutions.
    self.name_res = {}

    # Name -> type resolutions. Is a dictionary of sets.
    self.name_res_type = {}

    # Function name -> resolved return type, for user-defined functions with a return annotation
    # that can be statically resolved to a builtin type (e.g. `def foo() -> str`).
    self.function_returns = {}

    # User-defined symbols to be ignored.
    self.user_defs = set()

    # Typecodes for use with `array.array(typecode, [init..])`.
    self.array_typecodes = []

    # Module as-name -> name.
    self.module_as_name = {}

    # Lines that should be ignored if they have the comment "novermin" or "novm".
    self.no_lines = set()

    self.fstring_self_doc_enabled = self.config.has_feature("fstring-self-doc")
    self.fstrings_pep701_enabled = self.config.has_feature("fstring-pep701")

    # Default to disabling union types detection because it sometimes fails to report it correctly
    # due to using heuristics.
    self.union_types_enabled = self.config.has_feature("union-types")

    # Used for incompatible versions texts.
    self.info_versions = {}

    # Keep track of all Ellipsis nodes in slices for detecting Ellipsis out of slices.
    self.ellipsis_nodes_in_slices = set()

    # Might be using generic/literal annotations that require `--eval-annotations` to work.
    self.maybe_annotations = False

    self.mod_rules = MOD_REQS(self.config)
    self.mod_mem_reqs_rules = MOD_MEM_REQS(self.config)
    self.kwargs_reqs_rules = KWARGS_REQS(self.config)

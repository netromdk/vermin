import ast
import io
import sys
import re
from tokenize import generate_tokens, COMMENT, NEWLINE, NL, STRING

# 'type' identifier [type_params] "=" expression
TYPE_ALIAS_STMT = re.compile(r"type\s+(\w+)\s+(\[.+?\]\s+)?=\s+(.+)")

# 'case' pattern-clause containing a unary '+' before a number literal
UNARY_PLUS_MATCH_PATTERN = re.compile(r"case\s[^:]*\+\s*[0-9.]")

# None-coalescing operator `??`
NONE_COALESCE_OPERATOR = re.compile(r"\?\?")

class Parser:
  def __init__(self, source, path=None):
    self.__source = source
    self.__path = "<unknown>" if path is None else path

  def parse(self, parse_comments=True):
    """Parse python source into an AST."""
    node = ast.parse(self.__source, filename=self.__path)
    novermin = set()
    if parse_comments:
      novermin = self.comments()
    return (node, novermin)

  def comments(self):
    """Finds 'novermin' and 'novm' comments and associates to line numbers."""
    novermin = set()
    src = self.__source
    if isinstance(src, bytes):
      src = src.decode(errors="ignore")

    if "novermin" not in src and "novm" not in src:
      return novermin

    try:
      tokens = generate_tokens(io.StringIO(src).readline)
    except Exception:  # pragma: no cover
      return novermin

    def find_comment(comment, lineno, alone):
      if comment.startswith("novermin") or comment.startswith("novm"):
        # Associate with next line if the comment is "alone" on a line, i.e. '#' starts the line.
        novermin.add(lineno + 1 if alone else lineno)
        return True
      return False

    prev_newline = False
    multiline_string = None
    for token in tokens:
      # Unpack instead of using `TokenInfo` because Python 3.0 returns 5-tuples instead.
      ttype, string, start, end, _ = token
      lno, lcol, lend = start[0], start[1], end[0]

      if ttype == STRING:
        string = string.strip()
        if (string.startswith("\"\"\"") and string.endswith("\"\"\"")) or\
           (string.startswith("'''") and string.endswith("'''")):
          multiline_string = (lno, lend)
      elif ttype == COMMENT:
        # For multi-line strings, any comment marking starts at the beginning and not at the end.
        if multiline_string is not None and multiline_string[1] == lno:
          lno = multiline_string[0]
        multiline_string = None

        # Check each comment segment for "novermin" and "novm", not just the start of the whole
        # comment. A comment is alone on a line if the previous token is a newline or the line
        # column is zero.
        alone = (prev_newline or lcol == 0)
        for segment in string[1:].strip().split("#"):
          find_comment(segment.strip(), lno, alone)

      prev_newline = ttype in (NEWLINE, NL)
    return novermin

  def detect(self, config):
    """Parse python source into an AST and yield minimum versions."""
    assert config is not None
    try:
      (node, novermin) = self.parse(config.parse_comments())
      return (node, [], novermin, None)
    except SyntaxError:
      # Python 3.0 and 3.1 closures break if using `as err` in the except block because they are
      # implicitly deleted at the block exit.
      err = sys.exc_info()[1]

      def format_error(msg, versions):
        """Generate an error message, as would be done by the SourceVisitor."""
        return config.format()\
          .format_output_line(msg, path=err.filename, line=err.lineno, col=err.offset,
                              versions=versions, violation=True)

      text = err.text.strip() if err.text is not None else ""
      lmsg = err.msg.lower()  # pylint: disable=no-member

      # `print expr` is a Python 2 construct, in v3 it's `print(expr)`.
      # NOTE: This is only triggered when running a python 3 on v2 code!
      if lmsg.find("missing parentheses in call to 'print'") != -1:
        msg = "info: `{0}` requires 2.0".format(text)
        versions = [(2, 0), None]
        return (None, versions, set(), format_error(msg, versions))

      # Type alias statements.
      # NOTE: This is only triggered with Python 3.11 or older.
      if lmsg == "invalid syntax" and TYPE_ALIAS_STMT.match(text) is not None:
        msg = "info: type alias statement `{0}`".format(text)
        versions = [None, (3, 12)]
        return (None, versions, set(), format_error(msg, versions))

      # Unary `+` in match literal patterns.
      # NOTE: This is only triggered with Python 3.14 or older.
      if lmsg == "invalid syntax" and UNARY_PLUS_MATCH_PATTERN.search(text) is not None:
        msg = "info: unary `+` in match literal pattern `{0}`".format(text)
        versions = [None, (3, 15)]
        return (None, versions, set(), format_error(msg, versions))

      # NOTE: This is only triggered with Python 3.13 or older. Note that 3.9 or older shows a
      # different syntax error.
      if "multiple exception types must be parenthesized" in lmsg \
         or (lmsg == "invalid syntax" and text.startswith("except")):
        msg = "info: `except` or `except*` with multiple types without parentheses: `{0}`".\
          format(text)
        versions = [None, (3, 14)]
        return (None, versions, set(), format_error(msg, versions))

      # None-coalescing operator `??`.
      # NOTE: This is only triggered with Python 3.15 or older.
      if lmsg == "invalid syntax" and NONE_COALESCE_OPERATOR.search(text) is not None and \
         0 <= err.offset < len(text) and text[err.offset] == "?":
        msg = "info: None-coalescing operator `{0}`".format(text)
        versions = [None, (3, 16)]
        return (None, versions, set(), format_error(msg, versions))

      min_versions = [(0, 0), (0, 0)]
      if config.pessimistic():
        min_versions[sys.version_info.major - 2] = None
      msg = "error: {0}: {1}".format(err.msg, text)
      return (None, min_versions, set(), format_error(msg, min_versions))

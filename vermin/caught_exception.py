import ast
from collections import deque

# Node types are matched by name since not all of them exist in every supported Python version.
FUNCTION_NODES = ("FunctionDef", "AsyncFunctionDef")
SCOPE_NODES = FUNCTION_NODES + ("ClassDef", "Lambda", "ListComp", "SetComp", "DictComp",
                                "GeneratorExp")
NAMED_NODES = FUNCTION_NODES + ("ClassDef", "ExceptHandler", "MatchAs", "MatchStar")

def bound_names(node):
  """Names that are bound, or deleted, by the node itself and not by its child nodes."""
  kind = type(node).__name__
  if kind == "Name":
    return [] if isinstance(node.ctx, ast.Load) else [node.id]
  if kind in NAMED_NODES:
    return [node.name]
  if kind in ("Import", "ImportFrom"):
    return [alias.asname or alias.name.split(".")[0] for alias in node.names]
  if kind == "MatchMapping":
    return [node.rest]
  return []

def scope_walk(nodes):
  """Walk nodes without entering nested scopes. The nodes of the nested scopes are yielded."""
  todo = deque(nodes)
  while todo:
    node = todo.popleft()
    yield node
    if type(node).__name__ not in SCOPE_NODES:
      todo.extend(ast.iter_child_nodes(node))

class CaughtExceptionVisitor(ast.NodeVisitor):
  """Finds the attributes used on `ex` of `except .. as ex` while it refers to the caught exception.

Nodes are visited in order of evaluation, and nothing more is found once the name is rebound or
deleted. To minimize false positives, that is also the case when it only might have happened, like
in the body of an `if`."""

  def __init__(self, handler):
    self.attributes = []

    # Types the exception might have: the caught ones and those it's checked against in the handler.
    self.types = [handler.type]

    self.__name = handler.name
    self.__is_caught = True
    self.__assigned = set()
    self.__visit_all(handler.body)

  def __visit_all(self, nodes):
    for node in nodes:
      if node is not None:
        self.visit(node)

  # These don't invoke the methods of the super class to not reach the recursion limit before
  # `SourceVisitor` does.

  def visit(self, node):
    if self.__is_caught:
      getattr(self, "visit_" + type(node).__name__, self.generic_visit)(node)

  def generic_visit(self, node):
    for child in ast.iter_child_nodes(node):
      self.visit(child)
    if self.__name in bound_names(node):
      self.__is_caught = False

  def __is_exception(self, node):
    return isinstance(node, ast.Name) and node.id == self.__name

  def __read_attribute(self, node):
    if self.__is_exception(node.value) and node.attr not in self.__assigned:
      self.attributes.append(node)

  def visit_Attribute(self, node):
    self.generic_visit(node)

    # Assigning attributes, like `ex.__notes__ = []`, works in all versions, and they can be used
    # afterwards.
    if not isinstance(node.ctx, ast.Store):
      self.__read_attribute(node)
    elif self.__is_exception(node.value):
      self.__assigned.add(node.attr)

  def visit_Call(self, node):
    if isinstance(node.func, ast.Name) and node.func.id == "isinstance" and \
       len(node.args) == 2 and self.__is_exception(node.args[0]):
      self.types.append(node.args[1])
    self.generic_visit(node)

  # Assigned values are evaluated before their targets.

  def visit_Assign(self, node):
    self.__visit_all([node.value] + node.targets)

  def visit_AugAssign(self, node):
    # The target is read before it's assigned.
    if isinstance(node.target, ast.Attribute):
      self.__read_attribute(node.target)
    self.__visit_all([node.value, node.target])

  def visit_AnnAssign(self, node):
    # Nothing is assigned when there is only an annotation.
    if node.value is not None:
      self.__visit_all([node.value, node.target])

  def visit_NamedExpr(self, node):
    self.__visit_all([node.value, node.target])

  def visit_For(self, node):
    self.__visit_all([node.iter, node.target] + node.body + node.orelse)

  def visit_AsyncFor(self, node):
    self.visit_For(node)

  def visit_ExceptHandler(self, node):
    # A nested handler with the same name refers to another exception, and the name is deleted when
    # it ends. Thus, it's still the first exception if the name is used after it.
    if node.name == self.__name:
      self.visit(node.type)
    else:
      self.generic_visit(node)

  # Nested scopes might have a local variable of the same name. Decorators, default values, base
  # classes, and the first iterable of comprehensions are evaluated outside of the scope, however.

  def __visit_scope(self, node, body):
    if self.__name in bound_names(node):
      self.__is_caught = False
      return

    local_names = set()
    if hasattr(node, "args"):
      args = node.args
      params = getattr(args, "posonlyargs", []) + args.args + args.kwonlyargs
      # `vararg` and `kwarg` are strings before 3.4.
      local_names.update(getattr(arg, "arg", arg) for arg in params + [args.vararg, args.kwarg])
    outer_names = set()
    for n in scope_walk(body):
      local_names.update(bound_names(n))
      if isinstance(n, (ast.Global, ast.Nonlocal)):
        outer_names.update(n.names)

    if self.__name not in local_names - outer_names:
      self.__visit_all(body)

  def visit_FunctionDef(self, node):
    self.__visit_all(node.decorator_list + [node.args, node.returns])
    self.__visit_scope(node, node.body)

  def visit_AsyncFunctionDef(self, node):
    self.visit_FunctionDef(node)

  def visit_Lambda(self, node):
    self.visit(node.args)
    self.__visit_scope(node, [node.body])

  def visit_ClassDef(self, node):
    self.__visit_all(node.decorator_list + node.bases + node.keywords)
    self.__visit_scope(node, node.body)

  def __visit_comprehension(self, node, elements):
    first = node.generators[0]
    self.visit(first.iter)
    targets = scope_walk(gen.target for gen in node.generators)
    if not any(self.__name in bound_names(n) for n in targets):
      self.__visit_all([first.target] + first.ifs + node.generators[1:] + elements)

  def visit_ListComp(self, node):
    self.__visit_comprehension(node, [node.elt])

  def visit_SetComp(self, node):
    self.__visit_comprehension(node, [node.elt])

  def visit_GeneratorExp(self, node):
    self.__visit_comprehension(node, [node.elt])

  def visit_DictComp(self, node):
    self.__visit_comprehension(node, [node.key, node.value])

class UserClasses:
  """Looks up members of the classes defined in a source file."""

  def __init__(self, tree):
    # Member -> names of the types that have it.
    self.__names_with_member = {}

    # Name -> class definitions and assigned values, like `Errors = (MyError, OtherError)`.
    self.__definitions = {}
    for node in ast.walk(tree):
      if isinstance(node, ast.ClassDef):
        self.__definitions.setdefault(node.name, []).append(node)
      elif type(node).__name__ in ("Assign", "AnnAssign"):
        for target in getattr(node, "targets", None) or [node.target]:
          if isinstance(target, ast.Name):
            self.__definitions.setdefault(target.id, []).append(node.value)

  @staticmethod
  def __class_members(node):
    members = set()
    for n in scope_walk(node.body):
      members.update(bound_names(n))

      # Include instance attributes, like `self.x = ..`.
      if type(n).__name__ in FUNCTION_NODES:
        params = getattr(n.args, "posonlyargs", []) + n.args.args
        for attr in ast.walk(n):
          if isinstance(attr, ast.Attribute) and isinstance(attr.ctx, ast.Store) and \
             isinstance(attr.value, ast.Name) and params and attr.value.id == params[0].arg:
            members.add(attr.attr)
    return members

  def __is_any_of(self, node, names):
    """Whether or not the type, all types of a tuple, or any base of a class is one of the names."""
    if isinstance(node, ast.Name):
      return node.id in names
    if isinstance(node, ast.Attribute):
      return node.attr in names
    if isinstance(node, ast.Subscript):
      return self.__is_any_of(node.value, names)
    if isinstance(node, ast.Tuple):
      return len(node.elts) > 0 and all(self.__is_any_of(elt, names) for elt in node.elts)
    if isinstance(node, ast.ClassDef):
      return any(self.__is_any_of(base, names) for base in node.bases)
    return False

  def has_member(self, node, member):
    """Whether or not the type, or all types of a tuple, are classes defined in the source file that
have the member themselves or inherit it from others that do."""
    if member not in self.__names_with_member:
      names = {name for name, definitions in self.__definitions.items()
               if any(isinstance(d, ast.ClassDef) and member in self.__class_members(d)
                      for d in definitions)}

      # Add subclasses and aliases until there are no more.
      count = 0
      while count != len(names):
        count = len(names)
        names.update([name for name, definitions in self.__definitions.items()
                      if any(self.__is_any_of(d, names) for d in definitions)])
      self.__names_with_member[member] = names
    return self.__is_any_of(node, self.__names_with_member[member])

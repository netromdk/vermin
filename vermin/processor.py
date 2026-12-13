import multiprocessing as mp

from .printing import nprint
from .utility import combine_versions, InvalidVersionException
from .parser import Parser
from .source_visitor import SourceVisitor
from .backports import Backports

class ProcessResult:
  def __init__(self, path):
    self.path = path        # Path of processed file.
    self.node = None        # AST root node.
    self.mins = None        # Minimum versions detected.
    self.text = ""          # Output or exception text.
    self.novermin = set()   # novermin/novm lines.
    self.bps = set()        # Potential backport modules used.
    self.violation = False  # Whether a violation was detected.

    # Potential generic/literal annotations used.
    self.maybe_annotations = False

  def __repr__(self):
    return """{} at 0x{:x}
path={}
node={}
mins={}
text={}
novermin={}
bps={}
maybe_annotations={}""".format(self.__class__.__name__, id(self), self.path, self.node, self.mins,
                               self.text, self.novermin, self.bps, self.maybe_annotations)

class Processor:
  def process(self, paths, config, processes=mp.cpu_count()):
    assert config is not None
    unique_versions = set()
    all_backports = set()
    used_novermin = False
    maybe_annotations = False
    mins = [(0, 0), (0, 0)]
    incomp = False
    pool = None

    try:
      # pylint: disable=consider-using-with
      pool = mp.Pool(processes=processes) if processes > 1 else None

      def print_incomp(path, text):
        if not config.ignore_incomp():
          if len(text) > 0:
            text = "\n  " + text
          nprint("File with incompatible versions: {}{}".format(path, text), config)

      # Automatically don't use concurrency when only one process is specified to be used.
      def act():
        if processes == 1:
          return [self.process_individual((path, config)) for path in paths]  # pragma: no cover

        # Python 3.3 and 3.4 cannot pickle the `self.process_individual` ref, which is why the
        # module-level wrapper is used instead.
        return pool.imap(_process_individual, ((path, config) for path in paths))

      for proc_res in act():
        # Ignore paths that didn't contain python code.
        if proc_res is None:
          continue

        if proc_res.mins is None:
          incomp = True
          print_incomp(proc_res.path, proc_res.text)
          continue

        all_backports = all_backports | proc_res.bps

        for ver in proc_res.mins:
          if ver is not None and ver > (0, 0):
            unique_versions.add(ver)

        used_novermin |= (len(proc_res.novermin) > 0)
        maybe_annotations |= proc_res.maybe_annotations

        # For violations mode, only show file names and findings if there are any - no empty ones
        # that do not violate the input targets. This is especially important when scanning many
        # files since it can be hard to spot violations. Otherwise, show as normal.
        if not config.only_show_violations() or len(proc_res.text) > 0:
          config.format().output_result(proc_res)

        try:
          mins = combine_versions(mins, proc_res.mins, config)
        except InvalidVersionException:
          incomp = True
          print_incomp(proc_res.path, proc_res.text)

    except RuntimeError as ex:
      # Match the specific multiprocessing bootstrap RuntimeError ("An attempt has been made to
      # start a new process before the current process has finished its bootstrapping phase."). Any
      # other RuntimeError is a real bug and must propagate.
      if "before the current process has finished its bootstrapping phase" not in str(ex):
        raise
      nprint("""RuntimeError: If running `Processor.process()` outside of
`if __name__ == \"__main__\":` it, or the code calling it, must be done within it instead.""",
             config)
    finally:
      if pool:
        pool.close()
        pool.join()

    unique_versions = list(unique_versions)
    unique_versions.sort()
    return (mins, incomp, unique_versions, all_backports, used_novermin, maybe_annotations)

  @staticmethod
  def process_individual(args):
    (path, config) = args
    res = ProcessResult(path)

    source = None
    err_msg = None
    try:
      with open(path, mode="rb") as fp:
        source = fp.read()
        parser = Parser(source, path)
        (res.node, res.mins, res.novermin, err_msg) = parser.detect(config)
    except KeyboardInterrupt:  # pragma: no cover
      return res

    # When input isn't python code, ignore it.
    except ValueError:
      # source code string cannot contain null bytes
      return None
    except TypeError:  # pragma: no cover
      # compile() expected string without null bytes
      return None

    except Exception as ex:  # pragma: no cover
      res.mins = [(0, 0), (0, 0)]
      res.violation = True
      res.text = config.format()\
        .format_output_line("{}, {}".format(type(ex), ex), path=path, violation=True)

    visitor = SourceVisitor(config, path, source)
    visitor.set_no_lines(res.novermin)
    if err_msg is not None:
      visitor.add_error_message(err_msg)

    # node is None if there was a syntax error; we don't process the AST, but we keep all other
    # logic so that it logs the syntax exception in the appropriate format
    if res.node is not None:
      try:
        visitor.tour(res.node)
      except KeyboardInterrupt:  # pragma: no cover
        return res

    try:
      if res.node is not None:
        res.mins = visitor.minimum_versions()
        for m in visitor.modules():
          if Backports.is_backport(m):
            res.bps.add(m)
        res.maybe_annotations = visitor.maybe_annotations()
      res.violation = visitor.found_violation()
      res.text = visitor.output_text()
    except InvalidVersionException as ex:
      res.mins = None
      res.violation = True
      res.text = config.format().format_output_line(str(ex), path=path, violation=True)

    return res

def _process_individual(args):
  return Processor.process_individual(args)

"""Typst packages that converting a document always needs are shipped, so that
compiling does not depend on the network.

Converting any document with math adds an import of mitex, and a Mermaid fence
one of mmdr. Compiling then fetches the package on first use, and typst.compile
has no timeout: an offline user waited for ever with no error, and a CI runner
whose network did not answer held the job until it was killed. Both packages now
ship inside the wheel and are given to Typst as package_path.

Typst looks in package_path first and only downloads what is not there, so a
document that uses some other package still works as before. The proof that
nothing was downloaded is that the cache stays empty.

Two of the tests below need a package that is not shipped, so they are the only
ones that must reach the network. They run in a child process with a deadline and
skip when it expires, because a compile that waits on a dead network would hold
the whole suite: that is the very failure this module exists to prevent.
"""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from typeset_mcp.engine import SHIPPED_PACKAGES, compile_pdf, shipped_package_path
from typeset_mcp.errors import TypesetError
from typeset_mcp.mdconvert import SHIPPED_MITEX_VERSION, markdown_to_typst

REPO = Path(__file__).resolve().parents[1]
NL = chr(10)
FENCE = chr(96) * 3
DEADLINE = 90

MATH = "$x^2 + y^2 = z^2$ and $\\mathcal{L}_{\\mathrm{recon}}$"
DIAGRAM = FENCE + "mermaid" + NL + "graph LR; A --> B" + NL + FENCE


def _end_tree(process):
    """End a child and anything it started, on either platform."""
    if sys.platform == "win32":
        # taskkill /T walks the tree by parent id, which kill() alone does not.
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        import os
        import signal
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


class ShippedPackagesTest(unittest.TestCase):
    def setUp(self):
        (REPO / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=REPO / ".tmp")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def _run(self, body):
        """Run Python in a child process; None when it did not finish in time.

        The output goes to a file, not a pipe. With a pipe, a grandchild that
        inherits it keeps it open after the deadline has killed the child, and
        subprocess then waits for the pipe to close instead of returning: a 90s
        bound was measured to hang for over three minutes that way, and the macOS
        job was cancelled at 903s twice. A file has nothing to hold open, and the
        child leads its own process group so the whole tree is ended at once.
        """
        child = NL.join([
            "import sys",
            "sys.path.insert(0, %r)" % str(REPO / "src"),
            "from pathlib import Path",
            "import typeset_mcp.engine as engine",
        ] + body)
        log = self.dir / "child.log"
        group = {} if sys.platform == "win32" else {"start_new_session": True}
        with open(log, "wb") as sink:
            process = subprocess.Popen(
                [sys.executable, "-X", "utf8", "-W", "ignore", "-c", child],
                stdout=sink, stderr=subprocess.STDOUT, **group,
            )
            try:
                code = process.wait(timeout=DEADLINE)
            except subprocess.TimeoutExpired:
                _end_tree(process)
                return None
        output = log.read_text(encoding="utf-8", errors="replace")
        self.assertEqual(0, code, output[-400:])
        return output

    def test_both_packages_ship_with_their_licences(self):
        for spec in ["mitex/0.2.8", "mmdr/0.2.1"]:
            folder = SHIPPED_PACKAGES / "preview" / spec
            with self.subTest(package=spec):
                self.assertTrue((folder / "typst.toml").is_file(), "the package itself")
                self.assertTrue((folder / "LICENSE").is_file(), "its licence must ship with it")
        self.assertEqual(str(SHIPPED_PACKAGES), shipped_package_path())

    def test_math_and_mermaid_compile_without_downloading(self):
        for name, markdown, package in [("math", MATH, "mitex"), ("diagram", DIAGRAM, "mmdr")]:
            with self.subTest(document=name):
                self.assertIn("@preview/" + package, markdown_to_typst(markdown, {}))
                source = self.dir / (name + ".typ")
                source.write_text(markdown_to_typst("# T" + NL + NL + markdown, {}), encoding="utf-8")
                cache = self.dir / ("cold-" + name)
                cache.mkdir()
                done = self._run([
                    "engine.compile_pdf(Path(%r), Path(%r), root=Path(%r), package_cache_path=Path(%r))"
                    % (str(source), str(self.dir / (name + ".pdf")), str(self.dir), str(cache)),
                ])
                self.assertIsNotNone(done, "a shipped package must not need the network")
                self.assertEqual([], sorted(p.relative_to(cache).as_posix()
                                            for p in cache.rglob("*") if p.is_file()),
                                 "something was downloaded")
                self.assertTrue((self.dir / (name + ".pdf")).is_file())

    def test_partial_derivatives_compile_without_downloading(self):
        # mitex 0.2.6 converted \partial to diff and \langle to angle.l,
        # but Typst 0.15 names them partial and chevron.l. The shipped 0.2.8
        # package fixes both mappings; this test keeps that compatibility.
        markdown = (r"$\frac{\partial E}{\partial w_2}$ and $\frac{\partial^2 f}{\partial x^2}$"
                    + r" and $K(x,y)=\langle\phi(x),\phi(y)\rangle$")
        source = self.dir / "partial.typ"
        source.write_text(markdown_to_typst("# T" + NL + NL + markdown, {}), encoding="utf-8")
        cache = self.dir / "cold-partial"
        cache.mkdir()
        done = self._run([
            "engine.compile_pdf(Path(%r), Path(%r), root=Path(%r), package_cache_path=Path(%r))"
            % (str(source), str(self.dir / "partial.pdf"), str(self.dir), str(cache)),
        ])
        self.assertIsNotNone(done, "a shipped package must not need the network")
        self.assertEqual([], sorted(p.relative_to(cache).as_posix()
                                    for p in cache.rglob("*") if p.is_file()),
                         "something was downloaded")
        self.assertTrue((self.dir / "partial.pdf").is_file())

    # Typst 0.15 renamed symbols that the shipped mitex still emits. Compiling
    # every symbol command is what found these; a document only meets them one
    # at a time, so each stayed hidden until some paper happened to use it.
    #
    # dashleftarrow and dashrightarrow: the converter emits arrow.l.dash and
    # arrow.r.dash, renamed to arrow.l.dashed / arrow.r.dashed in Typst 0.15.
    # Unlike \partial, these cannot be repaired in the package's scope: the
    # emitted identifier contains dots, so eval reads it as a field access on the
    # built-in `arrow` symbol rather than as a scope variable. Fixing them needs
    # the spec passed to the WASM converter, which mitex does not yet do.
    KNOWN_UNRESOLVED_SYMBOLS = frozenset({"dashleftarrow", "dashrightarrow"})

    def _symbol_commands(self):
        spec = (SHIPPED_PACKAGES / "preview" / ("mitex/" + SHIPPED_MITEX_VERSION)
                / "specs" / "latex" / "standard.typ").read_text(encoding="utf-8")
        # define-sym(...) and the scope-binding form used for Typst 0.15 renames.
        return re.findall(r"(?m)^\s+([A-Za-z][A-Za-z0-9]*):\s*(?:define-sym\(|\(\s*$)", spec)

    def _compiles(self, names):
        header = '#import "@preview/mitex:' + SHIPPED_MITEX_VERSION + '": *' + NL
        body = NL.join('#mi("' + chr(92) * 2 + name + '")' for name in names)
        source = self.dir / "symbols.typ"
        source.write_text(header + body, encoding="utf-8")
        try:
            compile_pdf(source, self.dir / "symbols.pdf", root=self.dir)
            return True
        except TypesetError:
            return False

    def _failing_symbols(self, names):
        """Bisect a batch that fails to compile down to individual commands.

        One file holding every symbol compiles in about half a second, and a batch
        that fails is halved until single commands remain, so a clean spec costs
        a few compiles rather than one per symbol.
        """
        if self._compiles(names):
            return []
        if len(names) == 1:
            return list(names)
        middle = len(names) // 2
        return self._failing_symbols(names[:middle]) + self._failing_symbols(names[middle:])

    def test_every_shipped_symbol_compiles_on_this_typst(self):
        names = self._symbol_commands()
        self.assertGreater(len(names), 500, "the symbol list was not read from the spec")
        broken = self._failing_symbols(names)
        self.assertEqual([], [n for n in broken if n not in self.KNOWN_UNRESOLVED_SYMBOLS],
                         "symbol commands that do not compile on this Typst; "
                         "Typst renamed a symbol the shipped mitex still emits")
        self.assertEqual(sorted(self.KNOWN_UNRESOLVED_SYMBOLS), sorted(broken),
                         "a known-unresolved symbol now compiles; remove it from the list")

    def test_a_package_that_is_not_shipped_still_downloads(self):
        # cmarker renders Markdown: small, and it compiles on Typst 0.15. The
        # package only has to be real and absent from the wheel.
        source = self.dir / "other.typ"
        source.write_text(
            '#import "@preview/cmarker:0.1.7": *' + NL + '#render("*hi*")' + NL,
            encoding="utf-8",
        )
        cache = self.dir / "cold-other"
        cache.mkdir()
        done = self._run([
            "engine.compile_pdf(Path(%r), Path(%r), root=Path(%r), package_cache_path=Path(%r))"
            % (str(source), str(self.dir / "other.pdf"), str(self.dir), str(cache)),
        ])
        if done is None:
            self.skipTest("no network to fetch a package that is not shipped")
        self.assertTrue(any("cmarker" in name for name in
                            (p.relative_to(cache).as_posix() for p in cache.rglob("*") if p.is_file())))

    def test_without_shipped_packages_it_falls_back_to_the_cache(self):
        source = self.dir / "fallback.typ"
        source.write_text(markdown_to_typst(MATH, {}), encoding="utf-8")
        cache = self.dir / "cold-fallback"
        cache.mkdir()
        done = self._run([
            "engine.SHIPPED_PACKAGES = Path(%r)" % str(self.dir / "not-installed"),
            "engine.compile_pdf(Path(%r), Path(%r), root=Path(%r), package_cache_path=Path(%r))"
            % (str(source), str(self.dir / "fallback.pdf"), str(self.dir), str(cache)),
        ])
        if done is None:
            self.skipTest("no network to fetch the package when none is shipped")
        self.assertGreater(len([p for p in cache.rglob("*") if p.is_file()]), 0,
                           "nothing was downloaded")


if __name__ == "__main__":
    unittest.main()

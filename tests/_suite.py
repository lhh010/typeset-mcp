"""Run the test suite so that a real hang leaves evidence behind.

A job that is cancelled while it runs keeps neither its log nor its step list,
so a stuck test would show nothing. This runner makes the run describe itself,
so that the next genuine hang is found from evidence instead of guessed at.

It is not for the macOS jobs cancelled at about 900s. Those never start: no
step has run and the annotation says the job was not acquired by a runner,
because GitHub is short of macOS runners. Every job that did get a runner has
finished within 100 seconds.

Two records survive a cancelled job:

  * the step summary, which GitHub stores separately from the log, receives
    each test as it starts and its result when it completes. A test named as
    running with no result after it was the one in progress.
  * a file in the workspace, which the next step uploads.

After five minutes faulthandler also prints every thread's stack, which shows
what the stuck test was waiting on. Nothing here changes which tests run or
what counts as a failure.
"""

import faulthandler
import os
import sys
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROGRESS = REPO / ".tmp" / "suite-progress.txt"
STACK_AT = 300  # seconds; the step itself is cancelled at 480


def _summary():
    """The step summary file, when GitHub provides one."""
    return os.environ.get("GITHUB_STEP_SUMMARY")


def _record(status, test_id, started):
    """Write one line to the progress file and to the step summary."""
    line = "%7.1fs  %-8s %s" % (time.time() - started, status, test_id)
    for target in (PROGRESS, _summary()):
        if target is not None:
            with open(target, "a", encoding="utf-8") as handle:
                handle.write(line + chr(10))


class _RecordingResult(unittest.TextTestResult):
    """The usual result, plus a durable note for each finished test."""

    def __init__(self, *args, **kwargs):
        self.started = time.time()
        super().__init__(*args, **kwargs)

    def startTest(self, test):
        super().startTest(test)
        _record("running", test.id(), self.started)

    def addSuccess(self, test):
        super().addSuccess(test)
        _record("ok", test.id(), self.started)

    def addError(self, test, err):
        super().addError(test, err)
        _record("ERROR", test.id(), self.started)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        _record("FAIL", test.id(), self.started)

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        _record("skipped", test.id(), self.started)


def main():
    PROGRESS.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS.write_text("", encoding="utf-8")
    summary = _summary()
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("## Tests" + chr(10) + chr(10))
            handle.write("Each test is listed when it starts and again with its result. ")
            handle.write("A test last named as running was the one in progress." + chr(10))
            handle.write(chr(10) + "```" + chr(10))
    faulthandler.dump_traceback_later(STACK_AT, repeat=True, file=sys.stderr)
    suite = unittest.defaultTestLoader.discover(str(REPO / "tests"))
    result = unittest.TextTestRunner(verbosity=2, resultclass=_RecordingResult).run(suite)
    faulthandler.cancel_dump_traceback_later()
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("```" + chr(10))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

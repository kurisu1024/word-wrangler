"""What the runner and the graders share: their files, their list of calls, and how they end."""
import contextlib
import json
import math
import os
import signal
import tempfile
import threading

import setup_folder
from setup_folder import REPO, Refused

EVALS = REPO / "skills" / "word-wrangler" / "evals"
# What the manifests of the three setups have the same values for.
SHARED = ("cli_version", "model", "effort", "evals_sha256", "plugin_commit", "plugin_changes")


class Stopped(Exception):
    """The run can't go on. What it has so far stays."""


def check_out(out, folder):
    """Refuse an out folder that can't take a result, before any call is paid for."""
    parts = []
    try:
        folder.mkdir(parents=True, exist_ok=True)
        handle, part = tempfile.mkstemp(dir=str(out), prefix=".part-")
        os.close(handle)
        parts = [part, str(folder / os.path.basename(part))]
        os.link(parts[0], parts[1])
    except OSError as error:
        raise Refused("results can't be saved in %s: %s" % (out, error))
    finally:
        for path in parts:
            with contextlib.suppress(OSError):
                os.unlink(path)


def save(path, result, folder=None):
    """Write a result file in one step, by way of the folder. Raises FileExistsError if it's already there."""
    handle, part = tempfile.mkstemp(dir=str(folder or path.parent.parent), prefix=".part-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(result, out, indent=2, ensure_ascii=False)
            out.write("\n")
        os.link(part, str(path))
    finally:
        os.unlink(part)


def read_result(path):
    result = setup_folder.read_object(path)
    if "status" not in result:
        raise Refused("%s isn't a whole result, so delete it or put it back" % path)
    return result


class Calls:
    """The list of calls: one line for each, so that a call with no result file still counts."""

    def __init__(self, path, folder, max_cost):
        self.path, self.max_cost, self.total = path, max_cost, 0.0
        if not path.exists() and any(folder.rglob("*.json")):
            raise Refused("%s has results, and their list of calls %s is gone, so use a new --out folder" % (folder, path))
        if path.exists():
            try:
                for line in path.read_text(encoding="utf-8").splitlines():
                    self.total += json.loads(line)["cost_usd"] or 0
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise Refused("%s can't be read: %s" % (path, error))

    def check_cost(self):
        if self.total > self.max_cost:
            raise Stopped("the calls cost %.2f dollars so far, and the limit is %g. To go on, give a larger --max-cost."
                          % (self.total, self.max_cost))

    def add(self, what, answer, status):
        """Add a line. what says which call it is."""
        line = dict(what, status=status)
        line.update((k, answer[k]) for k in ("why", "exit", "api_error_status", "session_id", "cost_usd"))
        with open(str(self.path), "a", encoding="utf-8") as out:
            out.write(json.dumps(line) + "\n")
        self.total += answer["cost_usd"] or 0


def describe(answer):
    text = answer["error"] or answer["reply"] or answer["stderr"] or answer["stdout"] or "no output"
    return "%s (%s)" % (", ".join(answer["why"]), str(text).strip()[:200])


@contextlib.contextmanager
def ending_cleanly():
    """Treat a request to end the run like an interruption, so that claude and the folders don't stay."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def interrupt(number, frame):
        raise KeyboardInterrupt

    before = {}
    for number in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(number) != signal.SIG_IGN:
            before[number] = signal.signal(number, interrupt)
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def dollars(text):
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise ValueError(text)
    return value

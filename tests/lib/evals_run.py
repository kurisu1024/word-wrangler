"""Check scripts/evals/run with a fake in place of the function that starts claude.

Prints a FAIL line for each check that fails, and exits 1 if any did. Only git, and
the small programs that the checks of start_claude name, are ever started.
"""
import contextlib
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts" / "evals"))
MODEL = "claude-opus-5-5"
bad, cases = [], []


def ok(name, good):
    if not good:
        bad.append(name)
        print("FAIL " + name)


def case(function):
    cases.append(function)
    return function


def load():
    loader = importlib.machinery.SourceFileLoader("evals_run", str(ROOT / "scripts/evals/run"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("evals_run", loader))
    loader.exec_module(module)
    return module


def never(*args, **kwargs):
    raise AssertionError("a test tried to call claude")


real_popen = subprocess.Popen


def only_safe(command, *args, **kwargs):
    if command[0] not in ("git", "sh", "cat"):
        raise AssertionError("a test tried to start %s" % command[0])
    return real_popen(command, *args, **kwargs)


def answer(result="A reply of six whole words.", code=0, stderr="", **more):
    out = {"type": "result", "subtype": "success", "is_error": False, "result": result, "num_turns": 2,
           "modelUsage": {MODEL: {}}, "total_cost_usd": 0.5, "duration_ms": 1200, "usage": {"output_tokens": 9},
           "permission_denials": [], "api_error_status": None}
    out.update(more)
    return code, json.dumps(out), stderr


def option(command, name):
    return command[command.index(name) + 1] if name in command else None


class Claude:
    """The fake. It records each call, and looks in the working folder."""

    def __init__(self, reply=lambda n, call: answer()):
        self.calls, self.reply = [], reply

    def __call__(self, command, env, cwd, text):
        seen = sorted(str(p.relative_to(cwd)) for p in pathlib.Path(cwd).rglob("*") if p.is_file())
        call = {"command": list(command), "env": dict(env), "cwd": cwd, "text": text, "files": seen}
        self.calls.append(call)
        code, stdout, stderr = self.reply(len(self.calls), call)
        with contextlib.suppress(ValueError):
            out = json.loads(stdout)
            if isinstance(out, dict):
                out.setdefault("session_id", option(command, "--session-id") or option(command, "--resume") or "s-1")
                stdout = json.dumps(out)
        return code, stdout, stderr


def at(number, reply):
    """A fake that gives this reply at one call, or at each call in a list."""
    numbers = number if isinstance(number, (list, range)) else [number]
    return Claude(lambda n, call: reply if n in numbers else answer())


class Case:
    """A new test home and out folder for each case. Both paths have a space."""

    def __init__(self):
        self.base = pathlib.Path(tempfile.mkdtemp(dir=BASE))
        self.out, self.home = self.base / "the out", self.base / "test home"
        self.rules, self.hook = self.base / "my rules.md", self.base / "my-hook.sh"
        self.rules.write_text("some rules\n")
        self.hook.write_text("#!/bin/sh\ncat\n")
        self.version = "2.1.332 (Claude Code)"
        self.env = {"WORD_WRANGLER_TEST_HOME": str(self.home), "PLAIN_OUTPUT_RULES": str(self.rules),
                    "PLAIN_OUTPUT_HOOK": str(self.hook), "PATH": "/usr/bin:/bin", "HOME": str(self.base),
                    "USER": "someone", "TMPDIR": tempfile.gettempdir(), "LANG": "C", "LC_ALL": "en_US.UTF-8",
                    "LC_CTYPE": "UTF-8", "SHELL": "/bin/sh", "TERM": "dumb"}
        self.leaks = {name: "x" for name in (
            "CLAUDECODE", "CLAUDE_CODE_SIMPLE", "CLAUDE_EFFORT", "CLAUDE_X", "CLAUDE_CODE_ENABLE_TELEMETRY",
            "OTEL_LOG_RAW_API_BODIES", "OTEL_LOGS_EXPORTER", "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY",
            "ANTHROPIC_MODEL", "ANTHROPIC_CUSTOM_HEADERS", "MAX_THINKING_TOKENS", "MCP_TIMEOUT", "HTTPS_PROXY",
            "API_TIMEOUT_MS", "NODE_OPTIONS", "DISABLE_MICROCOMPACT", "SOMETHING_NEW")}

    def folder(self, setup):
        return self.home / setup

    def run(self, setup, claude, *more):
        out, err = io.StringIO(), io.StringIO()
        before = dict(os.environ)
        os.environ.clear()
        os.environ.update(self.env)
        os.environ.update(self.leaks)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = runner.main(["--setup", setup, "--out", str(self.out)] + list(more), claude,
                                     lambda env: self.version)
        finally:
            os.environ.clear()
            os.environ.update(before)
        self.text = out.getvalue() + err.getvalue()
        return status

    def saved(self, setup, name):
        return json.loads((self.out / setup / (name + ".json")).read_text())

    def names(self, setup):
        folder = self.out / setup
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []

    def failed(self, setup):
        return [n for n in self.names(setup) if self.saved(setup, n[:-5])["status"] == "failed"]

    def settings(self, setup):
        return json.loads((self.folder(setup) / "settings.json").read_text())

    def log(self, setup):
        return [json.loads(line) for line in (self.out / (setup + "-calls.jsonl")).read_text().splitlines()]


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def wanted_env(one, setup, *names):
    """The whole environment of a call: the allowed variables, and what the runner sets."""
    env = {k: one.env[k] for k in ("PATH", "HOME", "USER", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "SHELL", "TERM")}
    env.update({k: one.leaks[k] for k in names})
    env.update(CLAUDE_CONFIG_DIR=str(one.folder(setup)), CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", DISABLE_AUTOUPDATER="1")
    return env


def wanted_commands(setup, session):
    """Each prompt's command, from the requirements and not from the runner, as [(text, command)]."""
    shared = ["claude", "-p", "--model", MODEL, "--effort", "high", "--permission-mode", "default",
              "--setting-sources", "user", "--strict-mcp-config", "--output-format", "json", "--tools"]
    plugin = ["--plugin-dir", str(ROOT)] if setup == "B" else []
    found = []
    for prompt in DATA["prompts"]:
        tools = [prompt["tools"]] + (["--allowedTools", "Skill"] if prompt["tools"] == "Skill" else [])
        found += [(prompt["prompt"], shared + tools + plugin)] * 2
    for n, text in enumerate(DATA["long"]["messages"]):
        found.append((text, shared + ["Read,Glob,Grep"] + plugin + ["--resume" if n else "--session-id", session]))
    return found


def prompt_of(call):
    return next((p for p in DATA["prompts"] if p["prompt"] == call["text"]), None)


# --- starting a program ------------------------------------------------------

@case
def starting():
    calls, here = runner.claude_call, {"PATH": "/usr/bin:/bin", "ONLY": "this one"}
    folder = os.path.realpath(BASE)
    ok("a prompt goes to stdin, and the output comes back",
       calls.start_claude(["cat"], here, "/", "é") == (0, "é", ""))
    ok("the exit status and stderr come back",
       calls.start_claude(["sh", "-c", "echo no >&2; exit 4"], here, "/", "") == (4, "", "no\n"))
    ok("the program starts in the given folder", calls.start_claude(["sh", "-c", "pwd -P"], here, folder, "")[1] == folder + "\n")
    os.environ["LEAKED"] = "x"
    seen = calls.start_claude(["sh", "-c", "echo \"$ONLY/$LEAKED\""], here, "/", "")[1]
    del os.environ["LEAKED"]
    ok("the program gets the given environment, and no other", seen == "this one/\n")
    limit, calls.TIME_LIMIT = calls.TIME_LIMIT, 0.4
    began = time.time()
    code, out, err = calls.start_claude(["sh", "-c", "sleep 30 & echo $!; wait"], here, "/", "")
    calls.TIME_LIMIT = limit
    ok("a time limit ends a run, with no exit status", code is None and time.time() - began < 10 and "no reply" in err)
    ok("the output before a time limit is kept", out.strip().isdigit())
    time.sleep(0.1)
    ok("a time limit also ends what the program started", not alive(out))

    def interrupt(*args):
        raise KeyboardInterrupt

    before = signal.signal(signal.SIGALRM, interrupt)
    pid_file = pathlib.Path(BASE) / "pid"
    signal.setitimer(signal.ITIMER_REAL, 0.4)
    began = time.time()
    try:
        calls.start_claude(["sh", "-c", "sleep 30 & echo $! > \"$0\"; wait", str(pid_file)], here, "/", "")
        stopped = False
    except KeyboardInterrupt:
        stopped = True
    signal.signal(signal.SIGALRM, before)
    time.sleep(0.1)
    ok("an interruption ends the program and what it started", stopped and time.time() - began < 10 and not alive(pid_file.read_text()))
    try:
        calls.start_claude([str(pathlib.Path(BASE) / "gone")], here, "/", "")
        found = True
    except Exception:
        found = False
    ok("a program that isn't there is an error", not found)


def alive(text):
    try:
        os.kill(int(text), 0)
    except (OSError, ValueError):
        return False
    return True


# --- what a run sends ---------------------------------------------------------

@case
def commands():
    for setup in "ABC":
        one, claude = Case(), Claude()
        status = one.run(setup, claude)
        ok("%s: a whole run exits 0 and makes 39 calls" % setup, status == 0 and len(claude.calls) == 39)
        session = option(claude.calls[24]["command"], "--session-id") or ""
        ok("%s: the long session has a session ID" % setup, re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", session))
        expected = wanted_commands(setup, session)
        ok("%s: each prompt and message is sent, in order" % setup, [c["text"] for c in claude.calls] == [t for t, _ in expected])
        for n, (call, (_, command)) in enumerate(zip(claude.calls, expected), 1):
            ok("%s: the command of call %d" % (setup, n), call["command"] == command)
        ok("%s: the environment of each call" % setup, all(c["env"] == wanted_env(one, setup) for c in claude.calls))
        (one.out / setup / "long.json").unlink()
        one.run(setup, never, "--dry-run")
        printed = [line for line in one.text.splitlines() if "claude -p" in line]
        new = option(shlex.split(printed[0].split("  #")[0]), "--session-id")
        wanted = [" ".join(shlex.quote(w) for w in c) for _, c in wanted_commands(setup, new)[24:]]
        ok("%s: --dry-run prints the same commands" % setup, new != session and len(printed) == 15
           and all(line.split("  #")[0].endswith(" " + w) for line, w in zip(printed, wanted)))
        ok("%s: --dry-run prints the variables that are set" % setup, all(
            line.startswith("CLAUDE_CONFIG_DIR=%s CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 DISABLE_AUTOUPDATER=1 claude"
                            % shlex.quote(str(one.folder(setup)))) for line in printed))
    one, claude = Case(), Claude()
    one.run("C", claude, "--trace")
    ok("--trace passes on the telemetry variables, and no other", all(c["env"] == wanted_env(
        one, "C", "CLAUDE_CODE_ENABLE_TELEMETRY", "OTEL_LOG_RAW_API_BODIES", "OTEL_LOGS_EXPORTER") for c in claude.calls))
    one, claude = Case(), Claude()
    for name in ("LANG", "LC_ALL", "TERM"):
        del one.env[name]
    one.run("C", claude)
    ok("a variable that isn't set isn't passed on", not {"LANG", "LC_ALL", "TERM"} & set(claude.calls[0]["env"]))


@case
def folders():
    one, claude = Case(), Claude()
    one.run("B", claude)
    ok("the working folder is empty, or a copy of the project",
       all(c["files"] == (PROJECT_FILES if (prompt_of(c) or {"tools": "Read"})["tools"].startswith("Read") else [])
           for c in claude.calls))
    short = [c["cwd"] for c in claude.calls if prompt_of(c)]
    last = [c["cwd"] for c in claude.calls if not prompt_of(c)]
    ok("each prompt's run has its own folder", len(set(short)) == 24)
    ok("the long session stays in one folder of its own", len(set(last)) == 1 and last[0] not in short)
    ok("each working folder has a neutral name", all(re.fullmatch(r"work-\w+", os.path.basename(c)) for c in short + last))
    ok("no working folder is in this repo", not any(c.startswith(str(ROOT)) for c in short + last))
    ok("no working folder is left over", not any(os.path.exists(c) for c in short + last))


# --- results ------------------------------------------------------------------

@case
def results():
    one = Case()
    denial = {"tool_name": "Read", "tool_input": {"file_path": "/x/evals.json"}}
    claude = Claude(lambda n, call: answer(permission_denials=[denial]) if n == 4 else answer())
    one.run("B", claude)
    ok("a whole run writes 25 result files and nothing else in the folder", one.names("B") == EXPECTED)
    ok("beside it are the manifest and the list of calls",
       sorted(p.name for p in one.out.iterdir()) == ["B", "B-calls.jsonl", "B-manifest.json"])
    got = one.saved("B", "blocked-2")
    want = {"setup": "B", "prompt": "blocked", "run": 2, "model": MODEL, "reply": "A reply of six whole words.", "words": 6,
            "status": "ok", "why": [], "exit": 0, "error": None, "is_error": False, "models_used": [MODEL],
            "session_id": "s-1", "cost_usd": 0.5, "usage": {"output_tokens": 9}, "duration_ms": 1200,
            "permission_denials": [denial], "api_error_status": None, "turns": 2}
    for key, value in want.items():
        ok("a result has its %s" % key, got.get(key, "nothing") == value)
    saved = one.saved("B", "long")
    ok("the long result has all replies, in order, with their evidence",
       [r["message"] for r in saved["replies"]] == list(range(1, 16))
       and all(r["reply"] and r["cost_usd"] == 0.5 and r["permission_denials"] == [] for r in saved["replies"]))
    ok("the long result's reply is the last one",
       saved["prompt"] == "long" and saved["status"] == "ok" and saved["reply"] == saved["replies"][14]["reply"])
    ok("the long session's replies have its session ID",
       {r["session_id"] for r in saved["replies"]} == {option(claude.calls[24]["command"], "--session-id")})
    ok("the list has each call, with its cost", len(one.log("B")) == 39 and one.log("B")[3]["prompt"] == "blocked"
       and one.log("B")[38]["message"] == 15 and all(c["cost_usd"] == 0.5 and c["status"] == "ok" for c in one.log("B")))
    ok("the cost is printed at the end", "19.50" in one.text)
    ok("a list of events is read for its result",
       runner.claude_call.read_answer(0, json.dumps([{"type": "system"}, json.loads(answer()[1])]), "")["reply"].startswith("A reply"))
    ok("the model's name can have a suffix in brackets",
       runner.claude_call.read_answer(*answer(modelUsage={MODEL + "[1m]": {}, "claude-haiku-4-5": {}}))["status"] == "ok")


@case
def resuming():
    one = Case()
    one.run("B", Claude())
    again = Claude()
    ok("a second run has nothing to do, and exits 0", one.run("B", again) == 0 and not again.calls)
    (one.out / "B" / "steps-1.json").unlink()
    (one.out / "B" / "steps-2.json").write_text('{"status": "ok", "kept": true}')
    again = Claude()
    ok("a run makes only what's missing",
       one.run("B", again) == 0 and len(again.calls) == 1 and prompt_of(again.calls[0])["id"] == "steps")
    ok("an existing result stays as it was", one.saved("B", "steps-2").get("kept") is True)
    target, linked, link = one.out / "B" / "steps-1.json", [], os.link
    before = target.read_text()
    try:
        runner.save(target, {"status": "new"})
        refused = False
    except FileExistsError:
        refused = True
    ok("save refuses to write over a result, and leaves no other file",
       refused and target.read_text() == before and one.names("B") == EXPECTED and len(list(one.out.iterdir())) == 3)

    def watch(part, path):
        linked.append(json.loads(pathlib.Path(part).read_text()))
        link(part, path)

    runner.os.link = watch
    runner.save(one.out / "B" / "extra.json", {"status": "whole"})
    runner.os.link = link
    ok("save writes the whole file before it has its name", linked == [{"status": "whole"}])
    one = Case()

    def stop(n, call):
        if n == 4:
            raise KeyboardInterrupt
        return answer()

    ok("an interrupted run exits 130 and keeps what it has", one.run("C", Claude(stop)) == 130 and len(one.names("C")) == 3)
    ok("the next run finishes it", one.run("C", Claude()) == 0 and len(one.names("C")) == 25)
    one = Case()

    def term(n, call):
        if n == 4:
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(1)
        return answer()

    before = signal.signal(signal.SIGTERM, lambda *a: None)
    status = one.run("C", Claude(term))
    after = signal.signal(signal.SIGTERM, before)
    ok("a request to end the run exits 130 and keeps what it has", status == 130 and len(one.names("C")) == 3)
    ok("the earlier handler is back after the run", after is not signal.SIG_DFL and after.__name__ == "<lambda>")
    one, claude = Case(), Claude()

    def other(n, call):
        if n == 1:
            write(one.out / "C" / "end-report-2.json", '{"status": "ok", "theirs": true}')
        return answer()

    claude.reply = other
    ok("a result that appears during the run isn't paid for again",
       one.run("C", claude) == 0 and len(claude.calls) == 38 and one.saved("C", "end-report-2").get("theirs") is True)
    one, claude = Case(), Claude()

    def same(n, call):
        if n == 1:
            write(one.out / "C" / "end-report-1.json", '{"status": "ok", "theirs": true}')
        return answer()

    claude.reply = same
    ok("a result that appears during its own call is kept", one.run("C", claude) == 2
       and one.saved("C", "end-report-1").get("theirs") is True and "end-report-1.json" in one.text)
    for text in ("", "{oops", "[]", "{}"):
        one, claude = Case(), Claude()
        write(one.out / "C" / "yes-no-1.json", text)
        ok("a result file with %r stops the run before any call" % text,
           one.run("C", claude) == 2 and not claude.calls and "yes-no-1.json" in one.text)


@case
def manifest():
    one = Case()
    one.run("A", Claude())
    got = json.loads((one.out / "A-manifest.json").read_text())

    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], stdout=subprocess.PIPE).stdout.decode().strip()
    for key, value in (("setup", "A"), ("cli_version", "2.1.332 (Claude Code)"), ("plugin_commit", commit),
                       ("evals_sha256", sha(ROOT / "skills/word-wrangler/evals/evals.json")),
                       ("rules_sha256", sha(one.rules)), ("hook_sha256", sha(one.hook))):
        ok("the manifest has the %s" % key, got.get(key) == value)
    ok("the manifest says whether the plugin has changes", "plugin_changes" in got)
    ok("the manifest has no path and no text of the rules", str(one.base) not in json.dumps(got) and "some rules" not in json.dumps(got))
    one.run("B", Claude())
    ok("only A has the hashes of the rules", "rules_sha256" not in json.loads((one.out / "B-manifest.json").read_text()))

    def resumed(name, change, setup="A"):
        (one.out / setup / "steps-1.json").unlink()
        copies = {p: p.read_text() for p in (one.rules, one.hook, one.out / (setup + "-manifest.json"))}
        settings, version, claude = one.settings(setup), one.version, Claude()
        change()
        status = one.run(setup, claude)
        ok("a resume stops: " + name, status == 2 and not claude.calls and "manifest" in one.text
           and one.settings(setup) == settings and "steps-1.json" not in one.names(setup))
        for path, text in copies.items():
            path.write_text(text)
        one.version = version
        ok("a resume goes on after that: " + name, one.run(setup, Claude()) == 0)

    def edit(**values):
        path = one.out / "A-manifest.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), **values)))

    resumed("other rules", lambda: one.rules.write_text("other rules\n"))
    resumed("another hook", lambda: one.hook.write_text("#!/bin/sh\nexit 0\n"))
    resumed("another CLI version", lambda: setattr(one, "version", "2.1.333 (Claude Code)"))
    resumed("another commit", lambda: edit(plugin_commit="0" * 40))
    resumed("other changes", lambda: edit(plugin_changes="0" * 64))
    resumed("other prompts", lambda: edit(evals_sha256="0" * 64))
    resumed("a manifest that can't be read", lambda: (one.out / "A-manifest.json").write_text("{oops"))
    ok("B and C resume with other rules", (one.rules.write_text("x"), (one.out / "B" / "steps-1.json").unlink(),
                                          one.run("B", Claude()))[2] == 0)
    one, claude = Case(), Claude()
    write(one.out / "C" / "steps-1.json", '{"status": "ok"}')
    write(one.out / "C-calls.jsonl", "")
    ok("results with no manifest stop the run", one.run("C", claude) == 2 and not claude.calls and "manifest" in one.text)

    repo = pathlib.Path(BASE) / "some repo"
    repo.mkdir()

    def git(*words):
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=x", "-c", "user.email=x"] + list(words),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

    git("init", "-q")
    (repo / "a").write_text("1\n")
    git("add", "a")
    git("commit", "-qm", "a")
    states = [runner.plugin_state(repo)]
    for name, text in (("a", "2\n"), ("a", "3\n"), ("b", "1\n"), ("b", "2\n")):
        (repo / name).write_text(text)
        states.append(runner.plugin_state(repo))
    ok("a clean plugin has no changes", states[0]["plugin_changes"] is None and len(states[0]["plugin_commit"]) == 40)
    ok("each change to a file, and a new file, is another state", len({s["plugin_changes"] for s in states}) == 5)
    git("add", ".")
    git("commit", "-qm", "b")
    ok("a commit is another state", runner.plugin_state(repo)["plugin_commit"] != states[0]["plugin_commit"])


# --- failures -----------------------------------------------------------------

@case
def failures():
    for name, reply in (
            ("a non-zero exit", answer(code=1)), ("an empty result", answer(result="  \n")),
            ("is_error", answer(is_error=True, error="the error text")), ("output that isn't JSON", (0, "oops", "")),
            ("no result", (0, '{"type": "result", "is_error": false}', "")), ("JSON that isn't an object", (0, "3", "")),
            ("a result that isn't text", answer(result=None)), ("a time limit", (None, "half", "no reply in time")),
            ("a reply from another model", answer(modelUsage={"claude-haiku-4-5": {}})),
            ("a reply from no named model", answer(modelUsage={})),
            ("a model with a longer name", answer(modelUsage={MODEL + "-mini": {}})),
            ("another API error", answer(is_error=True, api_error_status=500))):
        one, claude = Case(), at(3, reply)
        status = one.run("C", claude)
        failed = one.failed("C")
        ok("%s is a failed run, saved, with no second try" % name,
           status == 1 and failed == ["blocked-1.json"] and len(claude.calls) == 39 and "1 failed" in one.text)
        ok("%s: the result says why" % name, failed and one.saved("C", "blocked-1")["why"])
        again = Claude()
        ok("%s: the next run doesn't try it again, and still exits 1" % name,
           one.run("C", again) == 1 and not again.calls and "1 failed" in one.text and "blocked-1.json" in one.text)
    one = Case()
    one.run("C", at(1, answer(code=7, stderr="oh no", error="the error text", is_error=True)))
    got = one.saved("C", "end-report-1")
    ok("a failed run has the error, the exit status, and stderr",
       got["error"] == "the error text" and got["exit"] == 7 and got["is_error"] is True and got["stderr"] == "oh no")
    one = Case()
    one.run("C", at(3, (None, "half an answer", "no reply in time")))
    ok("output that can't be read is kept", one.saved("C", "blocked-1")["stdout"] == "half an answer")
    one, claude = Case(), at([2, 4, 6], answer(result=""))
    ok("the number of failed runs is printed", one.run("C", claude) == 1 and "3 failed" in one.text)


@case
def stops():
    for name, reply in (
            ("401", answer(is_error=True, api_error_status=401)), ("403", answer(is_error=True, api_error_status=403)),
            ("429", answer(is_error=True, api_error_status=429)), ("529", answer(code=1, is_error=True, api_error_status=529)),
            ("429 with exit status 0 and a result", answer(result="Limit", is_error=True, api_error_status=429)),
            ("not signed in", answer("Not logged in · Please run /login", code=1, is_error=True)),
            ("not signed in, on stderr", (1, "", "Not logged in. Please run /login")),
            ("a bad key", answer("Invalid API key", is_error=True)),
            ("a usage limit", answer("You've hit your session limit", is_error=True))):
        one, claude = Case(), at(range(5, 40), reply)
        status = one.run("C", claude)
        ok("an account error stops the run with no result file: " + name,
           status == 3 and len(claude.calls) == 5 and len(one.names("C")) == 4 and not one.failed("C"))
        ok("an account error is in the list of calls: " + name, one.log("C")[4]["status"] == "account error")
        ok("the run goes on after it: " + name, one.run("C", Claude()) == 0 and len(one.names("C")) == 25)
    one = Case()
    ok("a good reply that talks about a limit isn't an account error",
       one.run("C", Claude(lambda n, c: answer("You've hit your session limit. Please run /login"))) == 0)
    one = Case()
    ok("a good reply after a limit that passed isn't an account error",
       one.run("C", Claude(lambda n, c: answer(api_error_status=429))) == 0)
    one, claude = Case(), at(30, answer(is_error=True, api_error_status=429))
    ok("an account error in the long session leaves no long result",
       one.run("C", claude) == 3 and len(claude.calls) == 30 and len(one.names("C")) == 24)
    one, claude = Case(), at([3, 4], answer(result="", is_error=True, error="some error"))
    status = one.run("C", claude)
    ok("two failures in a row stop the run, and the second has no result file",
       status == 3 and len(claude.calls) == 4 and one.failed("C") == ["blocked-1.json"] and len(one.names("C")) == 3)
    ok("the message names the failures", "two" in one.text.lower() and "blocked" in one.text)
    ok("the second failure is in the list of calls", [c["status"] for c in one.log("C")] == ["ok", "ok", "failed", "failed"])
    one, claude = Case(), at([3, 5, 7], answer(result=""))
    ok("failures that aren't in a row don't stop the run", one.run("C", claude) == 1 and len(claude.calls) == 39)


@case
def long_session():
    sixth = DATA["long"]["messages"][5]
    for name, reply in (("an error", answer(result="Half a reply.", is_error=True)), ("no text", answer(result="")),
                        ("another session", answer(session_id="00000000-0000-0000-0000-000000000000")),
                        ("no session", answer(session_id=None))):
        one = Case()
        claude = Claude(lambda n, call: reply if call["text"] == sixth else answer())
        status = one.run("C", claude)
        saved = one.saved("C", "long")
        ok("a failed message ends the long session as failed, with the replies so far: " + name,
           status == 1 and saved["status"] == "failed" and len(saved["replies"]) == 6 and len(claude.calls) == 30)
        ok("a failed long session has no final reply to grade: " + name, saved["reply"] == "" and saved["words"] == 0)
    one = Case()
    ok("a short run can have any session", one.run("C", at(2, answer(session_id="anything"))) == 0)


@case
def cost():
    one, claude = Case(), Claude(lambda n, c: answer(total_cost_usd=2.0))
    ok("the default limit is 60 dollars: the call after it's passed isn't made",
       one.run("C", claude) == 3 and len(claude.calls) == 31 and "60" in one.text and "--max-cost" in one.text)
    ok("a long session that's stopped by cost has no result file", one.names("C") == [n for n in EXPECTED if n != "long.json"])
    again = Claude(lambda n, c: answer(total_cost_usd=2.0))
    ok("the total goes on over a resume", one.run("C", again) == 3 and not again.calls)
    ok("a larger limit lets it finish", one.run("C", again, "--max-cost", "200") == 0 and len(again.calls) == 15)
    one, claude = Case(), Claude(lambda n, c: answer(total_cost_usd=1.0))
    ok("a total that's equal to the limit doesn't stop it", one.run("C", claude, "--max-cost", "39") == 0)
    one, claude = Case(), Claude(lambda n, c: answer(total_cost_usd=1.0))
    ok("the limit can be set lower", one.run("C", claude, "--max-cost", "2.5") == 3 and len(claude.calls) == 3)
    one, claude = Case(), Claude(lambda n, c: answer(total_cost_usd=None))
    ok("a call with no cost counts as none", one.run("C", claude) == 0)
    one, claude = Case(), at([2], answer(result="", total_cost_usd=50.0))
    ok("a failed call costs too", one.run("C", claude, "--max-cost", "40") == 3 and len(claude.calls) == 2)
    for value in ("0", "-1", "nan", "inf", "much"):
        one, claude = Case(), Claude()
        try:
            status = one.run("C", claude, "--max-cost", value)
        except SystemExit as stop:
            status = stop.code
        ok("--max-cost %s is refused" % value, status == 2 and not claude.calls)
    one, claude = Case(), Claude()
    write(one.out / "C-calls.jsonl", "{oops\n")
    ok("a list of calls that can't be read stops the run", one.run("C", claude) == 2 and not claude.calls and "calls.jsonl" in one.text)


# --- the settings folder --------------------------------------------------------

BUILTIN = {"cc-plugin-agents-md@builtin": False, "cc-plugin-easel@builtin": False}
FIXED = {"outputStyle": "Concise", "disableBundledSkills": True, "syncClaudeAiPlugins": False, "syncClaudeAiSkills": False}


@case
def settings():
    one = Case()
    one.run("A", Claude())
    folder = one.folder("A")
    copy = folder / "hooks" / "plain-output-reminder.sh"
    hook = {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": shlex.quote(str(copy))}]}]}
    ok("A's settings, with the whole hook entry", one.settings("A")
       == dict(FIXED, enabledPlugins=BUILTIN, skillOverrides={}, hooks=hook))
    ok("A's hook is a copy that can run", copy.read_text() == one.hook.read_text() and copy.stat().st_mode & stat.S_IXUSR)
    ok("A's hook path is quoted", shlex.split(shlex.quote(str(copy))) == [str(copy)] and " " in str(copy))
    ok("A has a copy of the rules", (folder / "rules" / "plain-output.md").read_text() == "some rules\n")
    for setup in "BC":
        one = Case()
        one.run(setup, Claude())
        folder = one.folder(setup)
        ok("%s's settings, with no hook" % setup, one.settings(setup) == dict(FIXED, enabledPlugins=BUILTIN, skillOverrides={}))
        ok("%s has no rules and no hooks" % setup, not (folder / "rules").exists() and not (folder / "hooks").exists())
        ok("%s's folder has only the settings" % setup, [p.name for p in folder.iterdir()] == ["settings.json"])
    ok("the settings folder is only for its owner", stat.S_IMODE(folder.stat().st_mode) == 0o700)


def signed_in(setup):
    one = Case()
    folder = one.folder(setup)
    write(folder / "settings.json", json.dumps({
        "theme": "dark", "outputStyle": "Other", "verbose": True, "hooks": {"Stop": []},
        "disableBundledSkills": False, "syncClaudeAiPlugins": True, "syncClaudeAiSkills": True,
        "enabledPlugins": {"one@market": True, "two@market": False, "alpha@synced": True},
        "skillOverrides": {"mine": "on"}}))
    synced = folder / "plugins" / "synced"
    write(synced / "account_1" / "alpha" / ".claude-plugin" / "plugin.json", '{"name": "alpha"}')
    write(synced / "account_1" / "folder-name" / ".claude-plugin" / "plugin.json", '{"name": "beta"}')
    write(synced / "account_1" / "folder-name" / ".other-plugin" / "plugin.json", '{"name": "not-this"}')
    write(synced / "account_1" / "alpha.meta.json", "{}")
    write(synced / "account_2" / "gamma" / ".claude-plugin" / "plugin.json", '{"name": "gamma"}')
    write(synced / ".trash" / "old" / ".claude-plugin" / "plugin.json", "{oops")
    write(folder / "skills" / "synced" / "account_1" / "docs" / "SKILL.md", "text\n")
    write(folder / "skills" / "synced" / ".trash" / "old" / "SKILL.md", "text\n")
    write(folder / "skills" / "own" / "SKILL.md", "text\n")
    return one


@case
def turning_off():
    off = dict(BUILTIN, **{n: False for n in ("one@market", "two@market", "alpha@synced", "beta@synced", "gamma@synced")})
    skills = {"anthropic-skills:docs": "off", "docs": "off", "own": "off", "mine": "off"}
    listed = (["# sets: %s = %s" % (k, json.dumps(FIXED[k])) for k in FIXED]
              + ["# turns off the plugin: " + n for n in sorted(off)] + ["# turns off the skill: " + n for n in sorted(skills)])
    for setup in "ABC":
        one = signed_in(setup)
        path = one.folder(setup) / "settings.json"
        before = path.read_text()
        one.run(setup, never, "--dry-run")
        ok("%s: --dry-run prints each setting, plugin, and skill" % setup,
           [line for line in one.text.splitlines() if line.startswith("# ")] == listed)
        ok("%s: --dry-run doesn't change the settings" % setup, path.read_text() == before and not one.out.exists())
        one.run(setup, Claude())
        got = one.settings(setup)
        ok("%s keeps the theme and the other settings" % setup, got.get("theme") == "dark" and got.get("verbose") is True)
        ok("%s sets the fixed settings" % setup, {k: got.get(k) for k in FIXED} == FIXED)
        ok("%s turns every plugin off" % setup, got.get("enabledPlugins") == off)
        ok("%s turns every skill off" % setup, got.get("skillOverrides") == skills)
        ok("%s has no other hook" % setup, list(got.get("hooks", {})) == (["UserPromptSubmit"] if setup == "A" else []))
        (one.out / setup / "control-1.json").unlink()
        one.run(setup, Claude())
        ok("%s: a second run gives the same settings" % setup, one.settings(setup) == got)
    one = signed_in("C")
    path, replaced, replace = one.folder("C") / "settings.json", [], os.replace

    def watch(part, target):
        replaced.append((str(target), json.loads(pathlib.Path(part).read_text())["theme"], "Other" in path.read_text()))
        replace(part, target)

    runner.setup_folder.os.replace = watch
    one.run("C", Claude())
    runner.setup_folder.os.replace = replace
    ok("the settings are written to another file, which takes the name when it's whole", replaced == [(str(path), "dark", True)])


# --- refusals ---------------------------------------------------------------------

def refuses(name, setup, change, word, dry=True):
    """Each refusal exits 2 before any call, and changes nothing in the test home."""
    for more in ([], ["--dry-run"]) if dry else ([],):
        one, claude = Case(), Claude()
        change(one)
        before = snapshot(one)
        status = one.run(setup, claude, *more)
        ok("refuses%s: %s" % (", with --dry-run" if more else "", name),
           status == 2 and not claude.calls and word in one.text and not one.names(setup) and snapshot(one) == before)


def snapshot(one):
    return {str(p): (os.readlink(str(p)) if p.is_symlink() else p.read_bytes() if p.is_file() else "folder")
            for p in one.base.rglob("*") if not p.name.endswith(".lock") and p not in (one.home, one.out)}


def make(setup, name, text="other text\n"):
    return lambda one: write(one.folder(setup) / name, text)


@case
def refuses_variables():
    for variable in ("PLAIN_OUTPUT_RULES", "PLAIN_OUTPUT_HOOK"):
        refuses("A with no " + variable, "A", lambda one: one.env.pop(variable), variable, dry=False)
        refuses("A with an empty " + variable, "A", lambda one: one.env.update({variable: ""}), variable, dry=False)
        refuses("A with %s on no file" % variable, "A", lambda one: one.env.update({variable: "/nonexistent/x"}), variable, dry=False)
    one = Case()
    one.env.pop("PLAIN_OUTPUT_RULES")
    one.env.pop("PLAIN_OUTPUT_HOOK")
    ok("B and C don't need the variables", one.run("B", Claude()) == 0 and one.run("C", Claude()) == 0)
    ok("--dry-run for A doesn't need them", one.run("A", never, "--dry-run") == 0)


@case
def refuses_files():
    for setup in "ABC":
        for name in ("CLAUDE.md", "rules/other.md", "output-styles/Concise.md", "commands/a.md", "agents/a.md", "agents/b/c.md"):
            refuses("%s with %s" % (setup, name), setup, make(setup, name), os.path.basename(name))
    refuses("B with A's rules", "B", make("B", "rules/plain-output.md"), "plain-output.md")
    one = Case()
    (one.folder("C") / "agents").mkdir(parents=True)
    ok("an empty agents folder is all right", one.run("C", Claude()) == 0)
    for name, text in (("settings.json", "{oops"), ("settings.json", "[]"), ("settings.json", '{"enabledPlugins": []}'),
                       ("settings.json", '{"skillOverrides": 3}'),
                       ("plugins/synced/a/b/.claude-plugin/plugin.json", "{oops"),
                       ("plugins/synced/a/b/.claude-plugin/plugin.json", '{"name": ""}')):
        refuses("%s with %s" % (name, text), "C", make("C", name, text), "json")
    for key in ("disableAllHooks", "env", "permissions", "model", "effortLevel", "alwaysThinkingEnabled", "claudeMdExcludes",
                "modelSettings", "systemPrompt"):
        for setup in "ABC":
            refuses("%s with the setting %s" % (setup, key), setup,
                    make(setup, "settings.json", json.dumps({"theme": "dark", key: None})), key)

    def a_file(one):
        write(one.folder("C"), "text")

    refuses("a settings folder that's a file", "C", a_file, "C")


@case
def refuses_places():
    def home_at(path):
        def change(one):
            one.home = path(one)
            one.env["WORD_WRANGLER_TEST_HOME"] = str(one.home)
        return change

    def linked(one):
        (one.base / ".claude").mkdir()
        (one.base / "link").symlink_to(one.base / ".claude")
        return one.base / "link"

    refuses("a test home in ~/.claude", "C", home_at(lambda one: one.base / ".claude"), ".claude")
    refuses("a test home under ~/.claude", "C", home_at(lambda one: one.base / ".claude" / "x" / "y"), ".claude")
    refuses("a test home that's a link to ~/.claude", "C", home_at(linked), ".claude")
    if (ROOT / "DOCS").exists():
        refuses("a test home in ~/.claude, in other letters", "C",
                home_at(lambda one: ((one.base / ".claude").mkdir(), one.base / ".CLAUDE")[1]), ".CLAUDE")

    for name, place in (("the repo", ROOT), ("a folder in the repo", ROOT / "docs"), ("a new folder in the repo", ROOT / "no-such" / "x"),
                        ("the repo, the long way", ROOT / "docs" / ".." / "no-such")):
        before = git_status()
        refuses("a test home in " + name, "A", home_at(lambda one: place), "repo")
        refuses("--out in " + name, "C", lambda one: setattr(one, "out", place), "repo")
        ok("nothing is made in the repo: " + name, git_status() == before and not (ROOT / "no-such").exists())
    (pathlib.Path(BASE) / "to-repo").symlink_to(ROOT)
    refuses("a test home through a link to the repo", "C", home_at(lambda one: pathlib.Path(BASE) / "to-repo" / "no-such"), "repo")
    refuses("--out through a link to the repo", "C", lambda one: setattr(one, "out", pathlib.Path(BASE) / "to-repo" / "no-such"), "repo")

    (pathlib.Path(BASE) / "to-docs").symlink_to(ROOT / "docs")
    refuses("a test home through a link to a folder in the repo", "C", home_at(lambda one: pathlib.Path(BASE) / "to-docs" / "no-such"), "repo")

    def link(setup, name, folder=False):
        def change(one):
            real = one.base / ".claude" / os.path.basename(name)
            write(real / "x" if folder else real, "{}")
            path = one.folder(setup) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.symlink_to(real)
        return change

    def dangling(one):
        one.folder("C").mkdir(parents=True)
        (one.folder("C") / "settings.json").symlink_to(one.base / "gone.json")

    for setup in "ABC":
        refuses("%s with a link for settings.json" % setup, setup, link(setup, "settings.json"), "link")
    refuses("a link to no file", "C", dangling, "link")
    for name, folder in (("rules", True), ("hooks", True), ("rules/plain-output.md", False), ("hooks/plain-output-reminder.sh", False)):
        refuses("A with a link for %s" % name, "A", link("A", name, folder), "link")

    def folder_link(one):
        one.home.mkdir()
        (one.base / "elsewhere").mkdir()
        one.folder("C").symlink_to(one.base / "elsewhere")

    refuses("a link for the settings folder", "C", folder_link, "link")
    one = Case()
    ok("refuses: no claude on the PATH", one.run("C", None) == 2 and "claude" in one.text and not one.names("C"))


@case
def refuses_out():
    one, claude = Case(), Claude()
    one.out.write_text("a file")
    ok("--out that's a file is refused before any call", one.run("C", claude) == 2 and not claude.calls and "the out" in one.text)
    one, claude = Case(), Claude()
    one.out.mkdir()
    one.out.chmod(0o500)
    status = one.run("C", claude)
    one.out.chmod(0o700)
    ok("--out that can't be written is refused before any call", status == 2 and not claude.calls and "the out" in one.text)
    one, claude, link = Case(), Claude(), os.link

    def no_links(*args):
        raise OSError("no hard links here")

    runner.os.link = no_links
    status = one.run("C", claude)
    runner.os.link = link
    ok("--out with no hard links is refused before any call", status == 2 and not claude.calls)
    ok("a refused --out has nothing left in it", not [p for p in one.out.rglob("*") if p.is_file()])


@case
def lock():
    one, claude = Case(), Claude()
    one.home.mkdir()
    with open(str(one.home / "C.lock"), "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        ok("a second run of a setup is refused", one.run("C", claude) == 2 and not claude.calls and "another run" in one.text
           and not one.folder("C").exists())
        ok("another setup can run at the same time", one.run("B", Claude()) == 0)
        ok("--dry-run doesn't need the lock", one.run("C", never, "--dry-run") == 0)
    ok("after that run ends, the next one can start", one.run("C", claude) == 0)
    seen = []

    def look(n, call):
        with open(str(one.home / "C.lock")) as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                seen.append("free")
            except OSError:
                seen.append("held")
        return answer()

    (one.out / "C" / "steps-1.json").unlink()
    one.run("C", Claude(look))
    ok("a run holds the lock during its calls", seen == ["held"])


def git_status():
    return subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], stdout=subprocess.PIPE).stdout


subprocess.Popen = only_safe
try:
    runner = load()
    runner.claude_call, runner.setup_folder
except Exception as error:
    print("FAIL scripts/evals/run can be loaded, with its two parts: %r" % error)
    sys.exit(1)
DATA = json.loads((ROOT / "skills/word-wrangler/evals/evals.json").read_text())
IDS = [p["id"] for p in DATA["prompts"]]
EXPECTED = sorted(["%s-%d.json" % pair for pair in itertools.product(IDS, (1, 2))] + ["long.json"])
PROJECT = ROOT / "skills/word-wrangler/evals/files"
PROJECT_FILES = sorted(str(p.relative_to(PROJECT)) for p in PROJECT.rglob("*") if p.is_file())
BASE = os.path.realpath(tempfile.mkdtemp())
try:
    for function in cases:
        try:
            function()
        except Exception as error:
            ok("%s ended early: %r" % (function.__name__, error), False)
finally:
    shutil.rmtree(BASE)
sys.exit(1 if bad else 0)

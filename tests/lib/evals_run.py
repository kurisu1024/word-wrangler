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
import types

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
        self.calls, self.reply, self.totals, self.since = [], reply, {}, False

    def __call__(self, command, env, cwd, text):
        seen = sorted(str(p.relative_to(cwd)) for p in pathlib.Path(cwd).rglob("*") if p.is_file())
        call = {"command": list(command), "env": dict(env), "cwd": cwd, "text": text, "files": seen}
        self.calls.append(call)
        code, stdout, stderr = self.reply(len(self.calls), call)
        with contextlib.suppress(ValueError):
            out = json.loads(stdout)
            if isinstance(out, dict):
                session = option(command, "--session-id") or option(command, "--resume")
                out.setdefault("session_id", session or "s-1")
                if session and "modelUsage" in out:
                    self.add_up(out, session)
                stdout = json.dumps(out)
        return code, stdout, stderr

    def add_up(self, out, session):
        """Like the program: in a session, the cost and the models are totals since it began."""
        cost, models = self.totals.get(session, (0, {}))
        models = {name: dict(usage) for name, usage in models.items()}
        for name in out["modelUsage"]:
            models.setdefault(name, {"outputTokens": 0, "costUSD": 0, "contextWindow": 1000})["outputTokens"] += 9
        if out.get("total_cost_usd") is not None:
            cost = out["total_cost_usd"] = cost + out["total_cost_usd"]
        if self.since:
            out["model_usage_since_last_result"] = {n: {"outputTokens": 9} for n in out["modelUsage"]}
        out["modelUsage"] = models
        self.totals[session] = cost, models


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
        self.version, self.version_envs, self.version_modes = "2.1.332 (Claude Code)", [], []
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
                status = runner.main(["--setup", setup, "--out", str(self.out)] + list(more), claude, self.cli_version)
        finally:
            os.environ.clear()
            os.environ.update(before)
        self.text = out.getvalue() + err.getvalue()
        return status

    def cli_version(self, env):
        self.version_envs.append(env)
        folder = pathlib.Path(env["CLAUDE_CONFIG_DIR"])
        self.version_modes.append(stat.S_IMODE(folder.stat().st_mode) if folder.exists() else None)
        return self.version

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
    ending(signal.SIGHUP, "SIGHUP")
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    one = Case()
    status = one.run("C", Claude(lambda n, c: (os.kill(os.getpid(), signal.SIGHUP), answer())[1] if n == 4 else answer()))
    signal.signal(signal.SIGHUP, before)
    ok("a SIGHUP that's ignored, as with nohup, stays ignored", status == 0)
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


def ending(number, name):
    one = Case()

    def end(n, call):
        if n == 4:
            os.kill(os.getpid(), number)
            time.sleep(1)
        return answer()

    before = signal.signal(number, lambda *a: None)
    claude = Claude(end)
    status = one.run("C", claude)
    after = signal.signal(number, before)
    ok("%s ends the run with 130, and keeps what it has" % name, status == 130 and len(one.names("C")) == 3)
    ok("%s leaves no working folder" % name, not os.path.exists(claude.calls[3]["cwd"]))
    ok("%s: the earlier handler is back after the run" % name, callable(after) and after.__name__ == "<lambda>")


@case
def versions():
    """What the manifest has is checked before each call and before each result."""
    one = Case()
    one.run("B", Claude())
    ok("the version is read before each of the calls and the results, and at the start", len(one.version_envs) == 39 + 25 + 1)
    ok("the version is read with the same environment as a call", all(e == wanted_env(one, "B") for e in one.version_envs))
    ok("the settings folder is there before the version is read, and only for its owner", set(one.version_modes) == {0o700})
    state = runner.plugin_state

    def new_version(one):
        one.version = "2.1.333 (Claude Code)"

    def new_state(one):
        runner.plugin_state = lambda repo: dict(state(repo), plugin_changes="1" * 64)

    def new_settings(one):
        path = one.folder("A") / "settings.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), language="x")))

    def new_rules(one):
        (one.folder("A") / "rules" / "plain-output.md").write_text("other\n")

    def new_hook(one):
        (one.folder("A") / "hooks" / "plain-output-reminder.sh").write_text("other\n")

    def no_settings(one):
        (one.folder("A") / "settings.json").unlink()

    for change in (new_version, new_state, new_settings, new_rules, new_hook, no_settings):
        one = Case()
        claude = Claude(lambda n, c: (change(one) if n == 10 else None, answer())[1])
        status = one.run("A", claude)
        runner.plugin_state = state
        ok("a change during a call stops the run, with no result for that call: " + change.__name__,
           status == 3 and len(claude.calls) == 10 and len(one.names("A")) == 9 and len(one.log("A")) == 10)
        one = Case()
        claude = Claude(lambda n, c: (change(one) if n == 30 else None, answer())[1])
        status = one.run("A", claude)
        runner.plugin_state = state
        ok("a change in the long session stops it before the next message: " + change.__name__,
           status == 3 and len(claude.calls) == 30 and "long.json" not in one.names("A"))
    one, claude, save = Case(), Claude(), runner.save

    def late(path, result):
        save(path, result)
        if len(one.names("C")) == 4:
            new_version(one)

    runner.save = late
    status = one.run("C", claude)
    runner.save = save
    ok("a change between two calls stops the run before the next one", status == 3 and len(claude.calls) == 4 and len(one.names("C")) == 4)
    ok("the message names what changed", "cli_version" in one.text)
    one = Case()
    one.run("B", Claude())
    new_version(one)
    ok("a finished setup is checked too", one.run("B", never) == 2 and "cli_version" in one.text)
    for key in ("cli_version", "model", "effort", "evals_sha256", "plugin_commit", "plugin_changes"):
        one, claude = Case(), Claude()
        one.run("A", Claude())
        path = one.out / "A-manifest.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), **{key: "another"})))
        ok("B doesn't start beside an A with another %s" % key, one.run("B", claude) == 2 and not claude.calls
           and key in one.text and not (one.out / "B-manifest.json").exists())
    one = Case()
    ok("the three setups can share --out", [one.run(s, Claude()) for s in "ABC"] == [0, 0, 0])
    one, seen = Case(), []
    run, runner.claude_call.subprocess = runner.claude_call.subprocess, types.SimpleNamespace(
        run=lambda command, **k: (seen.append((command, k)), types.SimpleNamespace(returncode=0, stdout=b"9.9\n"))[1],
        PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired)
    version = runner.claude_call.cli_version({"ONLY": "this"})
    runner.claude_call.subprocess = run
    ok("claude --version gets the given environment", version == "9.9" and seen[0][0] == ["claude", "--version"]
       and seen[0][1]["env"] == {"ONLY": "this"})


@case
def no_calls_file():
    one, claude = Case(), Claude()
    one.run("C", at(range(10, 40), answer(is_error=True, api_error_status=429)))
    (one.out / "C-calls.jsonl").unlink()
    ok("results with no list of calls stop the run", one.run("C", claude) == 2 and not claude.calls and "calls.jsonl" in one.text)


@case
def names():
    """Nothing that A or C can see in a path names the plugin."""
    for setup in "AC":
        one, claude = Case(), Claude()
        one.run(setup, claude)
        made = [str(p.relative_to(one.base)) for p in one.base.rglob("*")]
        made += [os.path.basename(c["cwd"]) for c in claude.calls] + [f for c in claude.calls for f in c["files"]]
        ok("%s: no file or folder that the runner makes names the plugin" % setup, not [m for m in made if "wrangler" in m.lower()])
        sent = [str(v) for c in claude.calls for v in c["command"] + list(c["env"].values()) + [c["text"]]]
        ok("%s: no command, variable, or prompt names the plugin" % setup, not [v for v in sent if "wrangler" in v.lower()])
        kept = [p.read_text() for p in one.folder(setup).rglob("*") if p.is_file()]
        ok("%s: nothing in the settings folder names the plugin" % setup, kept and not [t for t in kept if "wrangler" in t.lower()])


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
    text = json.dumps(one.settings("A"), sort_keys=True).encode()
    ok("the manifest has a hash of the settings", got.get("settings_sha256") == hashlib.sha256(text).hexdigest())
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
    def drop(key):
        path = one.out / "A-manifest.json"
        path.write_text(json.dumps({k: v for k, v in json.loads(path.read_text()).items() if k != key}))

    for key in got:
        resumed("a manifest with no %s" % key, lambda: drop(key))
    resumed("another key in the manifest", lambda: edit(more="x"))
    resumed("another commit", lambda: edit(plugin_commit="0" * 40))
    resumed("other changes", lambda: edit(plugin_changes="0" * 64))
    resumed("other prompts", lambda: edit(evals_sha256="0" * 64))
    resumed("other settings", lambda: edit(settings_sha256="0" * 64))
    resumed("a manifest that can't be read", lambda: (one.out / "A-manifest.json").write_text("{oops"))
    ok("B and C resume with other rules", (one.rules.write_text("x"), (one.out / "B" / "steps-1.json").unlink(),
                                          one.run("B", Claude()))[2] == 0)
    one, claude = Case(), Claude()
    write(one.out / "C" / "steps-1.json", '{"status": "ok"}')
    write(one.out / "C-calls.jsonl", "")
    ok("results with no manifest stop the run", one.run("C", claude) == 2 and not claude.calls and "manifest" in one.text)

    plugin_states()


def plugin_states():
    repo = pathlib.Path(BASE) / "some repo"
    repo.mkdir()

    def git(*words):
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=x", "-c", "user.email=x"] + list(words),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

    git("init", "-q")
    (repo / "a").write_text("1\n")
    git("add", "a")
    git("commit", "-qm", "a")
    plugin_state = REAL_STATE
    states = [plugin_state(repo)]
    for name, text in (("a", "2\n"), ("a", "3\n"), ("b", "1\n"), ("b", "2\n")):
        (repo / name).write_text(text)
        states.append(plugin_state(repo))
    ok("a clean plugin has no changes", states[0]["plugin_changes"] is None and len(states[0]["plugin_commit"]) == 40)
    ok("each change to a file, and a new file, is another state", len({s["plugin_changes"] for s in states}) == 5)
    git("add", ".")
    git("commit", "-qm", "b")
    ok("a commit is another state", plugin_state(repo)["plugin_commit"] != states[0]["plugin_commit"])
    (pathlib.Path(BASE) / "a folder").mkdir()
    links = []
    for target in ("a folder", "gone", "other"):
        (repo / "link").symlink_to(pathlib.Path(BASE) / target)
        links.append(plugin_state(repo)["plugin_changes"])
        (repo / "link").unlink()
    ok("a new link is a change, by where it points", len(set(links)) == 3 and None not in links)
    index = repo / ".git" / "index"
    os.utime(str(repo / "a"), (1, 1))
    before = index.read_bytes()
    plugin_state(repo)
    ok("reading the state doesn't write to the git index", index.read_bytes() == before)
    names = ["a file that can't be read", "another repo in the repo"]
    if os.geteuid() == 0:
        print("skipped, because root can read every file: " + names.pop(0))
        (repo / "nested").mkdir()
        subprocess.run(["git", "init", "-q", str(repo / "nested")], check=True)
    else:
        (repo / "secret").write_text("x")
        (repo / "secret").chmod(0)
    for name in names:
        try:
            plugin_state(repo)
            refused = False
        except runner.Refused:
            refused = True
        ok("%s is refused, with no traceback" % name, refused)
        (repo / "secret").unlink() if (repo / "secret").exists() else None
        (repo / "nested").mkdir(exist_ok=True)
        subprocess.run(["git", "init", "-q", str(repo / "nested")], check=True)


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
            ("a usage limit", answer("You've hit your session limit", is_error=True)),
            ("low credit", answer("Credit balance is too low", is_error=True)),
            ("no extra usage", answer("You're out of extra usage", is_error=True)),
            ("no usage credits", answer("You're out of usage credits", is_error=True)),
            ("no usage in the org", answer("Your org is out of usage", is_error=True)),
            ("another limit", answer("You've reached your weekly limit", is_error=True)),
            ("an old token", answer("OAuth token has expired", is_error=True)),
            ("a revoked token", answer("OAuth token revoked", is_error=True)),
            ("a connection error", answer("API Error: Connection error.", is_error=True)),
            ("no connection", answer("Unable to connect. Is the computer able to access the url?", is_error=True)),
            ("a refused connection, on stderr", (1, "", "connect ECONNREFUSED 1.2.3.4:443")),
            ("a reset connection", answer("read ECONNRESET", is_error=True)),
            ("no name server", answer("getaddrinfo ENOTFOUND host", is_error=True)),
            ("a slow name server", answer("getaddrinfo EAI_AGAIN host", is_error=True)),
            ("a slow connection", answer("connect ETIMEDOUT", is_error=True)),
            ("a failed fetch", answer("TypeError: fetch failed", is_error=True)),
            ("a hang-up", answer("socket hang up", is_error=True)),
            ("an API time limit", answer("Request timed out.", is_error=True))):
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
def totals():
    for since in (False, True):
        for other in (None, [10], range(2, 16)):
            one, claude = Case(), None

            def reply(n, call):
                wrong = other and n - 24 in other
                return answer(total_cost_usd=0.25 * n, modelUsage={"claude-sonnet-5-5" if wrong else MODEL: {}})

            claude = Claude(reply)
            claude.since = since
            status = one.run("C", claude, "--max-cost", "1000")
            saved, costs = one.saved("C", "long"), [c["cost_usd"] for c in one.log("C")]
            sent = len(claude.calls)
            ok("each call's own cost is saved, and not the session's total", all(
                abs(c - 0.25 * n) < 1e-9 for n, c in enumerate(costs, 1)) and len(costs) == sent)
            ok("the total is the sum of the calls", "%.2f dollars" % sum(0.25 * n for n in range(1, sent + 1)) in one.text)
            ok("the long result's replies have their own costs", [r["cost_usd"] for r in saved["replies"]] == costs[24:])
            if other:
                ok("another model in the middle of the long session fails it (since: %s)" % since,
                   status == 1 and saved["status"] == "failed" and sent == 24 + min(other) and MODEL in " ".join(saved["why"])
                   and saved["replies"][-1]["models_used"] == ["claude-sonnet-5-5"])
            else:
                ok("a long session from one model is ok (since: %s)" % since, status == 0 and sent == 39)
    read = runner.claude_call.read_answer
    first = read(*answer(total_cost_usd=3.0, modelUsage={MODEL: {"costUSD": 3.0}}))
    again = read(*answer(total_cost_usd=1.0, modelUsage={MODEL: {"costUSD": 1.0}}), before=first)
    ok("a session whose totals started again has the new total as its cost", again["cost_usd"] == 1.0 and again["status"] == "ok")
    later = read(*answer(total_cost_usd=3.5, modelUsage={MODEL: {"costUSD": 3.0}, "x": {"costUSD": 0.5}}), before=first)
    ok("only the models whose usage went up are the call's own", later["models_used"] == ["x"] and later["cost_usd"] == 0.5)
    own = read(*answer(total_cost_usd=9.0, modelUsage={"x": {}}, model_usage_since_last_result={MODEL: {"costUSD": 0.25}}), before=first)
    ok("the usage since the last result is believed first", own["status"] == "ok" and own["cost_usd"] == 0.25)
    none = read(*answer(total_cost_usd=None, modelUsage={}), before=first)
    ok("a call with no total has no cost", none["cost_usd"] is None and none["status"] == "failed")
    one, claude = Case(), Claude(lambda n, c: answer(total_cost_usd=0.15 if n <= 24 else 0.5))
    ok("a long session isn't stopped by costs that were counted before", one.run("C", claude) == 0 and "11.10" in one.text)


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
              + ["# turns off the plugin: " + n for n in sorted(off)] + ["# turns off the skill: " + n for n in sorted(skills)] + ["# removes: hooks"])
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
        refuses("TMPDIR in " + name, "C", lambda one: one.env.update(TMPDIR=str(place)), "repo")
        ok("nothing is made in the repo: " + name, git_status() == before and not (ROOT / "no-such").exists())
    other, tree = pathlib.Path(BASE) / "main checkout", pathlib.Path(BASE) / "another tree"
    other.mkdir()
    for words in (["init", "-q"], ["-c", "user.name=x", "-c", "user.email=x", "commit", "-q", "--allow-empty", "-m", "x"],
                  ["worktree", "add", "-q", "--detach", str(tree)]):
        subprocess.run(["git", "-C", str(other)] + words, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    repo, runner.setup_folder.REPO = runner.setup_folder.REPO, tree
    for place in (other, other / "results", tree / "results"):
        refuses("--out in a worktree of the repo", "C", lambda one: setattr(one, "out", place), "repo")
        refuses("a test home in a worktree of the repo", "C", home_at(lambda one: place), "repo")
        refuses("TMPDIR in a worktree of the repo", "C", lambda one: one.env.update(TMPDIR=str(place)), "repo")
    ok("nothing is made in the worktrees", [p.name for p in other.iterdir()] == [".git"] and [p.name for p in tree.iterdir()] == [".git"])
    runner.setup_folder.REPO = pathlib.Path(BASE) / "no repo"
    refuses("a repo whose worktrees can't be listed", "C", lambda one: None, "worktree")
    runner.setup_folder.REPO = repo
    (pathlib.Path(BASE) / "to-repo").symlink_to(ROOT)
    refuses("a test home through a link to the repo", "C", home_at(lambda one: pathlib.Path(BASE) / "to-repo" / "no-such"), "repo")
    refuses("--out through a link to the repo", "C", lambda one: setattr(one, "out", pathlib.Path(BASE) / "to-repo" / "no-such"), "repo")

    def config(place, name):
        """Name a folder in CLAUDE_CONFIG_DIR, and put the test home or --out at another."""
        def change(one):
            (one.base / "my config").mkdir()
            (one.base / "to-config").symlink_to(one.base / "my config")
            one.env["CLAUDE_CONFIG_DIR"] = str(one.folder("C") if place is None else one.base / place)
            if name:
                home_at(lambda one: one.base / name)(one)
        return change

    refuses("the settings folder that CLAUDE_CONFIG_DIR names", "C", config(None, None), "CLAUDE_CONFIG_DIR")
    refuses("a test home that CLAUDE_CONFIG_DIR names", "C", config("my config", "my config"), "CLAUDE_CONFIG_DIR")
    refuses("a test home in the folder that CLAUDE_CONFIG_DIR names", "C", config("my config", "my config/x"), "CLAUDE_CONFIG_DIR")
    refuses("a test home through a link to that folder", "C", config("my config", "to-config/x"), "CLAUDE_CONFIG_DIR")
    for value in ("", "/nonexistent/config", None):
        one = Case()
        one.env["CLAUDE_CONFIG_DIR"] = str(one.folder("B")) if value is None else value
        ok("CLAUDE_CONFIG_DIR that's another folder is all right: %s" % value, one.run("C", Claude()) == 0)
    ok("the docstring says that the folder must be a throwaway",
       "must be a throwaway, because the script rewrites its settings.json, turns off plugins and skills, and removes its hooks."
       in " ".join(runner.__doc__.split()))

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
    for name, place in (("the test home", lambda one: one.home), ("in the test home", lambda one: one.home / "x" / "y"),
                        ("a settings folder", lambda one: one.folder("C"))):
        refuses("--out that's " + name, "C", lambda one: setattr(one, "out", place(one)), "test home")

    def out_link(one):
        one.home.mkdir()
        (one.base / "link").symlink_to(one.home)
        one.out = one.base / "link" / "x"

    refuses("--out through a link to the test home", "C", out_link, "test home")

    def temp_at(place):
        def change(one):
            place(one).mkdir(parents=True)
            one.env["TMPDIR"] = str(place(one))
        return change

    refuses("TMPDIR that's --out", "C", temp_at(lambda one: one.out), "TMPDIR")
    refuses("TMPDIR in --out", "C", temp_at(lambda one: one.out / "t"), "TMPDIR")
    refuses("TMPDIR that's the test home", "C", temp_at(lambda one: one.home), "TMPDIR")
    refuses("TMPDIR in the test home", "C", temp_at(lambda one: one.home / "t"), "TMPDIR")
    refuses("TMPDIR that isn't there", "C", lambda one: one.env.update(TMPDIR=str(one.base / "gone")), "TMPDIR")
    one, claude = Case(), Claude()
    temp_at(lambda one: one.base / "my temp")(one)
    one.run("C", claude)
    ok("the working folders are in TMPDIR", all(os.path.dirname(c["cwd"]) == os.path.realpath(one.env["TMPDIR"]) for c in claude.calls))
    one, claude = Case(), Claude()
    del one.env["TMPDIR"]
    one.run("C", claude)
    ok("with no TMPDIR, the working folders are in /tmp", all(os.path.dirname(c["cwd"]) == os.path.realpath("/tmp") for c in claude.calls))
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
        fcntl.flock(held, fcntl.LOCK_SH)
        ok("a lock that's shared keeps a second run out too", one.run("C", claude) == 2 and not claude.calls)
        write(one.out / "C-calls.jsonl", "{oops\n")
        one.run("C", claude)
        ok("the lock comes before the results and the calls are read", "another run" in one.text)
        (one.out / "C-calls.jsonl").unlink()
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
# Most cases don't start git for each call: the state of this repo is read once.
REAL_STATE = runner.plugin_state
STATE = REAL_STATE(ROOT)
runner.plugin_state = lambda repo: dict(STATE)
try:
    for function in cases:
        try:
            function()
        except Exception as error:
            ok("%s ended early: %r" % (function.__name__, error), False)
finally:
    shutil.rmtree(BASE)
sys.exit(1 if bad else 0)

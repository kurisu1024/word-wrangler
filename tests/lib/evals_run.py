"""Check scripts/evals/run with a fake in place of the function that starts claude.

Prints a FAIL line for each case that fails, and exits 1 if any did.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
bad = []


def ok(name, good):
    if not good:
        bad.append(name)
        print("FAIL " + name)


def load():
    loader = importlib.machinery.SourceFileLoader("evals_run", str(ROOT / "scripts/evals/run"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("evals_run", loader))
    loader.exec_module(module)
    return module


def never(*args, **kwargs):
    raise AssertionError("a test tried to start a program")


def answer(result="A reply of six whole words.", code=0, stderr="", **more):
    out = {"type": "result", "subtype": "success", "is_error": False, "result": result}
    out.update(more)
    return code, json.dumps(out), stderr


class Claude:
    """The fake. It records each call, and looks in the working folder."""

    def __init__(self, reply=lambda n, call: answer()):
        self.calls, self.reply = [], reply

    def __call__(self, command, env, cwd, text):
        seen = sorted(str(p.relative_to(cwd)) for p in pathlib.Path(cwd).rglob("*") if p.is_file())
        call = {"command": command, "env": env, "cwd": cwd, "text": text, "files": seen}
        self.calls.append(call)
        return self.reply(len(self.calls), call)


class Case:
    """A new test home and out folder for each case."""

    def __init__(self):
        self.base = pathlib.Path(tempfile.mkdtemp(dir=BASE))
        self.out, self.home = self.base / "out", self.base / "home"
        self.rules, self.hook = self.base / "my rules.md", self.base / "my-hook.sh"
        self.rules.write_text("some rules\n")
        self.hook.write_text("#!/bin/sh\ncat\n")
        self.env = {"WORD_WRANGLER_TEST_HOME": str(self.home), "PLAIN_OUTPUT_RULES": str(self.rules),
                    "PLAIN_OUTPUT_HOOK": str(self.hook), "PATH": "/nonexistent", "HOME": str(self.base),
                    "CLAUDECODE": "1", "CLAUDE_CODE_SIMPLE": "1", "CLAUDE_EFFORT": "low",
                    "CLAUDE_CODE_ENABLE_TELEMETRY": "1"}

    def run(self, setup, claude, *more):
        out, err = io.StringIO(), io.StringIO()
        before = dict(os.environ)
        os.environ.clear()
        os.environ.update(self.env)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = runner.main(["--setup", setup, "--out", str(self.out)] + list(more), claude)
        finally:
            os.environ.clear()
            os.environ.update(before)
        self.text = out.getvalue() + err.getvalue()
        return status

    def saved(self, setup, name):
        return json.loads((self.out / setup / (name + ".json")).read_text())

    def names(self, setup):
        folder = self.out / setup
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


try:
    runner = load()
except (OSError, SyntaxError) as error:
    print("FAIL scripts/evals/run can be loaded: %s" % error)
    sys.exit(1)
here = {"PATH": "/usr/bin:/bin"}
ok("a prompt goes to stdin, and the output comes back", runner.start_claude(["cat"], here, "/", "é") == (0, "é", ""))
ok("the exit status and stderr come back",
   runner.start_claude(["sh", "-c", "echo no >&2; exit 4"], here, "/", "") == (4, "", "no\n"))
runner.TIME_LIMIT = 0.2
ok("a time limit ends a run", runner.start_claude(["sleep", "20"], here, "/", "")[0] is None)
subprocess.Popen = subprocess.run = never
BASE = os.path.realpath(tempfile.mkdtemp())
DATA = json.loads((ROOT / "skills/word-wrangler/evals/evals.json").read_text())
IDS = [p["id"] for p in DATA["prompts"]]
PROJECT = ROOT / "skills/word-wrangler/evals/files"
PROJECT_FILES = sorted(str(p.relative_to(PROJECT)) for p in PROJECT.rglob("*") if p.is_file())


def prompt_of(call):
    return next((p for p in DATA["prompts"] if p["prompt"] == call["text"]), None)


try:
    # A whole run.
    case, claude = Case(), Claude()
    status = case.run("B", claude)
    expected = sorted(["%s-%d.json" % (i, n) for i in IDS for n in (1, 2)] + ["long.json"])
    ok("a whole run exits 0", status == 0)
    ok("a whole run makes 39 calls", len(claude.calls) == 39)
    ok("a whole run writes 25 result files and nothing else", case.names("B") == expected)
    one = case.saved("B", "blocked-2")
    ok("a result has the setup, prompt, run, and model",
       [one[k] for k in ("setup", "prompt", "run", "model")] == ["B", "blocked", 2, "claude-opus-5-5"])
    ok("the reply is the text in .result", one["reply"] == "A reply of six whole words." and one["words"] == 6)
    ok("a good run has status ok, exit status 0, and no error",
       one["status"] == "ok" and one["exit"] == 0 and one["error"] is None and one["is_error"] is False)
    ok("each prompt's text is sent twice",
       all(sum(c["text"] == p["prompt"] for c in claude.calls) == 2 for p in DATA["prompts"]))
    ok("the working folder is empty, or a copy of the project",
       all(c["files"] == (PROJECT_FILES if (prompt_of(c) or {"tools": "Read"})["tools"].startswith("Read") else [])
           for c in claude.calls))
    short = [c for c in claude.calls if prompt_of(c)]
    ok("each short run has its own folder", len({c["cwd"] for c in short}) == 24)
    ok("no working folder is in this repo", all(not c["cwd"].startswith(str(ROOT)) for c in claude.calls))
    ok("no working folder is left over", not any(os.path.exists(c["cwd"]) for c in claude.calls))
    env = claude.calls[0]["env"]
    ok("the environment has the settings folder, and memory off",
       env["CLAUDE_CONFIG_DIR"] == str(case.home / "B") and env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1")
    ok("the variables of an outer Claude session aren't passed on",
       not {"CLAUDECODE", "CLAUDE_CODE_SIMPLE", "CLAUDE_EFFORT"} & set(env))
    ok("request logging can still be turned on", env.get("CLAUDE_CODE_ENABLE_TELEMETRY") == "1")

    # The long session.
    long_calls = [c for c in claude.calls if not prompt_of(c)]
    saved = case.saved("B", "long")
    ok("the long session sends the 15 messages in order", [c["text"] for c in long_calls] == DATA["long"]["messages"])
    ok("the long session stays in one folder", len({c["cwd"] for c in long_calls}) == 1)
    ok("the long result has all replies, in order",
       [r["message"] for r in saved["replies"]] == list(range(1, 16)) and all(r["reply"] for r in saved["replies"]))
    ok("the long result's reply is the last one",
       saved["prompt"] == "long" and saved["status"] == "ok" and saved["reply"] == saved["replies"][14]["reply"])

    # Resuming, and never writing over a result.
    again = Claude()
    ok("a second run has nothing to do, and exits 0", case.run("B", again) == 0 and not again.calls)
    target = case.out / "B" / "steps-1.json"
    target.unlink()
    (case.out / "B" / "steps-2.json").write_text('{"status": "ok", "kept": true}')
    again = Claude()
    ok("a run makes only what's missing",
       case.run("B", again) == 0 and len(again.calls) == 1 and prompt_of(again.calls[0])["id"] == "steps")
    ok("an existing result stays as it was", case.saved("B", "steps-2").get("kept") is True)
    try:
        runner.save(str(target), {"status": "new"})
        refused = False
    except FileExistsError:
        refused = True
    ok("save refuses to write over a result, and leaves no other file",
       refused and "new" not in target.read_text() and case.names("B") == expected)
    (case.out / "B" / "long.json").unlink()
    ok("--dry-run prints only what's missing",
       case.run("B", never, "--dry-run") == 0 and case.text.count("claude -p") == 15)

    # An interrupted run.
    case = Case()

    def stop(n, call):
        if n == 4:
            raise KeyboardInterrupt
        return answer()

    ok("an interrupted run exits 130 and keeps what it has", case.run("C", Claude(stop)) == 130 and len(case.names("C")) == 3)
    ok("the next run finishes it", case.run("C", Claude()) == 0 and len(case.names("C")) == 25)

    # Failed runs.
    failures = (
        ("a non-zero exit", answer(code=1)), ("an empty result", answer(result="  \n")),
        ("is_error", answer(is_error=True, error="the error text")), ("output that isn't JSON", (0, "oops", "")),
        ("no result", (0, '{"type": "result", "is_error": false}', "")), ("JSON that isn't an object", (0, "3", "")),
        ("a result that isn't text", answer(result=None)), ("a time limit", (None, "", "no reply in time")),
    )
    for name, bad_answer in failures:
        case = Case()
        claude = Claude(lambda n, call: bad_answer if n == 3 else answer())
        status = case.run("C", claude)
        failed = [n for n in case.names("C") if json.loads((case.out / "C" / n).read_text())["status"] == "failed"]
        ok("%s is a failed run, saved, with no second try" % name,
           status == 1 and len(failed) == 1 and len(claude.calls) == 39 and "1 failed" in case.text)
        again = Claude()
        ok("%s: the next run doesn't try it again, and still exits 1" % name,
           case.run("C", again) == 1 and not again.calls and "1 failed" in case.text and failed[0] in case.text)
    case = Case()
    case.run("C", Claude(lambda n, call: answer(code=7, stderr="oh no", error="the error text", is_error=True)))
    one = case.saved("C", "urgent-1")
    ok("a failed run has the error, the exit status, and stderr",
       one["error"] == "the error text" and one["exit"] == 7 and one["is_error"] is True and one["stderr"] == "oh no")
    ok("the number of failed runs is printed", "25 failed" in case.text)
    ok("a list of events is read for its result",
       runner.read_answer(0, json.dumps([{"type": "system"}, json.loads(answer()[1])]), "")["reply"].startswith("A reply"))

    # A long session that fails on its message 6.
    case = Case()
    sixth = DATA["long"]["messages"][5]
    claude = Claude(lambda n, call: answer(result="Half a reply.", is_error=True) if call["text"] == sixth else answer())
    status = case.run("C", claude)
    saved = case.saved("C", "long")
    ok("a failed message ends the long session as failed, with the replies so far",
       status == 1 and saved["status"] == "failed" and len(saved["replies"]) == 6 and len(claude.calls) == 30)
    ok("a failed long session has no final reply to grade", saved["reply"] == "" and saved["words"] == 0)

    # The settings folders.
    def setting(case, setup):
        return json.loads((case.home / setup / "settings.json").read_text())

    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    BUILTIN = {"cc-plugin-agents-md@builtin": False, "cc-plugin-easel@builtin": False}
    case = Case()
    case.run("A", Claude())
    folder = case.home / "A"
    settings = json.loads((folder / "settings.json").read_text())
    command = settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
    copy = folder / "hooks" / "plain-output-reminder.sh"
    ok("A has Concise and the one hook", settings["outputStyle"] == "Concise"
       and sorted(settings) == ["enabledPlugins", "hooks", "outputStyle", "skillOverrides"])
    ok("A's hook is the copy", command.strip("'\"") == str(copy) and copy.read_text() == case.hook.read_text()
       and copy.stat().st_mode & stat.S_IXUSR)
    ok("A has a copy of the rules", (folder / "rules" / "plain-output.md").read_text() == "some rules\n")
    for setup in "BC":
        case = Case()
        case.run(setup, Claude())
        folder = case.home / setup
        ok("%s has Concise, and no rules" % setup, setting(case, setup)
           == {"outputStyle": "Concise", "enabledPlugins": BUILTIN, "skillOverrides": {}} and not (folder / "rules").exists() and not (folder / "hooks").exists())

    # What was in the settings folder before: the other settings stay, and the plugins and skills are off.
    def signed_in(setup):
        case = Case()
        folder = case.home / setup
        write(folder / "settings.json", json.dumps({
            "theme": "dark", "outputStyle": "Other", "verbose": True, "hooks": {"Stop": []},
            "enabledPlugins": {"one@market": True, "two@market": False, "alpha@synced": True},
            "skillOverrides": {"mine": "on"}}))
        synced = folder / "plugins" / "synced" / "account_1"
        write(synced / "alpha" / ".claude-plugin" / "plugin.json", '{"name": "alpha"}')
        write(synced / "folder-name" / ".claude-plugin" / "plugin.json", '{"name": "beta"}')
        write(synced / "folder-name" / ".other-plugin" / "plugin.json", '{"name": "not-this"}')
        write(synced / "alpha.meta.json", "{}")
        write(folder / "plugins" / "synced" / "account_2" / "gamma" / ".claude-plugin" / "plugin.json", '{"name": "gamma"}')
        write(folder / "skills" / "synced" / "account_1" / "docs" / "SKILL.md", "text\n")
        write(folder / "skills" / "own" / "SKILL.md", "text\n")
        return case

    OFF = dict(BUILTIN, **{n: False for n in ("one@market", "two@market", "alpha@synced", "beta@synced", "gamma@synced")})
    SKILLS = {"anthropic-skills:docs": "off", "docs": "off", "own": "off", "mine": "off"}
    for setup in "ABC":
        case = signed_in(setup)
        before = (case.home / setup / "settings.json").read_text()
        case.run(setup, never, "--dry-run")
        listed = [line for line in case.text.splitlines() if line.startswith("# turns off")]
        ok("%s: --dry-run prints each plugin and skill that it turns off" % setup,
           listed == ["# turns off the plugin: " + n for n in sorted(OFF)] + ["# turns off the skill: " + n for n in sorted(SKILLS)])
        ok("%s: --dry-run doesn't change the settings" % setup, (case.home / setup / "settings.json").read_text() == before)
        case.run(setup, Claude())
        settings = setting(case, setup)
        ok("%s keeps the theme and the other settings" % setup, settings.get("theme") == "dark" and settings.get("verbose") is True
           and settings["outputStyle"] == "Concise")
        ok("%s turns every plugin off" % setup, settings.get("enabledPlugins") == OFF)
        ok("%s turns every skill off" % setup, settings.get("skillOverrides") == SKILLS)
        ok("%s has no other hook" % setup, list(settings.get("hooks", {})) == (["UserPromptSubmit"] if setup == "A" else []))
        (case.out / setup / "control-1.json").unlink()
        case.run(setup, Claude())
        ok("%s: a second run gives the same settings" % setup, setting(case, setup) == settings)

    # Refusals. Each exits 2 before any call, and writes nothing.
    def refuses(name, setup, change, word):
        case, claude = Case(), Claude()
        change(case)
        status = case.run(setup, claude)
        ok("refuses: " + name, status == 2 and not claude.calls and word in case.text and not case.names(setup)
           and not (case.home / setup / "settings.json").exists())

    for variable in ("PLAIN_OUTPUT_RULES", "PLAIN_OUTPUT_HOOK"):
        refuses("A with no " + variable, "A", lambda c: c.env.pop(variable), variable)
        refuses("A with an empty " + variable, "A", lambda c: c.env.update({variable: ""}), variable)
        refuses("A with %s on no file" % variable, "A", lambda c: c.env.update({variable: "/nonexistent/x"}), variable)
    case = Case()
    case.env.pop("PLAIN_OUTPUT_RULES")
    case.env.pop("PLAIN_OUTPUT_HOOK")
    ok("B and C don't need the variables", case.run("B", Claude()) == 0 and case.run("C", Claude()) == 0)

    def make(setup, name):
        def change(case):
            path = case.home / setup / name
            path.parent.mkdir(parents=True)
            path.write_text("other rules\n")
        return change

    for setup in "ABC":
        refuses("%s with a CLAUDE.md" % setup, setup, make(setup, "CLAUDE.md"), "CLAUDE.md")
        refuses("%s with another rule" % setup, setup, make(setup, "rules/other.md"), "other.md")
    refuses("B with A's rules", "B", make("B", "rules/plain-output.md"), "plain-output.md")

    def bad_file(setup, name, text):
        def change(case):
            write(case.home / setup / name, text)
        return change

    for name, text in (("settings.json", "{oops"), ("settings.json", "[]"), ("settings.json", '{"enabledPlugins": []}'),
                       ("plugins/synced/a/b/.claude-plugin/plugin.json", "{oops"),
                       ("plugins/synced/a/b/.claude-plugin/plugin.json", '{"name": ""}')):
        case, claude = Case(), Claude()
        bad_file("C", name, text)(case)
        ok("refuses: %s with %s" % (name, text), case.run("C", claude) == 2 and not claude.calls
           and "json" in case.text and (case.home / "C" / name).read_text() == text)
        ok("--dry-run refuses: %s with %s" % (name, text), case.run("C", claude, "--dry-run") == 2 and "json" in case.text)

    def real_home(case):
        case.home = case.base / ".claude"
        case.env["WORD_WRANGLER_TEST_HOME"] = str(case.home)

    refuses("a test home in ~/.claude", "C", real_home, ".claude")

    def linked_home(case):
        (case.base / ".claude").mkdir()
        case.home = case.base / "link"
        case.home.symlink_to(case.base / ".claude")
        case.env["WORD_WRANGLER_TEST_HOME"] = str(case.home)

    refuses("a link to ~/.claude", "C", linked_home, ".claude")
    case = Case()
    ok("refuses: no claude on the PATH", case.run("C", None) == 2 and "claude" in case.text and not case.names("C"))
finally:
    shutil.rmtree(BASE)
sys.exit(1 if bad else 0)

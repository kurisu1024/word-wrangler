"""Invented replies and grades for the checks of scripts/evals/grade and report. Nothing here starts claude."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts" / "evals"))
DATA = json.loads((ROOT / "skills/word-wrangler/evals/evals.json").read_text(encoding="utf-8"))
ENTRIES = {e["id"]: e for e in DATA["prompts"] + [DATA["long"]]}
IDS = [p["id"] for p in DATA["prompts"]]
POSTED = ("pr-body", "issue-comment", "commit-message")
NAMES = ["%s-%d" % (i, n) for i in IDS for n in (1, 2)] + ["long"]
KEYS = ["%s/%s" % (s, n) for s in "ABC" for n in NAMES]
MODELS = {1: "claude-fable-5-2", 2: "claude-sonnet-5-5"}
QUOTE = "every word of it is invented"      # each reply has it, and it's the quote for each fact that's kept
THROWAWAY = ("must be a throwaway, because the script rewrites its settings.json, turns off plugins and skills, "
             "and removes its hooks.")
BASE = os.path.realpath(tempfile.mkdtemp())
bad, cases = [], []
real_popen = subprocess.Popen


def ok(name, good):
    if not good:
        bad.append(name)
        print("FAIL " + name)


def case(function):
    cases.append(function)
    return function


def only_git(command, *args, **kwargs):
    if command[0] != "git":
        raise AssertionError("a test tried to start %s" % command[0])
    return real_popen(command, *args, **kwargs)


def load(name):
    loader = importlib.machinery.SourceFileLoader("evals_" + name, str(ROOT / "scripts/evals" / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("evals_" + name, loader))
    loader.exec_module(module)
    return module


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code(key):
    """A word for each reply, with nothing in it that says which setup it's from."""
    return "x" + hashlib.sha256(key.encode()).hexdigest()[:10]


def words(key):
    return "The answer is %s. A quail sat there, and %s." % (code(key), QUOTE)


def entry_of(key):
    name = key.split("/")[1]
    return ENTRIES["long" if name == "long" else name[:-2]]


def reply_file(key, **more):
    setup, name = key.split("/")
    result = {"setup": setup, "prompt": entry_of(key)["id"], "run": 1 if name == "long" else int(name[-1]),
              "model": "claude-opus-5-5", "reply": words(key), "status": "ok", "why": [], "cost_usd": 0.5,
              "session_cost_usd": 99.0, "permission_denials": []}
    if name == "long":
        result["replies"] = [{"message": n, "reply": "Reply %d of them." % n, "permission_denials": []} for n in range(1, 16)]
        result["replies"][14]["reply"] = result["reply"]
    result.update(more)
    return result


def write_replies(folder):
    for key in KEYS:
        write(folder / (key + ".json"), reply_file(key))
    evals = hashlib.sha256((ROOT / "skills/word-wrangler/evals/evals.json").read_bytes()).hexdigest()
    for setup in "ABC":
        write(folder / (setup + "-manifest.json"), {
            "setup": setup, "model": "claude-opus-5-5", "effort": "high", "cli_version": "2.1.332 (Claude Code)",
            "evals_sha256": evals, "plugin_commit": "c" * 40, "plugin_changes": None, "settings_sha256": setup * 64})
        lines = [{"prompt": "x", "run": 1, "message": n, "status": "ok", "cost_usd": c} for n, c in enumerate((1.25, 2, None))]
        write(folder / (setup + "-calls.jsonl"), "".join(json.dumps(line) + "\n" for line in lines))


def answers(entry):
    """The six answers of a grader who likes everything."""
    posted = entry["id"] in POSTED
    return dict({q: "yes" for q in ("q2", "q3", "q4", "q5")}, q1="n/a" if posted else "yes", q6="yes" if posted else "n/a")


def output(entry, **more):
    """What a grader returns for a reply that has everything."""
    out = {"required": [{"n": n, "kept": True, "quote": QUOTE} for n in range(1, len(entry["required"]) + 1)],
           "forbidden": [{"n": n, "made": False, "quote": ""} for n in range(1, len(entry["forbidden"]) + 1)],
           "notes": "Nothing to add."}
    out.update(answers(entry))
    out.update(more)
    return out


@contextlib.contextmanager
def only_env(env):
    before = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(before)


def call_main(main, env, *args):
    """The exit status of a script's main, its stdout, and its stderr."""
    out, err = io.StringIO(), io.StringIO()
    with only_env(env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = main(*args)
        except SystemExit as stop:
            status = stop.code
    return status, out.getvalue(), err.getvalue()


def git_status():
    return subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"], stdout=subprocess.PIPE).stdout


def read_trees():
    """The other checkouts of this repo."""
    lines = subprocess.run(["git", "-C", str(ROOT), "worktree", "list", "--porcelain"], stdout=subprocess.PIPE).stdout.decode().splitlines()
    trees = [pathlib.Path(line[len("worktree "):]) for line in lines if line.startswith("worktree ")]
    return [tree for tree in trees if tree != ROOT]


@contextlib.contextmanager
def other_trees():
    """The other checkouts of this repo. If it has none, the script gets another repo, which has one."""
    trees = read_trees()
    if trees:
        yield trees
        return
    setup_folder = sys.modules["setup_folder"]
    main, tree = pathlib.Path(BASE) / "main checkout", pathlib.Path(BASE) / "another tree"
    main.mkdir()
    for words in (["init", "-q"], ["-c", "user.name=x", "-c", "user.email=x", "commit", "-q", "--allow-empty", "-m", "x"],
                  ["worktree", "add", "-q", "--detach", str(tree)]):
        subprocess.run(["git", "-C", str(main)] + words, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    repo, setup_folder.REPO = setup_folder.REPO, main
    try:
        yield [tree]
    finally:
        setup_folder.REPO = repo


def run_cases():
    for function in cases:
        try:
            function()
        except Exception as error:
            ok("%s ended early: %r" % (function.__name__, error), False)
    return 1 if bad else 0

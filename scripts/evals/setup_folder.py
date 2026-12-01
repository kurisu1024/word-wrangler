"""The settings folder of a setup: what's refused, what's turned off, and what's written.

A: the plain-output rules, copied from the files that $PLAIN_OUTPUT_RULES and
$PLAIN_OUTPUT_HOOK name. B: the plugin in this repo. C: no style rules.
"""
import contextlib
import fcntl
import functools
import hashlib
import json
import os
import pathlib
import shlex
import subprocess
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[2]
FIXED = {"outputStyle": "Concise", "disableBundledSkills": True,
         "syncClaudeAiPlugins": False, "syncClaudeAiSkills": False}
BUILTIN = ("cc-plugin-agents-md@builtin", "cc-plugin-easel@builtin")
# Settings that would change the replies, or let a run read more than its folder.
REFUSED_KEYS = ("disableAllHooks", "env", "permissions", "model", "effortLevel", "alwaysThinkingEnabled",
                "claudeMdExcludes", "modelSettings", "systemPrompt")
REFUSED_FOLDERS = ("rules", "output-styles", "commands", "agents")
RULES = "rules/plain-output.md"
HOOK = "hooks/plain-output-reminder.sh"
HASHED = {RULES: "rules_sha256", HOOK: "hook_sha256"}


class Refused(Exception):
    """The setup can't be used. Nothing was started."""


# --- where things are --------------------------------------------------------

def test_home():
    home = os.environ.get("WORD_WRANGLER_TEST_HOME") or "~/.word-wrangler-test"
    return pathlib.Path(os.path.abspath(os.path.expanduser(home)))


def config_dir(setup):
    return test_home() / setup


def inside(path, root):
    """Whether the path, with its links followed, is the root or is in it."""
    real = pathlib.Path(os.path.realpath(str(path)))
    return any(p.exists() and root.exists() and p.samefile(root) for p in [real] + list(real.parents)) or \
        pathlib.Path(os.path.realpath(str(root))) in [real] + list(real.parents)


def git(repo, *words, **variables):
    """The output of a git command that reads."""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", **variables)
    try:
        return subprocess.run(["git", "-C", str(repo)] + list(words), check=True, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise Refused("git %s failed in %s: %s" % (" ".join(words), repo, error))


@functools.lru_cache(maxsize=None)
def worktrees(repo):
    """Every checkout of the repo."""
    lines = git(repo, "worktree", "list", "--porcelain").decode(errors="replace").splitlines()
    return [repo] + [pathlib.Path(line[len("worktree "):]) for line in lines if line.startswith("worktree ")]


def check_place(path, what):
    for tree in worktrees(REPO):
        if inside(path, tree):
            raise Refused("%s is in this repo, which is public: %s" % (what, path))
    if inside(path, pathlib.Path(os.path.expanduser("~/.claude"))):
        raise Refused("%s is in ~/.claude, which the evals never change: %s" % (what, path))
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    if config and inside(path, pathlib.Path(os.path.abspath(os.path.expanduser(config)))):
        raise Refused("%s is in the folder that CLAUDE_CONFIG_DIR names, which the evals never change: %s" % (what, path))


def check_out_place(out):
    check_place(out, "--out")
    if inside(out, test_home()):
        raise Refused("--out is the test home, or is in it: %s" % out)


def temp_dir(out):
    """Where the working folders go. The same folder is the program's TMPDIR."""
    path = os.path.abspath(os.environ.get("TMPDIR") or "/tmp")
    check_place(path, "TMPDIR")
    for place, what in ((out, "--out"), (test_home(), "the test home")):
        if inside(path, place):
            raise Refused("TMPDIR is %s, or is in it: %s" % (what, path))
    if not os.path.isdir(path):
        raise Refused("TMPDIR isn't a folder: %s" % path)
    return os.path.realpath(path)


# --- reading -----------------------------------------------------------------

def read_object(path):
    """The JSON object in a file, or an empty one if there's no file."""
    if not path.exists():
        return {}
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise Refused("%s can't be read: %s" % (path, error))
    if not isinstance(found, dict):
        raise Refused("%s isn't a JSON object" % path)
    return found


def check_folder(setup, folder):
    """Refuse links, and anything in the folder that would change the replies."""
    for name in ("", "settings.json", "rules", RULES, "hooks", HOOK):
        path = folder / name
        if path.is_symlink():
            raise Refused("%s is a link, and the runner doesn't write through links" % path)
        if name in ("", "rules", "hooks") and path.exists() and not path.is_dir():
            raise Refused("%s isn't a folder" % path)
    found = [folder / "CLAUDE.md"]
    for name in REFUSED_FOLDERS:
        found += [p for p in (folder / name).rglob("*") if p.is_symlink() or not p.is_dir()]
    for path in found:
        if os.path.lexists(str(path)) and not (setup == "A" and path == folder / RULES):
            raise Refused("%s would change the replies, so move it away" % path)


def synced(folder, pattern):
    """What the account synced to the folder, without what's in hidden folders such as .trash."""
    root = folder.joinpath(*pattern[0])
    return [p for p in root.glob(pattern[1]) if not any(part.startswith(".") for part in p.relative_to(root).parts[:2])]


def read_settings(folder):
    """The folder's settings, with the fixed ones set, and with its plugins and skills turned off."""
    path = folder / "settings.json"
    settings = read_object(path)
    for key in REFUSED_KEYS:
        if key in settings:
            raise Refused("%s in %s would change the replies, so take it out" % (key, path))
    for key in ("enabledPlugins", "skillOverrides"):
        if not isinstance(settings.setdefault(key, {}), dict):
            raise Refused("%s in %s isn't a JSON object" % (key, path))
    plugins = set(settings["enabledPlugins"]) | set(BUILTIN)
    for manifest in synced(folder, (("plugins", "synced"), "*/*/.claude-plugin/plugin.json")):
        name = read_object(manifest).get("name")
        if not (isinstance(name, str) and name):
            raise Refused("%s has no name, so its plugin can't be turned off" % manifest)
        plugins.add(name + "@synced")
    skills = set(settings["skillOverrides"])
    skills.update(p.parent.name for p in folder.glob("skills/*/SKILL.md"))
    for skill in synced(folder, (("skills", "synced"), "*/*/SKILL.md")):
        skills.update((skill.parent.name, "anthropic-skills:" + skill.parent.name))
    settings.update(FIXED)
    settings["enabledPlugins"] = {name: False for name in sorted(plugins)}
    settings["skillOverrides"] = {name: "off" for name in sorted(skills)}
    settings.pop("hooks", None)
    return settings


def read_source(variable):
    path = os.environ.get(variable, "")
    if not path:
        raise Refused("setup A needs %s, the path of a file, and it isn't set" % variable)
    try:
        return pathlib.Path(path).read_bytes()
    except OSError as error:
        raise Refused("setup A needs %s, and its file can't be read: %s" % (variable, error))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def settings_sha256(settings):
    return sha256(json.dumps(settings, sort_keys=True).encode())


@contextlib.contextmanager
def lock(path, what, shared=False):
    """Hold a lock file, or refuse to go on."""
    try:
        handle = os.open(str(path), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError as error:
        raise Refused("the lock can't be used: %s" % error)
    try:
        try:
            fcntl.flock(handle, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except OSError:
            raise Refused("another run is using %s" % what)
        yield
    finally:
        os.close(handle)


class SetupFolder:
    """A checked settings folder. Nothing is written until write()."""

    def __init__(self, setup, folder=None):
        self.setup, self.folder = setup, folder or config_dir(setup)
        check_place(test_home(), "the test home")
        check_place(self.folder, "the settings folder")
        check_folder(setup, self.folder)
        self.settings = read_settings(self.folder)
        self.copies = {}

    def read_sources(self):
        """Read what A copies. The manifest has the hashes of the same bytes."""
        if self.setup == "A":
            self.copies = {RULES: read_source("PLAIN_OUTPUT_RULES"), HOOK: read_source("PLAIN_OUTPUT_HOOK")}
            command = {"type": "command", "command": shlex.quote(str(self.folder / HOOK))}
            self.settings["hooks"] = {"UserPromptSubmit": [{"hooks": [command]}]}

    def hashes(self):
        """What the manifest says about the folder, from what write() writes."""
        found = {HASHED[name]: sha256(data) for name, data in self.copies.items()}
        found["settings_sha256"] = settings_sha256(self.settings)
        return found

    def hashes_now(self):
        """The same, from what's in the folder now. A file that's gone has None."""
        found = dict.fromkeys(self.hashes())
        with contextlib.suppress(OSError, ValueError):
            found["settings_sha256"] = settings_sha256(json.loads((self.folder / "settings.json").read_text(encoding="utf-8")))
        for name in self.copies:
            with contextlib.suppress(OSError):
                found[HASHED[name]] = sha256((self.folder / name).read_bytes())
        return found

    def print_changes(self):
        for name in FIXED:
            print("# sets: %s = %s" % (name, json.dumps(self.settings[name])))
        for name in self.settings["enabledPlugins"]:
            print("# turns off the plugin: %s" % name)
        for name in self.settings["skillOverrides"]:
            print("# turns off the skill: %s" % name)
        print("# removes: hooks")

    @contextlib.contextmanager
    def locked(self, shared=False):
        """Hold the setup's lock, so that two runs can't use one settings folder.

        The two graders can share one. They keep a run out, and a run keeps them out.
        """
        try:
            self.folder.parent.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise Refused("the test home can't be used: %s" % error)
        with lock(self.folder.parent / (self.folder.name + ".lock"), "setup %s" % self.setup, shared):
            yield

    def make_folder(self):
        try:
            self.folder.mkdir(mode=0o700, exist_ok=True)
        except OSError as error:
            raise Refused("the settings folder can't be made: %s" % error)

    def write(self):
        files = dict(self.copies)
        files["settings.json"] = (json.dumps(self.settings, indent=2) + "\n").encode()
        for name, data in files.items():
            path = self.folder / name
            path.parent.mkdir(mode=0o700, exist_ok=True)
            handle, part = tempfile.mkstemp(dir=str(path.parent), prefix=".part-")
            with os.fdopen(handle, "wb") as out:
                out.write(data)
            os.chmod(part, 0o700 if name == HOOK else 0o600)
            os.replace(part, str(path))

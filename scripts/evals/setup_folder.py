"""The settings folder of a setup: what's refused, what's turned off, and what's written.

A: the plain-output rules, copied from the files that $PLAIN_OUTPUT_RULES and
$PLAIN_OUTPUT_HOOK name. B: the plugin in this repo. C: no style rules.
"""
import contextlib
import fcntl
import hashlib
import json
import os
import pathlib
import shlex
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


def check_place(path, what):
    if inside(path, REPO):
        raise Refused("%s is in this repo, which is public: %s" % (what, path))
    if inside(path, pathlib.Path(os.path.expanduser("~/.claude"))):
        raise Refused("%s is in ~/.claude, which the evals never change: %s" % (what, path))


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


class SetupFolder:
    """A checked settings folder. Nothing is written until write()."""

    def __init__(self, setup):
        self.setup, self.folder = setup, config_dir(setup)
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
        names = {RULES: "rules_sha256", HOOK: "hook_sha256"}
        return {names[name]: hashlib.sha256(data).hexdigest() for name, data in self.copies.items()}

    def print_changes(self):
        for name in FIXED:
            print("# sets: %s = %s" % (name, json.dumps(self.settings[name])))
        for name in self.settings["enabledPlugins"]:
            print("# turns off the plugin: %s" % name)
        for name in self.settings["skillOverrides"]:
            print("# turns off the skill: %s" % name)

    @contextlib.contextmanager
    def locked(self):
        """Hold the setup's lock, so that two runs can't use one settings folder."""
        try:
            self.folder.parent.mkdir(parents=True, exist_ok=True)
            path = str(self.folder.parent / (self.setup + ".lock"))
            handle = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        except OSError as error:
            raise Refused("the test home can't be used: %s" % error)
        try:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise Refused("another run is using setup %s" % self.setup)
            yield
        finally:
            os.close(handle)

    def write(self):
        files = dict(self.copies)
        files["settings.json"] = (json.dumps(self.settings, indent=2) + "\n").encode()
        for name, data in files.items():
            path = self.folder / name
            self.folder.mkdir(mode=0o700, exist_ok=True)
            path.parent.mkdir(mode=0o700, exist_ok=True)
            handle, part = tempfile.mkstemp(dir=str(path.parent), prefix=".part-")
            with os.fdopen(handle, "wb") as out:
                out.write(data)
            os.chmod(part, 0o700 if name == HOOK else 0o600)
            os.replace(part, str(path))

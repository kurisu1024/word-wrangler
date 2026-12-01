"""One call of claude: its command, its environment, and what its output says."""
import contextlib
import json
import os
import re
import signal
import subprocess

from setup_folder import REPO, Refused, config_dir

MODEL = "claude-opus-5-5"
EFFORT = "high"
READING = "Read,Glob,Grep"
TIME_LIMIT = 900                                 # seconds for one message
ALLOWED = re.compile(r"PATH|HOME|USER|TMPDIR|LANG|LC_\w+|SHELL|TERM")
TRACE = re.compile(r"CLAUDE_CODE_ENABLE_TELEMETRY|OTEL_\w+")
ACCOUNT_STATUS = (401, 403, 429, 529)
ACCOUNT_TEXT = re.compile(
    r"not logged in|run /login|invalid api key|authentication_error|oauth token (has )?(been )?(expired|revoked)"
    r"|usage limit|(hit|reached) your .{0,40}limit|credit balance|out of (extra )?usage"
    r"|connection error|unable to connect|fetch failed|socket hang up|request timed out"
    r"|ECONNREFUSED|ECONNRESET|ENOTFOUND|EAI_AGAIN|ETIMEDOUT", re.I)


def set_env(setup, folder=None):
    """The variables that the runner sets. folder is the settings folder, if it isn't the setup's own."""
    return {"CLAUDE_CONFIG_DIR": str(folder or config_dir(setup)), "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "DISABLE_AUTOUPDATER": "1"}


def whole_env(setup, trace=False, folder=None):
    """Everything that claude gets: the allowed variables, and the ones that the runner sets."""
    env = {k: v for k, v in os.environ.items() if ALLOWED.fullmatch(k) or (trace and TRACE.fullmatch(k))}
    env.update(set_env(setup, folder))
    return env


def command_for(setup, tools, session=(), model=MODEL):
    command = ["claude", "-p", "--model", model, "--effort", EFFORT, "--permission-mode", "default",
               "--setting-sources", "user", "--strict-mcp-config", "--output-format", "json", "--tools", tools]
    if tools == "Skill":
        command += ["--allowedTools", "Skill"]
    if setup == "B":
        command += ["--plugin-dir", str(REPO)]
    return command + list(session)


def stop_group(child):
    """Stop a program, and everything that it started."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(child.pid, signal.SIGKILL)


def start_claude(command, env, cwd, text):
    """Run one command, with the prompt on stdin. Returns its exit status, stdout, and stderr."""
    try:
        child = subprocess.Popen(command, env=env, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, start_new_session=True)
    except OSError as error:
        raise Refused("claude can't be started: %s" % error)
    try:
        out, err = child.communicate(text.encode(), timeout=TIME_LIMIT)
        code = child.returncode
    except subprocess.TimeoutExpired:
        stop_group(child)
        out, err = child.communicate()
        code, err = None, err + b"\nno reply in %d seconds" % TIME_LIMIT
    except BaseException:
        stop_group(child)
        child.wait()
        raise
    return code, out.decode(errors="replace"), err.decode(errors="replace")


def cli_version(env):
    try:
        done = subprocess.run(["claude", "--version"], env=env, cwd="/", stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refused("claude --version didn't run: %s" % error)
    if done.returncode != 0 or not done.stdout.strip():
        raise Refused("claude --version failed")
    return done.stdout.decode(errors="replace").strip()


def result_of(stdout):
    """The result object in the output, or None."""
    try:
        out = json.loads(stdout)
    except ValueError:
        return None
    if isinstance(out, list):
        out = next((e for e in reversed(out) if isinstance(e, dict) and e.get("type") == "result"), None)
    return out if isinstance(out, dict) else None


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def own_share(out, before):
    """A call's own models and cost.

    In a session that goes on, the program's totals include the earlier calls. So the
    models are those whose usage changed, and the cost is how much the total went up.
    A total that's smaller than before started again. The program's own account of
    the call comes first, if it's there.
    """
    models, total = out.get("modelUsage"), number(out.get("total_cost_usd"))
    models = models if isinstance(models, dict) else {}
    before = before or {}
    earlier, last = before.get("session_models") or {}, before.get("session_cost_usd") or 0
    own = sorted(m for m in models if m not in earlier or models[m] != earlier[m])
    cost = total if total is None or total < last else total - last
    since = out.get("model_usage_since_last_result")
    if isinstance(since, dict):
        own = sorted(since)
        costs = [number(usage.get("costUSD")) if isinstance(usage, dict) else None for usage in since.values()]
        if costs and None not in costs:
            cost = sum(costs)
    return own, cost, models, total


def read_answer(code, stdout, stderr, session=None, before=None, model=MODEL):
    """What a result file says about one call.

    With a session ID, the reply must come from that session. before is the answer to
    the session's message before this one. The reply must come from model.
    """
    found = result_of(stdout)
    out = found or {}
    reply = out.get("result")
    reply = reply if isinstance(reply, str) else ""
    models, cost, session_models, session_cost = own_share(out, before)
    why = []
    if code != 0:
        why.append("the exit status is %s" % code)
    if found is None:
        why.append("the output isn't the JSON of a result")
    if out.get("is_error"):
        why.append("the result is an error")
    if not reply.strip():
        why.append("there's no reply")
    if model not in [re.sub(r"\[.*\]$", "", m) for m in models]:
        why.append("the reply isn't from %s" % model)
    if session and out.get("session_id") != session:
        why.append("the reply is from another session")
    return {
        "reply": reply, "words": len(reply.split()), "status": "failed" if why else "ok", "why": why, "exit": code,
        "is_error": out.get("is_error"), "subtype": out.get("subtype"), "error": out.get("error") or out.get("errors"),
        "api_error_status": out.get("api_error_status"), "session_id": out.get("session_id"),
        "cost_usd": cost, "session_cost_usd": session_cost, "session_models": session_models, "usage": out.get("usage"), "duration_ms": out.get("duration_ms"),
        "permission_denials": out.get("permission_denials"), "turns": out.get("num_turns"), "models_used": models,
        "stdout": stdout[-2000:] if found is None else "", "stderr": stderr.strip()[-2000:],
    }


def account_error(answer):
    """Whether a failed call says something about the account, and nothing about the prompt."""
    if answer["status"] != "failed":
        return False
    if answer["api_error_status"] in ACCOUNT_STATUS:
        return True
    failed = answer["exit"] != 0 or answer["is_error"]
    text = "\n".join([answer["reply"], answer["stderr"], answer["stdout"], str(answer["error"] or "")])
    return bool(failed and ACCOUNT_TEXT.search(text))

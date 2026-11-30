# PR 1 live check

Run on November 30, 2026, with the 0.1.0 plugin, in a separate settings folder. Every session was headless. The first message ran on Claude Code 2.1.329. Everything else ran on 2.1.332, because Claude Code updated itself during the check. The evidence is the raw request log of each session. The model was Sonnet.

| Check | Result |
| --- | --- |
| New session: message 1 has the full rules | Passed. It also has the reminder, because both hooks run on the first message. |
| Same session: message 2 has the reminder only | Passed. Message 2 ran in a new process that resumed the session. |
| A session that started without the plugin, after `/reload-plugins`: the next message has the full rules, and the one after has the reminder. The plugin was installed but disabled, then enabled, then `/reload-plugins` ran. | Passed, in one process that received several messages |
| After `/compact`: the full rules are back | Passed |
| Resumed session: the next message has the reminder | Passed |
| A general-purpose agent gets the subagent text | Passed |
| An Explore agent gets the subagent text | Passed |
| A custom agent that allows only one line keeps its format | Passed. The reply was one line in the required form. |
| A fork has the main session's text | Passed. It also gets the subagent text. |
| `full.md` is missing: the fallback arrives, and Claude tells the user | Passed |
| `reminder.md` is missing on a later message: the fallback arrives, and Claude tells the user | Passed |

These were not checked: the Claude desktop app, a session in the Terminal with a keyboard, a Plan agent, `web-fetch`, a real `/plugin install` in an open session, `/clear`, an install from GitHub, and a Mac without `jq`. The docs say that `web-fetch` doesn't run the plugin's hook.

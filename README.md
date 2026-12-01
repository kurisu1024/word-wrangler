# word-wrangler

word-wrangler is a Claude Code plugin that makes Claude's replies easier to read once and act on. It adds a short set of wording rules to each session. The rules are adapted from the Google developer documentation style guide.

A reply starts with the outcome. It names who does each action, and it uses plain words. It's meant never to drop a failure, a skipped step, a risk, or a question that blocks the work.

The 0.2.0 texts didn't pass the tests, and the texts since then haven't been tested. See [the results](docs/results/evals.md).

The plugin also ships a skill with all the rules and examples. Claude loads it before a PR body, an issue comment, a commit message, a document, or a saved report.

## Requirements

The plugin needs Bash, and `jq`, which macOS 15 and later include. Without `jq`, every message gets the fallback, and Claude says that word-wrangler didn't load.

It also uses `cksum`, which every Mac has. Without `cksum`, every message gets the full rules.

## Install

1. In Claude Code, add this repo as a marketplace: `/plugin marketplace add kurisu1024/word-wrangler`
2. Install the plugin: `/plugin install word-wrangler@word-wrangler`
3. Run `/reload-plugins` in an open session. The next message brings the full rules.

To try it from a local folder, run `/plugin marketplace add ./` from the repo root.

## Run the tests

From the repo root, run:

```bash
scripts/check
```

The script runs every executable `tests/*-test` file and exits with 1 if any of them fails. The tests need Bash, Python 3, and `jq`.

To test the rules on real replies, which needs a Claude account and costs money, use `run`, `grade`, and `report` in `scripts/evals`. The setup or `--home` folder must be a throwaway, because the script rewrites its `settings.json`, turns off plugins and skills, and removes its hooks.

To check one file, run `scripts/count <file>`. It reports long sentences, long paragraphs, semicolons, exclamation points, one-item lists, and words to avoid.

## Turn it off

Run `/plugin disable word-wrangler@word-wrangler`, and then `/reload-plugins`. To remove it, run `/plugin uninstall word-wrangler@word-wrangler`.

## Privacy

The hooks run on your computer and send nothing anywhere.

The plugin writes one small file for each session in its data folder. The file's name is the session ID, and the file holds only a checksum of the rules. When a later session starts, the plugin removes files older than 30 days.

Turning the plugin off doesn't remove text that's already in an open session.

## Credit

The wording rules are adapted from the [Google developer documentation style guide](https://developers.google.com/style). The guide's text is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The rules here are a short, edited summary of it, and they change what the guide says.

This project is not affiliated with Google, and Google doesn't endorse it.

## License

[MIT](LICENSE)

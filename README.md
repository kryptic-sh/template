# template

The GitHub template repository for new kryptic-sh projects. It holds the
organisation-wide repository rules (the marked block in [AGENTS.md](AGENTS.md))
and the files a new project starts with.

## Start a project

```sh
gh repo create kryptic-sh/<name> --template kryptic-sh/template --public --clone
```

Then, in the new repository:

- replace this README;
- replace the first paragraph and the "This project" section of `AGENTS.md`, and
  leave the marked block alone;
- delete `scripts/sync-agents.py` and `scripts/test_sync_agents.py`: the block
  is edited and synced from the template only;
- check the year and holder in `LICENSE`;
- add the first phase file under `docs/plan/` and list it in
  `docs/plan/00-index.md`;
- add the project's build files, CI workflows and `.gitignore` entries.

Settings, secrets and rulesets are not copied. Set settings and secrets on the
new repository, and apply the rulesets with `scripts/apply-rulesets.sh` from
[kryptic-sh/.github](https://github.com/kryptic-sh/.github), run in a checkout
of that repository:

```sh
scripts/apply-rulesets.sh --repo <name>          # dry run
scripts/apply-rulesets.sh --apply --repo <name>
```

It needs `jq` and `gh` signed in with admin access to the repository.

## Change the rules

GitHub copies template files once, when a repository is created, and does not
inherit `AGENTS.md` from the organisation's `.github` repository. So edit the
block in this repository's `AGENTS.md`, then push it into existing checkouts
with the sync script (`python` instead of `python3` on Windows):

```sh
python3 scripts/sync-agents.py --check ../infr ../hrdr   # list what differs
python3 scripts/sync-agents.py ../infr ../hrdr           # write
```

Each path is a repository root. The script replaces what is between the markers,
appends the block to an `AGENTS.md` without them, and creates the file where
there is none. Text outside the markers is left alone. Review each repository's
diff and commit it there.

## Test

```sh
python3 -m unittest discover -s scripts
```

## License

MIT. See [LICENSE](LICENSE).

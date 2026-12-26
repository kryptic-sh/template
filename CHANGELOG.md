# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- The shared Rust rules have every workspace root set a small dev profile,
  `debug = "line-tables-only"`, so dev and test builds write less to disk. The
  main root also drops dependencies' debug info. A repository gets the rule when
  `scripts/sync-agents.py` runs on it.
- The shared Rust rules put each imported item on its own line, formatted with
  the alias `cargo fmtv` (`--config imports_layout=Vertical`), so that adding an
  import changes one line. A repository switches with its own reformatting
  commit.
- The shared Rust rules have a file that needs more than about 20 items from one
  module import the module and qualify the names, in new code and touched files.
- The shared rules have a "Known issues" section: faults in compilers, linkers,
  drivers, operating systems, CI runners and dependencies that a repository
  meets but cannot fix go in its `docs/known-issues.md`.
- The shared rules have a "Pull requests" section, split by side: rules for both
  sides, for pull requests to our repositories, and for our own contributions
  elsewhere, where we merge only our own once a maintainer has approved them.

### Changed

- The shared rules name a plan `docs/plan/<kebab-name>.md`, without a number:
  the name is its id, and `docs/plan/README.md` gives the build order.

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- The shared Rust rules have every workspace root set a small dev profile,
  `debug = "line-tables-only"`, so dev and test builds write less to disk. A
  root whose members are the repository's crates also drops dependencies' debug
  info. A repository gets the rule when `scripts/sync-agents.py` runs on it.

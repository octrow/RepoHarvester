# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- `--max-total-mb N`: stop with an error, writing nothing, when the output would be larger than N MB.
- `--timeout SECONDS`: deadline for each git command (default 600).

### Fixed
- `git ls-files` has a deadline; on timeout the harvest stops instead of including git-ignored files.
- Credential files without an extension (`.npmrc`, `.netrc`, `.pypirc`, `.pgpass`, `.git-credentials`, `id_rsa` and other private SSH keys) are skipped by the `secrets` group.

## [0.3.2] - 2026-11-05

### Fixed
- `.DS_Store` is no longer skipped by the `system` group (#6).
- Python comment removal no longer misaligns rows with the tokenizer on `\f`, `\r` and `\u2028` (#4).

### Changed
- README is shorter and written in plain language, with the real output as the hero.
- Added a logic map, a findings plan and a sync test (docs and tests only).
- CI: bumped the GitHub Actions group (#2).

## [0.3.1] - 2026-10-16

### Fixed
- The log reports the same token total as the output header (it used to count the header too).

## [0.3.0] - 2026-10-16

### Added
- File list with per-file token estimates at the top of the output.
- `--include` / `--exclude-glob` to pick files by glob; the same fields in the GUI.
- `-o -` prints the result to stdout, ready for a pipe or the clipboard.
- `harvest_text()` returns the compiled text without writing files.

### Changed
- Output format: a `### Files: N, ~T tokens` list now precedes the file sections.

## [0.2.2] - 2026-10-16

### Added
- PyPI metadata: keywords, classifiers and project links (changelog, issues).
- Release workflow: a pushed `vX.Y.Z` tag publishes to PyPI (trusted publishing) and creates the GitHub release.
- Secret scanning (gitleaks) and workflow audit (zizmor) in CI, pre-commit config, Dependabot.

## [0.2.1] - 2026-10-16

### Added
- The GUI ships with the package: `uv tool install "repoharvester[gui]"`, then `repoharvester-gui`.

### Changed
- `gui.py` renamed to `repoharvester_gui.py`.

## [0.2.0] - 2026-10-16

First release on PyPI.

### Added
- Respects `.gitignore`: in a git repo only tracked and untracked-but-not-ignored files are harvested.
- Rough token estimate (~4 characters per token) in the log.
- GUI: shows git errors, cancellable clone, remembers settings in `~/.config/repoharvester/gui.json`.
- CI with ruff and pytest.

### Changed
- Python comments are removed with the tokenizer; string literals are kept in every language.
- Core rewritten as plain functions with a `HarvestOptions` parameter object; clone failures raise `CloneError`.

[Unreleased]: https://github.com/octrow/RepoHarvester/compare/v0.3.2...HEAD
[0.3.2]: https://github.com/octrow/RepoHarvester/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/octrow/RepoHarvester/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/octrow/RepoHarvester/compare/v0.2.2...v0.3.0
[0.2.2]: https://github.com/octrow/RepoHarvester/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/octrow/RepoHarvester/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/octrow/RepoHarvester/releases/tag/v0.2.0

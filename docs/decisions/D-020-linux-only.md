# D-020 — Linux only: the macOS CI job and Mac setup are dropped

**Status:** accepted by the owner, 2026-12-10.
**Replaces:** the macOS support added on 2026-11-23 (commit 4a716f0: Mac setup script,
macOS CI job, Makefile portability for GNU make 3.81).

## Context
The macOS CI job was added so the project would also work from the owner's MacBook. The
owner works on Linux (the Debian board machine). In the last 40 CI runs the Mac job passed
28 times, failed 3 times (all on the Fmax check that D-018 turned off) and was cancelled 5
times because GitHub had no Mac runner free, after waiting up to 15 minutes. It never caught
a Mac-only problem, and cells have matched Linux on every run. CI also ran every job twice,
once for the push and once for the pull request, on the same code.

## Decision
- CI runs on Linux (linux-x86_64) only. The macOS job is removed, and so is the darwin-arm64
  row of the on-demand `core-platforms` workflow.
- CI runs once per pull request, and again on main after a merge. A newer push to a pull
  request cancels the older run.
- `scripts/setup_macos.sh` and the Mac instructions are removed; the Makefile drops its
  macOS serial-port and `gtimeout` cases.
- Old darwin-arm64 rows in `results.csv`, `docs/process.md` and
  `docs/phase4/core_platforms.csv` stay as measured (old rows are never edited or dropped).

## Consequences
- Pull requests no longer wait on GitHub's Mac queue, and each commit is tested once.
- The Makefile may stop working with macOS's GNU make 3.81 without anyone noticing.

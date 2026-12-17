# Release and Versioning Policy

The project uses Semantic Versioning with a deliberate `0.x.y` phase.

## Rules

- `MAJOR.MINOR.PATCH` is the Git tag format: `v0.11.12`.
- `MINOR` increments for each completed milestone or grouped feature set.
- `PATCH` increments for fixes and maintenance without a milestone.
- `1.0.0` is reserved for the final validated delivery. It is not used while
  GUI/tray validation, final documentation, or release checks are pending.
- A hyphen denotes a pre-release (`v0.12.0-rc.1`), not a build number.
- Build metadata stays outside the Git tag. Release artifacts append
  `-build.<run>`; strict SemVer build metadata would be `+build.<run>`.
- Older milestone tags (`v0.3.0`–`v0.10.0`) are local only. GitHub also
  publishes `v0.2.0` and `v0.2.1`; the current line starts at `v0.11.0`.
  Push release tags explicitly, because `git push --tags` would trigger the
  release workflow for every old commit.

## Milestone tags

| Tag | Milestone |
| --- | --- |
| `v0.3.0` | M0 baseline |
| `v0.4.0` | M1 foundations |
| `v0.5.0` | M2 reconciliation |
| `v0.6.0` | M3 replication |
| `v0.7.0` | M4 election and failover |
| `v0.8.0` | M5 shares and notifications |
| `v0.9.0` | M6 daemon and GUI |
| `v0.10.0` | M7 server administration |
| `v0.11.0` | M8 delivery preparation |
| `v0.11.1` | M8 delivery fixes |
| `v0.11.2` | CI stability fixes |
| `v0.11.3` | Docker image fixes |
| `v0.11.4` | Self-contained setup, unified guide, offline kit fixes |
| `v0.11.5` | Linux builds on Ubuntu 22.04 (glibc 2.35) so bundles run on lab machines |
| `v0.11.6` | CI GLIBC guard and E2E cluster tests |
| `v0.11.7` | Shared cluster token fix, replication diagnostics and refreshed walkthrough |
| `v0.11.8` | Lab-friendly port blocks: `--base-port` 50000, three consecutive ports per node |
| `v0.11.9` | Cluster client CA trust and actionable TLS errors |
| `v0.11.10` | Config resolution, election safety, admin defaults, `doctor` and richer `status` |
| `v0.11.11` | Clean missing-config error and status defaults after multi-VM testing |
| `v0.11.12` | Desktop client daemon startup in frozen bundles |

`v1.0.0` will be created only after the final manual GUI/tray validation and
the final report review.

## Commands

```sh
python -c "import version; print(version.__version__)"
python -m unittest discover -s tests -v
python -m ruff check .
mkdocs build --strict
```

Publish only the current tag:

```sh
git push origin v0.11.12
```

Do not use `git push --tags` with the historical milestone tags. The release
workflow also checks that the pushed tag matches `version.py`.

Each release publishes six role bundles per build, the Compose package, the
offline kit (`CloudFS-Offline-<version>-linux-x64.zip`) and `SHA256SUMS`. The
kit is built in CI from the same source as the bundles.

# Contributing

Help the catalog by reporting a missing filament, checking a measurement against its source, improving a sheet reader, or fixing code and documentation. You do not need a printer, access to a maintainer's runner, or permission to publish a catalog.

## Report a data problem

Search the [open issues](https://github.com/prism3d-app/prism3d-filament-catalog/issues) and [catalog errata](ERRATA.md) first. If an issue already lists the problem, add the evidence there. Otherwise use the [catalog data form](https://github.com/prism3d-app/prism3d-filament-catalog/issues/new?template=data.yml).

- Give the exact maker, product, and variant. Include the color, diameter, or catalog ID if it helps distinguish the entry.
- State what the catalog shows, what it should show, and where you saw it. A short quote and a public source link are more useful than an uploaded PDF. For a measurement, include the unit, page or table, and any test direction or conditioning the source states.
- If you are adding a new source, identify its license and attribution requirements. Do not add data you do not have permission to share. See [how sources are chosen and credited](README.md#sources).

The catalog combines the Open Filament Database, OpenPrintTag, and makers' specifications. Tell us which source is wrong if you know. A catalog bug can be reported here; an upstream correction belongs with its source. Do not open a second report with an upstream project if one already exists.

## Changes that affect readers

Correcting a value or fixing a sheet reader stays here. Before changing the published schema, artifact identity or how readers interpret source credits, follow [Prism3D architecture review](https://github.com/prism3d-app/prism3d-architecture/blob/main/CONTRIBUTING.md#architecture-review). Use the [catalog walkthrough](https://github.com/prism3d-app/prism3d-architecture/blob/main/docs/catalog.md) to identify affected readers. Agree on how they will check the new format and reject incompatible data before publication. Link the decision and consumer checks in the PR.

## Run checks locally

Install [uv](https://docs.astral.sh/uv/) and a system Python 3.14 that links `libsqlite3` dynamically. DoltLite does not work with uv's standalone Python build. See [Reading sheets](README.md#reading-sheets) for setup and commands.

```sh
uv sync --locked
uv run --locked pytest tests/datasheets/test_targets.py
```

That example exercises the sheet target rules without collecting live data. For code changes, run the relevant tests plus `uv run --locked ruff format --check .`, `uv run --locked ruff check .`, and `uv run --locked mypy`. Use fixtures for regressions. If you need to try a command that writes a catalog, use disposable data outside your working changes.

## Open a pull request

1. For a behavior change or a data correction, agree on the scope in an issue first. Small documentation fixes can go straight to a PR.
2. Fork the repository, branch from the latest upstream `main`, and open a focused PR against `prism3d-app/prism3d-filament-catalog:main`.
3. Link the issue where applicable. Explain the change, cite any source evidence, and list the commands you ran and their results. Say what you could not run.

Do not edit `catalog.db` or `ERRATA.md`. The [collect workflow](README.md#collecting) generates both in its own PRs. A data contribution starts with evidence; once the correction is agreed on it may become an upstream change, a sheet link or decision in this repository, or a reader fix with a fixture.

Fork PR checks need maintainer approval. They run on GitHub-hosted runners without the collector's write credentials. Maintainers should complete the [fork CI rollout](docs/contributor-ci.md) before approving outside runs. Tests still measure coverage on forks; Codecov publication runs only on trusted branches and on `main`.

## Conduct, security, and licensing

Follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report suspected vulnerabilities through [the security policy](SECURITY.md), not a public issue. Do not include credentials, private catalog sources, or workshop data in a report or PR.

Code and documentation contributions use the repository's [MIT license](LICENSE). Data keeps its [source license and credit](README.md#license). Keep human co-author and data source credit. Do not add agent signatures or generation footers to PR descriptions or commit messages.

# Fork CI rollout

GitHub [requires approval for all outside collaborators](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/approve-runs-from-forks) before their fork workflows run. Anyone can still open a pull request. Leave the default Actions token read-only and keep the existing `check`, `verify`, `guard`, and `Check PR and commit attribution` requirements.

## What runs on forks

The required jobs in [CI](../.github/workflows/ci.yml) and [Attribution](../.github/workflows/attribution.yml) use GitHub-hosted runners. CI runs the tests with coverage and keeps the report as an artifact, but does not request a Codecov identity or upload coverage from a fork. Verification restores cached public sheets when available; collection saves the sheet cache. The uv cache is not saved by fork jobs. [Semgrep](../.github/workflows/semgrep.yml) runs the public Python and Actions rules when no platform token is available. Publication, bot merges, upstream submissions, and scheduled collection are separate from fork CI.

## Protect the self-hosted runner before approving a fork

The `aurora-catalog` runner can reach maintainer-only services. `runs-on` labels describe eligibility, not authorization, and workflow approval does not restrict which runner a workflow can request. Do not approve public fork runs until the public repository cannot schedule jobs on this runner.

Collection stays on GitHub-hosted runners in the public repository so verification can restore its sheet cache. Before cutting over, run `collect` in dry-run mode on a reviewed branch and verify that the hosted runner can fetch the required sources and run strict verification. A successful dry run creates no catalog PR and does not count as successful scheduled collection. Private triage and runner diagnostics move to the private operations repository; the operator must retire the prior public runner registration and verify the new scope before approving an outside workflow.

## Verify the rollout

After the workflow changes reach `main` and runner isolation has been verified:

1. Open a docs-only PR from an account without write access and confirm it waits for approval. Review the exact head and approve only the GitHub-hosted checks.
2. Verify `check`, `verify`, `guard`, and attribution succeed on that PR. Confirm the coverage artifact exists, the Codecov upload is skipped, and no private runner or publishing job was assigned.
3. Repeat for a small code PR or fixture change, then confirm a new outside push requires approval. Check that a same-repository code PR still uploads coverage. Do not dispatch collection or publication to test this.

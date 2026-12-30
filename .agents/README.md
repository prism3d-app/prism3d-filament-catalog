# Checkout setup

`setup` runs before Delta Cloud Runner tasks. It runs [`cloud-tools.sh`](cloud-tools.sh), which does nothing
anywhere else. On a Cloud Runner it installs uv, the Repowise CLI and a Python 3.14
built from source against the system libsqlite3, which DoltLite needs.

Downloads are pinned by SHA-256 and Debian packages by snapshot. Keep versions in step with CI. A failed install
only warns, so the thread still starts; rerun `.agents/setup` to retry.

Repowise runs locally without an API key. Its [wheel lock](repowise-requirements.txt)
targets Debian 12 x86-64 and system Python 3.11, separate from the catalog's
Python 3.14 environment. To update it, copy the reviewed
[Prism3D lock](https://github.com/prism3d-app/prism3d/blob/c390c28f0881b6845f00952f519f8d7cda03ce6d/.agents/repowise-requirements.txt)
from the new revision and update this link and the version in `AGENTS.md`.
Setup uses the checked-in copy, not a sibling checkout or a live branch.

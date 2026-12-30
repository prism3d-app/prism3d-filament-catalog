# Checkout setup

`setup` runs before Delta Cloud Runner tasks. It runs [`cloud-tools.sh`](cloud-tools.sh), which does nothing
anywhere else. On a Cloud Runner it installs uv and a Python 3.14 built from source against the system libsqlite3,
which DoltLite needs.

Downloads are pinned by SHA-256 and Debian packages by snapshot. Keep versions in step with CI. A failed install
only warns, so the thread still starts; rerun `.agents/setup` to retry.

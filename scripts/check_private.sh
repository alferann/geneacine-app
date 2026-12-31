#!/usr/bin/env bash
# Refuse what comes from the real family. Without option: what is about to be committed.
#   --history       everything ever committed, messages included
#   --push REMOTE   the same for what is about to be pushed, as git tells a hook
#   --message FILE  the message of a commit
#   --install       run it at each commit and each push
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Only the standard library: no environment to build before a commit.
PYTHONPATH="$ROOT/backend" exec python3 -m geneacine.check_private "$@"

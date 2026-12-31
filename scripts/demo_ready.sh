#!/usr/bin/env bash
# What the import does not give to the invented family: proofs and leads, what two
# searches found, and a password known to all. Never for a real tree.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
case "$(realpath -m "$GENEACINE_DATA")" in
  "$ROOT"/donnees/demo | /tmp/*) ;;
  *) echo "Not the invented family: $GENEACINE_DATA" >&2; exit 1 ;;
esac
uv run --project "$ROOT/backend" python "$ROOT/demo/add_proofs.py" "$GENEACINE_DATA"
uv run --project "$ROOT/backend" python "$ROOT/demo/add_research.py" "$GENEACINE_DATA"
uv run --project "$ROOT/backend" python - "$GENEACINE_DATA" <<'END'
import sys
from pathlib import Path

from geneacine.password import set_password

set_password(Path(sys.argv[1]), "famille fictive")
END
echo "Mot de passe de la démonstration : famille fictive"

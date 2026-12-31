"""`geneacine travailler` with an invented site, that can be killed at a chosen step.

    python -I work_with_site.py FOLDER [before|after STEP]

A step is what working.py notes on the line: `proposal` (what Claude brought), `copy`,
`opinions`, `lot`, `question`, or `end`.
"""

import os
import signal
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from desk_with_site import use_site  # noqa: E402

from geneacine import agents, working  # noqa: E402
from geneacine.cli import main  # noqa: E402


def name_step(said):
    if said.get("review"):
        return "opinions" if '"avis"' in said["review"] else "copy"
    if said.get("lot"):
        return "lot"
    return {"a_relire": "proposal", "finie": "end"}.get(said.get("state"))


def die_at(when, step):
    note, ask_user = working.Work.note, working.ask_user

    def dying(do, name):
        if (when, step) == ("before", name):
            os.kill(os.getpid(), signal.SIGKILL)
        done = do()
        if (when, step) == ("after", name):
            os.kill(os.getpid(), signal.SIGKILL)
        return done

    working.Work.note = lambda self, state, /, **said: dying(
        lambda: note(self, state, **said), name_step(said)
    )
    working.ask_user = lambda *given: dying(lambda: ask_user(*given), "question")


if __name__ == "__main__":
    agents.TICK = 0.05
    use_site(sys.argv[1])
    die_at(*sys.argv[2:] or ("", ""))
    sys.exit(main(["travailler"]))

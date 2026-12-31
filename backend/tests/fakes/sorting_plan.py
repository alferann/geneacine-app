"""What both answer when they are given events of the tree to sort."""

import json


def is_sort(shape):
    return "marquant" in json.dumps(shape)


def sort(plan, asked):
    """With `verdicts`, each text by its own words, whatever its number: "courant" for
    those that are not there."""
    if "verdicts" not in plan:
        return plan
    events = json.loads(asked[asked.index("{") :])["evenements"]
    said = plan["verdicts"]
    opinions = [
        {"numero": one["numero"], "avis": said.get(one["texte"], "courant")}
        for one in events
    ]
    return plan | {"answer": {"avis": opinions}}

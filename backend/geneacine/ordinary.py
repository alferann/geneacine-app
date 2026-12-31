"""What is grave, what stands out and what is in any life, in the words of the tree.

A model sorts them better, see sorting.py: this is for all that it has not sorted, or
that never leaves.

The sort of an event is written by hand in many trees, so it is read word by word. Under
an ordinary one, "Décès" or "Nationalité", what it says counts too: "fusillé comme
otage" is never lost there. No list knows every word: what is not known stands out under
a sort that is not ordinary, and stays in the chronology only under one that is.
"""

import re

from .places import plain

# What an event is, by these words or for a model.
GRAVE, STANDS_OUT, COMMON = VERDICTS = ("grave", "marquant", "courant")

# An event of these sorts, in the words of other programs. All its words must be here:
# "Mariage civil" is in any life, "Mariage annulé" is not. Always in the singular.
KINDS = {
    *("avis", "ban", "bapteme", "benediction", "ceremonie", "cimetiere", "communion"),
    *("confirmation", "copie"),
    *("contrat", "cremation", "deces", "declaration", "diplome", "domicile", "ecole"),
    *("enterrement", "etude", "famille", "fiancaille", "filiation", "foyer"),
    *("funeraille", "habitation", "heritage", "inhumation", "mariage", "menage"),
    *("metier", "mort", "naissance", "nationalite", "nationality", "noce", "nom"),
    *("obseque", "ondoiement", "parrain", "marraine", "partage", "prenom"),
    *("profession", "recensement", "religion", "remariage", "residence", "retraite"),
    *("scolarite", "sepulture", "signature", "succession", "surnom", "temoin"),
    *("testament", "tombe"),
    *("acte", "adresse", "certificat", "civil", "civile", "commentaire"),
    *("date", "document", "domiciliation", "eglise", "enfant", "etat", "extrait"),
    *("information", "lieu", "liste", "livret", "mairie", "matrimonial"),
    *("mention", "marginale", "note", "notarie", "nuptial", "nuptiale", "paroissial"),
    *("permis", "conduire", "photo", "photographie", "photographique", "population"),
    *("portrait", "premier"),
    *(
        "premiere",
        "publication",
        "registre",
        "religieuse",
        "religieux",
        "remarque",
        "renseignement",
    ),
    *("solennel", "solennelle", "source"),
}
# These say nothing by themselves, and what they are about does.
VAGUE = {"autre", "divers", "evenement", "fait", "inconnu", "anecdote", "vie"}
# What most people die of.
DEATHS = {
    *("age", "avance", "avancee", "cause", "causee", "connue", "courte", "deces"),
    *(
        "grand",
        "grande",
        "inconnue",
        "indeterminee",
        "longue",
        "maladie",
        "mort",
        "naturel",
    ),
    *("naturelle", "precisee", "senile", "senilite", "suite", "vieillesse", "vieux"),
    *("death", "natural", "old", "an", "annee"),
}
# What most people did for a living, or that they did nothing.
TRADES = {
    *("agricole", "agriculteur", "agricultrice", "artisan", "aubergiste", "berger"),
    *("bergere", "bonne", "boucher", "bouchere", "boulanger", "boulangere"),
    *("brassier", "bucheron", "cabaretier", "cabaretiere", "charpentier", "charretier"),
    *("charron", "chauffeur", "commercant", "commis", "comptable", "concierge"),
    *("cordonnier", "couturier", "couturiere", "couvreur", "cuisinier", "cuisiniere"),
    *("cultivateur", "cultivatrice", "domestique", "employe", "epicier", "epiciere"),
    *("exploitant", "fermier", "fermiere", "fileur", "fileuse", "forgeron"),
    *("infirmier", "infirmiere", "instituteur", "institutrice", "jardinier"),
    *("journalier", "journaliere", "laboureur", "laboureuse", "lingere", "macon"),
    *("manoeuvre", "manouvrier", "manouvriere", "marchand", "marechal"),
    *("mecanicien", "menager", "menagere", "menuisier", "metayer", "metayere"),
    *("meunier", "meuniere", "negociant", "ouvrier", "ouvriere", "paysan", "paysanne"),
    *("peintre", "professeur", "proprietaire", "rentier", "rentiere", "sabotier"),
    *("secretaire", "serrurier", "servante", "serviteur", "tailleur", "tisserand"),
    *("tisserande", "tisseur", "tisseuse", "travailleur", "valet", "vendeur"),
    *("vendeuse", "vigneron", "vigneronne"),
    *("aide", "ancien", "ancienne", "apprenti", "aucun", "aucune", "batiment", "bois"),
    *("bureau", "chambre", "champ", "chef", "commerce", "connu", "connue", "cultive"),
    *("eleve", "epouse", "etudiant", "etudiante", "famille", "femme", "ferme"),
    *("ferrant", "fille", "familial", "familiale", "foyer", "gage", "garcon", "grain"),
    *("habit", "inactif", "inactive", "indigent", "maison", "maitre", "maitresse"),
    *("mere", "metier", "neant", "occupation", "patron", "pere", "petit", "pierre"),
    *("profession", "propre", "retraite", "retraitee", "sans", "terre", "textile"),
    *("usine", "veuve", "vin"),
}
# Between these words.
LINKING = {
    *("a", "au", "aux", "ce", "cette", "d", "dans", "de", "des", "du", "en", "et"),
    *("l", "la", "le", "les", "n", "no", "of", "ou", "par", "pour", "sa", "son"),
    *("sur", "un", "une"),
}
# Where it was done says nothing of a trade.
WHERE = re.compile(r"(?<=\w) (?:a|au|aux|chez|dans|en)\b.*", re.DOTALL)
# What is grave wherever it is written: violence, justice, war, exile, slavery, misery,
# disasters and epidemics. The start of words, without their accents.
GRAVE_WORDS = re.compile(
    r"\b(?:abandonne|abjur|accident|affranchi|apatrid|asphyxi|assassin|attentat"
    r"|auschwitz|avalanche|bagn(?:es?\b|ard)|banni|bigam|bless(?:e|ure)|bombard|brule"
    r"|captif|captivite|cholera|clandestin|collabo|combat|concentration|condamn"
    r"|conscrit|decapit|decheance|dechu|deport|desert(?:eur|ion)|disparu|duel"
    r"|echafaud|ecras|ecrou|emeute|emigr|empoisonn|(?:em)?prison|enfant trouve"
    r"|engagee?s?\b|enleve|enrole de force|epidemi|esclav|execut(?!(?:eur|rice) test)"
    r"|exil|explos|expuls|famine|foudr|forcat|fusill"
    r"|galer(?:e|ien)|gazee?s?\b|genocid|gestapo|grippe espagnole|grisou|guerre"
    r"|guillotin|heresi|heretique|huguenot|incend|indignite nationale|inond"
    r"|insoumis|insurg|insurrection|internement|lepreu|lepre\b"
    r"|lynch|massacr|meurtr|milic|mutil|mutin|nazi"
    r"|naufrag|negrier|noyee?s?\b|noyade|orphelin|otage|parce que jui(?:f|ve)"
    r"|peste\b|pendue?s?\b|pendaison|persecut|pogrom|proces\b(?! verb)|proscri|rafle"
    r"|refugi|requisi|resistan|revolt|revolution|scorbut|seisme|sorci|spoli|suicid"
    r"|supplici|tornade|tortur|traite des|trahison|traitre|travaux forces"
    r"|tremblement de terre|tuee?s?\b|tuberculose|typhoide|typhus|variole|pour vol\b"
    r"|campagnes? d|champ d'honneur|camp d|au front\b|mort pour la france"
    r"|hors la loi|ile du diable)"
)
# What stands out too, and is not grave.
STRIKING = re.compile(
    r"\b(?:annule|batard|decor(?:e|ation)\b|divorc|legion d'honneur|medaille|miracul"
    r"|naturalis|posthume)"
)
# Neither the name of a street nor what became of a register is what happened there.
BESIDE = re.compile(
    r"\b(?:(?:allee|avenue|boulevard|impasse|place|quai|rue|square)s? (?:d|l)"
    r"|(?:acte|original|registre)s? (?:brule|detruit))[^,;.()]*"
)


def is_common(text: str, words: set[str]) -> bool:
    """Whether these words, and those that link them, are all that it says."""
    said = re.findall(r"[^\W\d_]+", plain(text))
    known = [
        one in LINKING or one in words or one.rstrip("sx") in words for one in said
    ]
    return bool(said) and all(known) and any(one not in LINKING for one in said)


def is_common_trade(text: str) -> bool:
    # "Employé au bagne" is no common one, for where it was done.
    return not is_striking(text) and is_common(WHERE.sub("", plain(text)), TRADES)


def is_grave(text: str) -> bool:
    # Without its accent, "interné" is also a doctor.
    return _says(GRAVE_WORDS, text) or "interné" in text.casefold()


def is_striking(text: str) -> bool:
    return is_grave(text) or _says(STRIKING, text)


def _says(words: re.Pattern, text: str) -> bool:
    return bool(words.search(BESIDE.sub(" ", plain(text))))

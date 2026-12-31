import pytest

from geneacine.dates import bounds, say, tell, year


def date(kind, start=None, stop=None, **more):
    said = {"kind": kind, "start": start, "stop": stop}
    return {name: value for name, value in said.items() if value} | more


@pytest.mark.parametrize(
    ("recorded", "first", "last"),
    [
        (date("exact", "1850"), "1850-01-01", "1850-12-31"),
        (date("exact", "1852-02"), "1852-02-01", "1852-02-29"),
        (date("exact", "1850-05-12"), "1850-05-12", "1850-05-12"),
        (date("before", "1850"), None, "1849-12-31"),
        (date("before", "1850-05-12"), None, "1850-05-11"),
        (date("after", "1850"), "1851-01-01", None),
        (date("from", "1850-05"), "1850-05-01", None),
        (date("to", "1850-05"), None, "1850-05-31"),
        (date("between", "1850-03", "1852"), "1850-03-01", "1852-12-31"),
        (date("span", "1850", "1850-03"), "1850-01-01", "1850-03-31"),
        (date("between", stop="1852"), None, "1852-12-31"),
        (date("about", "1850-05"), "1840-01-01", "1860-12-31"),
        (date("exact", "1850", quality="estimated"), "1840-01-01", "1860-12-31"),
        (date("before", "1850", quality="estimated"), None, "1859-12-31"),
        (date("exact", "1850", quality="calculated"), "1849-01-01", "1851-12-31"),
        # The battle of Hastings, the October revolution, a leap day only Julian.
        (date("exact", "1066-10-14", calendar="julian"), "1066-10-20", "1066-10-20"),
        (date("exact", "1917-10-25", calendar="julian"), "1917-11-07", "1917-11-07"),
        (date("exact", "1700-02-29", calendar="julian"), "1700-03-11", "1700-03-11"),
        (date("exact", "1700", calendar="julian"), "1700-01-11", "1701-01-11"),
        # 9 Thermidor, 18 Brumaire, the last day of a year of 366 days, a whole year.
        (
            date("exact", "0002-11-09", calendar="republican"),
            "1794-07-27",
            "1794-07-27",
        ),
        (
            date("exact", "0008-02-18", calendar="republican"),
            "1799-11-09",
            "1799-11-09",
        ),
        (
            date("exact", "0003-13-06", calendar="republican"),
            "1795-09-22",
            "1795-09-22",
        ),
        (date("exact", "0004", calendar="republican"), "1795-09-23", "1796-09-21"),
        # A year that began on 25 March: which of the two was meant is not known,
        # unless both were written.
        (
            date("exact", "1745-02-11", calendar="julian", newyear="Mar25"),
            "1744-01-01",
            "1746-12-31",
        ),
        (
            date(
                "exact", "1745-02-11", calendar="julian", newyear="Mar25", dualdated=1
            ),
            "1745-02-22",
            "1745-02-22",
        ),
        (date("exact", "5505-01-01", calendar="hebrew"), None, None),
        ({"kind": "text", "text": "à la Saint-Jean"}, None, None),
    ],
)
def test_the_days_a_date_allows(recorded, first, last):
    assert bounds(recorded) == (first, last)


@pytest.mark.parametrize(
    "recorded",
    [
        date("exact", "1850-02-30"),
        date("exact", "1850-13"),
        date("exact", "0000"),
        date("exact", "1700-02-29"),
        date("exact", "0002-13-06", calendar="republican"),
        date("between", "1852", "1850"),
    ],
)
def test_a_date_that_cannot_be_is_refused(recorded):
    with pytest.raises(ValueError):
        bounds(recorded)


@pytest.mark.parametrize(
    ("recorded", "said"),
    [
        (date("exact", "1850-05-12"), "1850"),
        (date("about", "1763"), "v. 1763"),
        (date("exact", "1763", quality="estimated"), "v. 1763"),
        (date("before", "1763-05"), "av. 1763"),
        (date("after", "0987"), "apr. 987"),
        (date("between", "1760", "1765-02"), "1760/1765"),
        (date("between", "1760-01", "1760-02"), "1760"),
        (date("between", stop="1852"), "1852"),
        # As the register says it, even when the year is already the next one for us.
        (date("exact", "1700-12-28", calendar="julian"), "1700"),
        (date("exact", "0002-11-09", calendar="republican"), "1794"),
        (date("about", "0002", calendar="republican"), "v. 1793/1794"),
        (date("exact", "0002-14-01", calendar="republican"), None),
        (date("exact", "5610", calendar="hebrew"), None),
        ({"kind": "text", "text": "sous le Directoire"}, None),
    ],
)
def test_the_year_for_the_user(recorded, said):
    assert year(recorded) == said


@pytest.mark.parametrize(
    ("recorded", "said"),
    [
        (date("exact", "1850-05-12"), "12 mai 1850"),
        (date("exact", "1850-03-01"), "1er mars 1850"),
        (date("exact", "0987-04"), "avril 987"),
        (date("about", "1763"), "vers 1763"),
        (date("about", "1763-02-05"), "vers le 5 février 1763"),
        (date("exact", "1763", quality="estimated"), "1763 (estimé)"),
        (date("before", "1763-05"), "avant mai 1763"),
        (date("to", "1763-05-02"), "jusqu’au 2 mai 1763"),
        (date("to", "1763"), "jusqu’en 1763"),
        (date("between", "1760", "1765-02-03"), "entre 1760 et le 3 février 1765"),
        (date("span", "1922-04", "1934"), "avril 1922 – 1934"),
        (date("between", stop="1852"), "jusqu’en 1852"),
        (date("span", "1852"), "depuis 1852"),
        (
            date("exact", "1700-12-28", calendar="julian"),
            "28 décembre 1700 (calendrier julien)",
        ),
        (
            date("exact", "0002-11-09", calendar="republican"),
            "9 thermidor an II (27 juillet 1794)",
        ),
        (
            date("about", "0002", calendar="republican"),
            "vers l’an II (1793/1794)",
        ),
        (
            date("between", "0002", "0003", calendar="republican"),
            "entre l’an II et l’an III (1793/1795)",
        ),
        (
            date("exact", "0003-13-02", calendar="republican"),
            "2e jour complémentaire an III (18 septembre 1795)",
        ),
        (date("exact", "5610-02", calendar="hebrew"), "5610-02 (calendrier hébraïque)"),
        (
            date("exact", "1745-02-11", calendar="julian", dualdated=True),
            "11 février 1744/1745 (calendrier julien)",
        ),
        (
            date("exact", "1744-02-11", newyear="Mar25"),
            "11 février 1744 (l’année ne commençait pas en janvier)",
        ),
        # Impossible, and shown as it was recorded.
        (date("exact", "1850-13"), "1850-13"),
        (date("exact", "1850-02-30"), "30 février 1850"),
        (
            date("exact", "0002-13-06", calendar="republican"),
            "6e jour complémentaire an II",
        ),
        (date("exact", "0002", calendar="republican"), "an II (1793/1794)"),
        (
            date("span", "0002", "0003", calendar="republican"),
            "an II – an III (1793/1795)",
        ),
        (date("exact"), ""),
        ({"kind": "text", "text": "sous le Directoire"}, "sous le Directoire"),
    ],
)
def test_the_whole_date_for_the_user(recorded, said):
    assert say(recorded) == said


@pytest.mark.parametrize(
    ("recorded", "said"),
    [
        (date("exact", "1850-05-12"), "le 12 mai 1850"),
        (date("exact", "1850-05-01"), "le 1er mai 1850"),
        (date("exact", "1850-05"), "en mai 1850"),
        (date("exact", "1850", quality="estimated"), "en 1850 (estimé)"),
        (date("about", "1763-02-05"), "vers le 5 février 1763"),
        (date("before", "1763"), "avant 1763"),
        (date("between", "1760", "1765-02-03"), "entre 1760 et le 3 février 1765"),
        (date("span", "1922-04", "1934"), "d’avril 1922 à 1934"),
        (date("span", "1922-04-01", "1934-03-02"), "du 1er avril 1922 au 2 mars 1934"),
        (date("span", "1922", "1934-03"), "de 1922 à mars 1934"),
        (date("span", "1922"), "depuis 1922"),
        (date("span", stop="1922"), "jusqu’en 1922"),
        (date("exact", "0002", calendar="republican"), "en l’an II (1793/1794)"),
        (
            date("exact", "0002-11-09", calendar="republican"),
            "le 9 thermidor an II (27 juillet 1794)",
        ),
        (
            date("span", "0002", "0003", calendar="republican"),
            "de l’an II à l’an III (1793/1795)",
        ),
        (date("exact"), ""),
        ({"kind": "text", "text": "sous le Directoire"}, "sous le Directoire"),
    ],
)
def test_the_date_inside_a_sentence(recorded, said):
    assert tell(recorded) == said

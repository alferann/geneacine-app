import { expect, test } from 'vitest'
import { captionOf, factsOf, isWaiting, landmarksOf, nameOf, nextSpot, onPage, piecesOf, readingOf, sayDoubt, sayLine, sayNoted, sayOthers, sayOwn, sayPage, sayStatus, spotsOf, stateOf, type Caption, type Line, type Reading } from './reading'

const plain = (said: string) => said.replaceAll('\u00a0', ' ')
/** In winter, Paris is one hour ahead. */
const NOON = new Date(Date.UTC(2027, 0, 12, 11))
const line = (text: string, ...doubts: [string, string][]): Line => ({
  text,
  translation: text,
  place: null,
  doubts: doubts.map(([read, other]) => ({ read, other })),
})
const reading = (more: Partial<Reading> = {}): Reading => ({
  id: 1,
  automatic: false,
  model: 'codex',
  found: null,
  missing: '',
  page: 1,
  part: [0, 0, 100, 100],
  state: 'attend',
  failures: 0,
  why: '',
  asked: '2027-01-10T09:00:00+00:00',
  read: null,
  same_file: true,
  language: '',
  acts: [],
  ...more,
})

const CAPTION: Caption = { title: 'Mariage', summary: 'Ils se marient.', reading: 1, page: 1, own: { title: null, summary: null } }

test('a reread, removal or replacement changes the facts even with the same title', () => {
  const page = reading({ state: 'lue', title: 'Mariage', facts: [{ title: 'Milicien', who: '', year: 0, context: '', status: 'membre', line: 0 }] })
  expect(factsOf([page])).not.toBe(factsOf([{ ...page, id: 2 }]))
  expect(factsOf([page])).not.toBe(factsOf([]))
  expect(factsOf([{ ...page, same_file: false }, { ...page, part: [0, 0, 50, 50] }, reading()])).toBe(factsOf([]))
  expect(factsOf([{ ...page, facts: [], left: [{ what: 'Un procès', why: 'Mal lu.', refused: false }] }])).not.toBe(factsOf([]))
})

test('the words of the user come before those of a model, an empty one too', () => {
  const own = (title: string | null, summary: string | null) => ({ ...CAPTION, own: { title, summary } })
  expect(captionOf(CAPTION)).toEqual({ title: 'Mariage', summary: 'Ils se marient.' })
  expect(captionOf(own('Le mien', null))).toEqual({ title: 'Le mien', summary: 'Ils se marient.' })
  expect(captionOf(own('', ''))).toEqual({ title: '', summary: '' })
  expect([own(null, null), own('a', null), own(null, 'b'), own('a', 'b'), own('', '')].map(sayOwn)).toEqual([
    '',
    'Titre écrit par vous',
    'Résumé écrit par vous',
    'Titre et résumé écrits par vous',
    '',
  ])
})

test('each landmark leads to its line, once for each act', () => {
  const at = (landmark: string, text: string, translation = '') => ({ ...line(text), translation, landmark })
  const acts = [
    { title: 'Mariage', lines: [line('en marge'), at('la date', 'Le huitiesme may', 'Le 8 mai'), at('La date', 'may'), at('la signature', 'Brisevent')] },
    // Made before the landmarks, or without any.
    { title: 'Liste', lines: [line('a'), at('', 'b')] },
    { title: 'Baptême', lines: [at('la date', 'Le neuf')] },
  ]
  expect(landmarksOf({ acts })).toEqual([
    {
      title: 'Mariage',
      landmarks: [
        { name: 'la date', line: 1, text: 'Le 8 mai' },
        { name: 'la signature', line: 3, text: 'Brisevent' },
      ],
    },
    { title: 'Baptême', landmarks: [{ name: 'la date', line: 6, text: 'Le neuf' }] },
  ])
})

test('one that waits says why, and until when', () => {
  const said = (more: Partial<Reading>, why?: 'quota' | 'absent', until = '2027-01-12T14:40:00+00:00') =>
    plain(stateOf(reading(more), { resting: why ? { until, why } : null, running: false }, NOON))
  expect(said({})).toContain('attend son tour')
  expect(said({}, 'quota')).toBe('Elle attend : Codex et Claude sont au repos, quota épuisé. Rien ne part jusqu’à 15 h 40.')
  expect(said({}, 'absent')).toContain('ni Codex ni Claude ne répond')
  // They rested, and it is over.
  expect(said({}, 'quota', '2027-01-12T10:00:00+00:00')).toContain('attend son tour')
  const failed = { failures: 1, why: 'Codex s’est arrêté sur une erreur.' }
  expect(said(failed)).toBe('Codex s’est arrêté sur une erreur. Elle sera réessayée d’ici quelques minutes, essai 2 sur 3.')
  expect(said({ ...failed, state: 'en_cours' }, 'quota')).toContain('Codex est en train de la lire')
  expect(said({ state: 'en_cours', model: 'claude' })).toContain('Claude est en train de la lire')
  // One that nobody asked for stops with the others.
  expect(said({ automatic: true })).toContain('en pause')
  expect(stateOf(reading({ ...failed, automatic: true }), { resting: null, running: true }, NOON)).toContain('après les autres pages')
  expect(said({ state: 'de_cote', why: 'Le fichier a changé.' })).toBe('Mise de côté. Le fichier a changé.')
  expect((['attend', 'en_cours', 'lue', 'de_cote'] as const).map((state) => isWaiting(reading({ state })))).toEqual([true, true, false, false])
})

test('what waits beside a reading is said in a few words, the worst first', () => {
  const quota = { until: '2027-01-12T14:40:00+00:00', why: 'quota' as const }
  const said = (others: Partial<Reading>[], resting: typeof quota | null = null) => plain(sayOthers(others.map(reading), { resting }, NOON))
  expect(said([{}])).toBe('1 autre demande sur ce document')
  expect(said([{}, { failures: 1 }])).toBe('2 autres demandes en attente, après un échec')
  expect(said([{}, { failures: 1 }], quota)).toBe('2 autres demandes en attente : Codex et Claude sont au repos, quota épuisé')
  expect(said([{}, { state: 'de_cote' }], quota)).toBe('1 demande mise de côté : voir pourquoi')
})

test('several readings are told apart', () => {
  const acts = [{ title: 'Mariage', lines: [line('a')] }, { title: 'Baptême', lines: [line('b')] }]
  const read = '2027-01-11T09:00:00+00:00'
  expect(plain(nameOf(reading({ acts, read, page: 2 }), 3, NOON))).toBe('Page 2 · Mariage, et 1 autre · lue le 11 janvier')
  expect(nameOf(reading({ read, found: 'illisible' }), 1, NOON)).toBe('Rien de lisible · lue le 11 janvier')
  expect(nameOf(reading({ read, found: 'vide', part: [0, 0, 50, 50] }), 1, NOON)).toBe('Rien d’écrit · une partie · lue le 11 janvier')
})

test('the reading follows the page that is shown, all of it before a part', () => {
  const [last, part, whole] = [reading({ id: 3, page: 3 }), reading({ id: 2, part: [0, 0, 50, 50] }), reading({ id: 1 })]
  expect(readingOf([last, part, whole], 1)).toBe(whole)
  expect(readingOf([last, part], 1)).toBe(part)
  expect(readingOf([last, part, whole], 2)).toBe(last)
})

test('only the visible page of the current file supplies its own summary and landmarks', () => {
  const one = reading({ page: 2, summary: 'Un acte.' })
  expect(onPage(one, 2)).toBe(one)
  expect(onPage(readingOf([one], 1), 1)).toBeNull()
  expect(onPage({ ...one, same_file: false }, 2)).toBeNull()
})

test('a page that is not read says why', () => {
  const caption = { ...CAPTION, outdated: false }
  const said = (more: object, page = 1) => sayPage({ resting: null, running: true, kept: null, removed: [2], caption, readings: [], ...more }, page)
  expect(said({})).toContain('toute seule')
  expect(said({ running: false })).toContain('en pause')
  expect(said({}, 2)).toContain('supprimé')
  expect(said({ kept: 'Ce document est confidentiel.' }, 2)).toBe('Ce document est confidentiel.')
})

test('the doubts are underlined where they are, and the others are said apart', () => {
  const cut = (...of: Parameters<typeof line>) => {
    const { pieces, apart } = piecesOf(line(...of))
    expect(pieces.map((one) => one.text).join('')).toBe(of[0])
    return [pieces.filter((one) => one.doubt !== null).map((one) => [one.text, one.doubt]), apart]
  }
  expect(cut('veuf de Zélie, le jour d’hier', ['hier', 'huy'], ['Zélie', 'Julie'])).toEqual([[['Zélie', 1], ['hier', 0]], []])
  // The word and not the middle of another one, wherever it is.
  const { pieces } = piecesOf(line('en l’année, l’an', ['an', 'un']))
  expect(pieces.map((one) => one.text)).toEqual(['en l’année, l’', 'an'])
  // The same word twice, one inside another, one that is not there, one that says nothing.
  expect(cut('né le né', ['né', 'ne'], ['né', 'nè'])).toEqual([[['né', 0], ['né', 1]], []])
  expect(cut('Jean Baptiste', ['Jean Baptiste', 'x'], ['Jean', 'y'], ['Paul', 'z'], ['', 'w'])).toEqual([[['Jean Baptiste', 0]], [1, 2, 3]])
  // Text, whatever it looks like.
  expect(cut('<b>a</b> (.*)', ['(.*)', ''])).toEqual([[['(.*)', 0]], []])
  expect(sayDoubt({ read: 'hier', other: 'huy' })).toBe('« hier », ou peut-être « huy »')
  expect(sayDoubt({ read: 'hier', other: '' })).toBe('« hier » : lecture incertaine')
})

test('from one doubt to the next, all of them, then the first again', () => {
  const spots = spotsOf([line('a'), line('b c', ['b', ''], ['c', '']), line('d'), line('e', ['e', ''])])
  let [at, doubt]: (number | null)[] = [null, null]
  const seen = Array.from({ length: 4 }, () => {
    const next = nextSpot(spots, at, doubt)!
    ;[at, doubt] = [next.line, next.doubt]
    return `${at}.${doubt}`
  })
  expect(seen).toEqual(['1.0', '1.1', '3.0', '1.0'])
  // From a line that was chosen: its own doubts first.
  expect(nextSpot(spots, 1, null)).toEqual({ line: 1, doubt: 0 })
  expect(nextSpot(spots, 2, null)).toEqual({ line: 3, doubt: 0 })
  expect(nextSpot([], 2, null)).toBeUndefined()
})

test('a line is heard with its translation once, and its doubts', () => {
  const same = line('Brisevent, curé', ['Brisevent', 'Boisevent'])
  expect(sayLine(same, 8, 19)).toBe('Ligne 9 sur 19. Brisevent, curé. « Brisevent », ou peut-être « Boisevent »')
  expect(sayLine({ ...line('muny'), translation: 'muni' }, 0, 2)).toBe('Ligne 1 sur 2. muny. En français : muni')
})

test('counts what was noted and what was left out, and tells a member from who was forced', () => {
  const fact = { title: 'Milicien', who: '', year: 0, context: '', status: 'membre', line: 0 } as const
  const left = { what: 'Un procès', why: 'Mal lu.', refused: false }
  expect(sayNoted([fact, fact], [left])).toBe('2\u00a0faits relevés, 1\u00a0fait écarté')
  expect(sayNoted([], [left, left])).toBe('2\u00a0faits écartés')
  const said = (['membre', 'volontaire', 'appele', 'force', 'non_dit'] as const).map(sayStatus)
  expect(new Set(said).size).toBe(5)
  expect(said[3]).toContain('incorporé de force')
  expect(sayStatus('sans_objet')).toBe('')
})

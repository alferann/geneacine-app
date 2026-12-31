import { expect, test } from 'vitest'
import {
  byCountry,
  chosen,
  gather,
  groupsOf,
  lookAt,
  nameGroups,
  namesWithRoom,
  neighbours,
  otherNames,
  peopleName,
  project,
  sayGroup,
  today,
  whatTheyDid,
  whereabouts,
  whoWasThere,
  yearsOf,
  type Atlas,
  type Happening,
  type Place,
} from './places'
import { spent } from '../spent'

const place = (id: string, latitude: number | null, longitude: number | null, said: Partial<Place> = {}): Place => ({
  id,
  label: `${id}, Limousin, France`,
  names: [],
  region: 'Limousin',
  country: 'France',
  latitude,
  longitude,
  approximate: false,
  wide: false,
  ...said,
})
const event = (at: number, year: number | null, people: number[], said: Partial<Happening> = {}): Happening => ({
  id: `E${at}-${year}`,
  place: at,
  type: 'Birth',
  date: year ? `${year}` : '',
  from: year ? `${year}-01-01` : null,
  to: year ? `${year}-12-31` : null,
  description: '',
  proof: 'sans_source',
  people: people.map((person) => ({ person, role: 'Primary' })),
  ...said,
})
const people = ['ada', 'bob', 'cleo', 'dan'].map((id) => ({ id, sex: 'U' as const, given: id, years: '' }))
const ALL = { since: null, until: null }

const atlas: Atlas = {
  people,
  places: [
    place('Bourg', 45.7, 1.38),
    place('Hameau', 45.71, 1.39),
    place('Port', 37.9, -8.6, { region: 'Alentejo', country: 'Portugal' }),
    place('Perdu', null, null),
  ],
  events: [
    event(0, 1850, [0, 1]),
    event(0, 1900, [0]),
    event(0, null, [2]),
    event(1, 1850, [1, 2]),
    event(2, 1850, [3], { proof: 'candidat' }),
    event(3, 1700, [3]),
  ],
}
const names = (spots: { place: Place }[]) => spots.map((one) => one.place.label.split(',')[0]).join(' ')

test('the people of a place are counted once each, and never those of a lead', () => {
  const [town, hamlet, port] = lookAt(atlas, ALL)
  expect(town.people.size).toBe(3)
  expect(hamlet.people.size).toBe(2)
  expect([port.people.size, port.events.length, port.leads.length]).toEqual([0, 0, 1])
})

test('a period filters events and people, and says what has no date', () => {
  const period = { since: 1880, until: 1950 }
  const spots = lookAt(atlas, period)
  expect([...spots[0].people]).toEqual([0])
  expect(spots[0].undated).toBe(1)
  expect(names(chosen(spots, period))).toBe('Bourg')
  // Without one, even a place where nothing is known to have happened is there.
  expect(chosen(lookAt({ ...atlas, events: [] }, ALL), ALL)).toHaveLength(4)
  // It may have been then.
  const vague = { ...atlas, events: [event(0, null, [0], { to: '1899-12-31' })] }
  expect(lookAt(vague, { since: 1880, until: 1890 })[0].events).toHaveLength(1)
  const open = { ...atlas, events: [event(0, null, [0], { from: '1601-01-01' })] }
  const [far] = lookAt(open, { since: 1850, until: 1900 })
  expect([far.people.size, far.undated]).toEqual([0, 1])
  // An undated lead is never counted among the undated events of a place.
  const undatedLead = { ...atlas, events: [event(0, null, [0], { proof: 'candidat' })] }
  expect(lookAt(undatedLead, period)[0].undated).toBe(0)
  // A reversed period keeps nothing, not even an event that spans it.
  const spanning = { ...atlas, events: [event(0, null, [0], { from: '1800-01-01', to: '1950-12-31' })] }
  expect(lookAt(spanning, { since: 1900, until: 1850 })[0].events).toHaveLength(0)
})

test('the years go from the first to the last date', () => {
  expect(yearsOf(atlas.events)).toEqual([1700, 1900])
  expect(yearsOf([{ from: null, to: '1799-12-31' }])).toEqual([1799, 1799])
  expect(yearsOf([{ from: null, to: null }])).toBeNull()
})

test('places are together from afar and apart when close, everybody once', () => {
  const spots = lookAt(atlas, ALL)
  const far = gather(spots, 3)
  expect(far.map((one) => [names(one.spots), one.people])).toEqual([
    ['Bourg Hameau', 3],
    ['Port', 0],
  ])
  expect(gather(spots, 12).map((one) => names(one.spots))).toEqual(['Bourg', 'Hameau', 'Port'])
  expect(neighbours(spots, 'Bourg')).toEqual([])
  const same = lookAt({ ...atlas, places: [atlas.places[0], place('Moulin', 45.7, 1.38), ...atlas.places.slice(2)] }, ALL)
  expect(names(neighbours(same, 'Moulin'))).toBe('Bourg')
})

test('nobody is lost in the groups of thousands of places, and it is fast', () => {
  const places = Array.from({ length: 5000 }, (_, i) => place(`P${i}`, 40 + ((i * 7919) % 1000) / 100, ((i * 104729) % 2000) / 100))
  const events = places.map((_, i) => event(i, 1850, [i]))
  const spots = lookAt({ people: [], places, events }, ALL)
  const start = spent()
  for (const zoom of [0, 4, 8, 12]) {
    const groups = gather(spots, zoom)
    expect(groups.reduce((sum, one) => sum + one.people, 0)).toBe(5000)
    const at = groups.map(({ main }) => project(main.place.latitude!, main.place.longitude!, zoom))
    const near = at.slice(0, 300).some((a, i) => at.slice(0, i).some((b) => Math.hypot(a[0] - b[0], a[1] - b[1]) < 46))
    expect(near).toBe(false)
  }
  expect(spent(start)).toBeLessThan(2000)
})

test('the map is a square, with the middle of the world in its middle', () => {
  expect(project(0, 0, 0)).toEqual([256, 256])
  expect(project(85.0511, 180, 0)[1]).toBeCloseTo(0, 0)
  expect(project(90, 0, 0)[1]).toBeGreaterThan(-1)
})

test('from afar a group has the name of the country, then of the region, then of a place', () => {
  const spots = lookAt(atlas, ALL).slice(0, 2)
  expect(nameGroups(gather(spots, 3), 3)).toEqual(['France'])
  expect(nameGroups(gather(spots, 6), 6)).toEqual(['Limousin'])
  expect(nameGroups(gather(spots, 9), 9)).toEqual(['Bourg + 1'])
  // Never twice the same: the second one says its place.
  const [group] = gather(spots, 3)
  expect(nameGroups([group, group], 3)).toEqual(['France', 'Bourg + 1'])
  const mixed = lookAt(atlas, ALL)
  expect(nameGroups([{ main: mixed[0], spots: [mixed[0], mixed[2]], people: 3 }], 3)).toEqual(['Bourg + 1'])
})

test('an approximate place is said to be one', () => {
  const [spot] = lookAt({ people, places: [place('Bourg', 45, 1, { approximate: true })], events: [event(0, 1850, [0])] }, ALL)
  const group = { main: spot, spots: [spot], people: 1 }
  expect(nameGroups([group], 9)).toEqual(['≈ Bourg'])
  expect(sayGroup(group, '≈ Bourg')).toBe('Bourg, 1 personne, emplacement approximatif')
})

test('what a badge says', () => {
  const [group, port] = gather(lookAt(atlas, ALL), 3)
  expect(sayGroup(group, 'France')).toBe('France, 3 personnes, 2 lieux')
  expect(sayGroup(group, 'Bourg + 1')).toBe('Bourg et 1 autre, 3 personnes, 2 lieux')
  expect(sayGroup(port, 'Port')).toBe('Port, seulement des pistes')
  expect(peopleName(0, 0)).toBe('personne')
})

test('a name is written only where nothing hides it', () => {
  const badge = (x: number, y: number) => ({ x, y, size: 28, name: 'Valbrume' })
  // Over the name of the first one, then over its badge.
  expect(namesWithRoom([badge(0, 0), badge(30, 0), badge(200, 0)])).toEqual([true, false, true])
  expect(namesWithRoom([badge(0, 0), badge(0, 25)])).toEqual([false, true])
})

test('the list starts with what the map cannot show', () => {
  const sections = byCountry(lookAt(atlas, ALL))
  expect(sections.map(({ name, spots }) => `${name} : ${names(spots)}`)).toEqual([
    'Pas sur la carte : Perdu',
    'France : Bourg Hameau',
    'Portugal : Port',
  ])
})

test('the names of the time, and where it is today', () => {
  const named = place('Bourg', 1, 1, {
    names: [
      { name: 'Bourg', language: '', date: '' },
      { name: 'Burg', language: 'de', date: '1871 – 1918' },
      { name: 'Bourg-Libre', language: '?!', date: '' },
    ],
  })
  expect(otherNames(named)).toEqual(['Burg (allemand, 1871 – 1918)', 'Bourg-Libre'])
  expect(whereabouts(named)).toBe('Limousin, France')
  expect(today(named)).toBe('')
  const before = place('Zerga', 1, 1, { label: 'Zerga, Algérie française, France', region: 'Oranais', country: 'Algérie' })
  expect(today(before)).toBe('Oranais, Algérie')
})

test('what somebody did there, and who was with them', () => {
  const [ada] = whoWasThere(atlas, [event(0, 1850, [0]), event(0, 1870, [0], { people: [{ person: 0, role: 'Witness' }] })])
  expect(whatTheyDid(ada)).toBe('Naissance 1850, Naissance 1870 (témoin)')
  expect(whatTheyDid({ ...ada, events: Array(6).fill(ada.events[0]) })).toMatch(/1850 et 2 autres$/)
  const wedding = event(0, 1850, [0, 1])
  wedding.people.push({ person: 2, role: 'Witness' })
  expect(groupsOf(atlas, wedding).map(([label, people]) => label + people.map(({ id }) => id).join(' '))).toEqual([
    'ada bob',
    'Témoin : cleo',
  ])
})

test('each person once, with all they did there', () => {
  const there = whoWasThere(atlas, lookAt(atlas, ALL)[0].events)
  expect(there.map((one) => [one.person.id, one.events.map(({ date }) => date).join(' ')])).toEqual([
    ['ada', '1850 1900'],
    ['bob', '1850'],
    ['cleo', ''],
  ])
})

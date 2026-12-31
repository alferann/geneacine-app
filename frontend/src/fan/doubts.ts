/** The doubtful links that cut the centre from the most ancestors: where to search first. */
import { fullName, holds, NAMELESS, of, PROOFS, type Link, type Person, type Proof, type Role } from '../ancestry'
import { count } from '../news/words'

export interface Doubt extends Link {
  /** The index of the child, whom only links that hold lead to. */
  child: number
  role: Role
  /** The ancestors that it separates from the centre, this parent included. */
  behind: number
  /** Those who would be linked at once, were it proved. */
  gain: number
}

const ROLES = ['father', 'mother'] as const

/** For the legend: all of them, even those that the fan does not draw. */
export function proofCounts(people: Person[], centre: number) {
  return {
    known: ancestorsOf(people, centre, () => true).size - 1,
    linked: ancestorsOf(people, centre, holds).size - 1,
  }
}

/**
 * The first doubtful link of each way up, the heaviest first. On the people, not on the
 * places of the fan: it does not draw them all, and somebody can have several.
 */
export function firstDoubts(people: Person[], centre: number): Doubt[] {
  const linked = ancestorsOf(people, centre, holds)
  const doubts: Doubt[] = []
  for (const child of linked) {
    for (const role of ROLES) {
      const link = people[child][role]
      if (!link || holds(link.proof) || linked.has(link.person)) continue
      const behind = ancestorsOf(people, link.person, () => true, linked).size
      const gain = ancestorsOf(people, link.person, holds, linked).size
      doubts.push({ ...link, child, role, behind, gain })
    }
  }
  // Those alike stay as they were found: the closest to the centre first.
  return doubts.sort((a, b) => b.behind - a.behind || b.gain - a.gain)
}

/** Somebody and all who are up from there, each once, without going through `known`. */
function ancestorsOf(people: Person[], from: number, follow: (proof: Proof) => boolean, known?: Set<number>): Set<number> {
  const found = new Set([from])
  // Those added on the way are gone through too.
  for (const one of found) {
    for (const role of ROLES) {
      const link = people[one][role]
      if (link && follow(link.proof) && !known?.has(link.person)) found.add(link.person)
    }
  }
  return found
}

export function parentOf({ role, adopted }: Pick<Doubt, 'role' | 'adopted'>): string {
  if (role === 'father') return adopted ? 'père adoptif' : 'père'
  return adopted ? 'mère adoptive' : 'mère'
}

/** "Le père de Mélanie Quatrevignes (1846 – 1902) : Firmin Quatrevignes, sans source". */
export function doubtName(people: Person[], doubt: Doubt): string {
  const [child, parent] = [people[doubt.child], people[doubt.person]].map(fullName)
  // Several can have the same name, from father to son.
  const { years } = people[doubt.child]
  const said = parent === NAMELESS ? 'nom inconnu' : parent
  // It is the link that is known by a story, not her.
  const proof = `${doubt.proof === 'recit' ? 'lien ' : ''}${PROOFS[doubt.proof]}`
  return `${doubt.role === 'father' ? 'Le' : 'La'} ${parentOf(doubt)} ${of(child)}${years && ` (${years})`} : ${said}, ${proof}`
}

/** "34 ancêtres derrière, dont 2 reliés dès la preuve". */
export function weightOf({ behind, gain }: Doubt): string {
  const linked = gain > 1 ? 'reliés' : 'relié'
  const some = gain < behind ? `dont ${gain} ${linked}` : gain > 1 ? `tous ${linked}` : linked
  return `${count(behind, 'ancêtre', 'ancêtres')} derrière, ${some} dès la preuve`
}

/** What the searches are asked, about the child: the server keeps it with these spaces. */
export function questionOf(people: Person[], doubt: Doubt): string {
  const parent = `${doubt.role === 'father' ? 'son' : 'sa'} ${parentOf(doubt)}`
  const name = fullName(people[doubt.person])
  const what = name === NAMELESS ? `le lien avec ${parent}` : `que ${parent} est ${name}`
  return `Prouver ${what} : ce lien est ${PROOFS[doubt.proof]}`.replace(/\s+/g, ' ')
}

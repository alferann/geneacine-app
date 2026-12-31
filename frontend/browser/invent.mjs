/** A large and uneven ancestry, invented: what the real one can look like, with the
 * portraits that a family may have: everybody close, then fewer and fewer. */

const GIVEN = ['Anselme', 'Apolline', 'Barnabé', 'Bertille', 'Célestin', 'Clémence', 'Donatien', 'Eulalie']
const SURNAMES = ['Aubépinel', 'Brisevent', 'Chantebise', 'Lormerai', 'Quatrevignes', 'Tisserel', 'Vaudoré']
/** For each grandparent: the oldest generation, and the share of parents known. */
const BRANCHES = [
  [20, 0.79],
  [17, 0.74],
  [6, 0.5],
  [4, 0.6],
]

export function invent() {
  // Always the same numbers, in the same order.
  let seed = 7
  const chance = () => (seed = (seed * 48271) % 2147483647) / 2147483647
  const pick = (list) => list[Math.floor(chance() * list.length)]
  const people = []
  const add = (generation, branch, sex) => {
    const born = 1995 - 29 * (generation - 1)
    const proof = chance() < 0.85 ? 'probable' : 'sans_source'
    people.push({
      id: `I${people.length}`,
      sex,
      given: chance() < 0.3 ? `${pick(GIVEN)} ${pick(GIVEN)}` : pick(GIVEN),
      surname: pick(SURNAMES),
      years: `${born} – ${born + 60}`,
      ...((generation < 7 || people.length % 20 === 0) && { portrait: people.length + 1 }),
    })
    return { at: people.length - 1, generation, branch, proof }
  }
  const queue = [add(1, 0, 'M')]
  for (const child of queue) {
    const generation = child.generation + 1
    for (const [second, role] of ['father', 'mother'].entries()) {
      const branch =
        generation === 2 ? 2 * second : generation === 3 ? child.branch + second : child.branch
      const [oldest, share] = BRANCHES[branch]
      if (generation > 3 && (generation > oldest || chance() > share)) continue
      const parent = add(generation, branch, second ? 'F' : 'M')
      people[child.at][role] = { person: parent.at, proof: parent.proof }
      queue.push(parent)
    }
  }
  return { you: 'I0', people, choices: [] }
}

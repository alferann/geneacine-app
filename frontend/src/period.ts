/** The years that the user chose, on whatever has a date. */

export interface Period {
  since: number | null
  until: number | null
}

/** The days something can fall between; null when open on that side. */
export interface Bounded {
  from: string | null
  to: string | null
}

/** The longest life, as LIFE in living.py: "after 1600" says nothing of 1850. */
const LONGEST = 110

const isDated = (one: Bounded) => one.from !== null || one.to !== null

const further = (day: string, years: number) =>
  String(Math.max(0, Number(day.slice(0, 4)) + years)).padStart(4, '0') + day.slice(4)

/** Open on one side, it ends a life away from the day that is known. */
const closed = ({ from, to }: Bounded): Bounded => ({
  from: from ?? (to && further(to, -LONGEST)),
  to: to ?? (from && further(from, LONGEST)),
})

/** Whether it may be from these years. What has no date never is, unless all years are. */
export const isWithin = (one: Bounded, period: Period) => overlaps(closed(one), period)

/** Whether these years leave it out only because its date is missing, or too open. */
export const isVague = (one: Bounded, period: Period) =>
  !isWithin(one, period) && (!isDated(one) || overlaps(one, period))

function overlaps(one: Bounded, { since, until }: Period): boolean {
  if (since === null && until === null) return true
  if (since !== null && until !== null && since > until) return false
  const first = since === null ? null : `${String(since).padStart(4, '0')}-01-01`
  const last = until === null ? null : `${String(until).padStart(4, '0')}-12-31`
  return (
    isDated(one) &&
    (first === null || one.to === null || one.to >= first) &&
    (last === null || one.from === null || one.from <= last)
  )
}

/** "1850 – 1900", "depuis 1850"; nothing when all years are. */
export function periodName({ since, until }: Period): string {
  if (since !== null && until !== null) return since === until ? `${since}` : `${since} – ${until}`
  return since !== null ? `depuis ${since}` : until !== null ? `jusqu’en ${until}` : ''
}

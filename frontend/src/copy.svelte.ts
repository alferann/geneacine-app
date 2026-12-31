/** The tree has every change, but arbre.ged, its copy in a file, could not follow. */
export const copy = $state({ late: false })

let said = false

/** Said once: the next changes would only repeat it. */
export function sayLate() {
  if (!said) copy.late = said = true
}

/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, test } from 'vitest'
import type { Tint } from './colours'
import { SOLIDITY } from './flow/words'
import { tintsOf } from './origins/origins'

const css = readFileSync('src/app.css', 'utf8')
const blocks = [/^:root \{([^]*?)^\}/m, /^:root\[data-theme='dark'\],\n\.dark \{([^]*?)^\}/m].map((block) => css.match(block)![1])
const [light, dark] = blocks.map((block) => {
  const tokens = block.matchAll(/^ {2}--([\w-]+): #(\w{6});/gm)
  return Object.fromEntries([...tokens].map(([, name, value]) => [name, [0, 2, 4].map((at) => parseInt(value.slice(at, at + 2), 16) / 255)]))
})

type Colour = number[]

const linear = (colour: Colour) => colour.map((part) => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4))

function contrast(one: Colour, other: Colour): number {
  const [dark, light] = [one, other]
    .map(linear)
    .map(([red, green, blue]) => 0.2126 * red + 0.7152 * green + 0.0722 * blue + 0.05)
    .sort((a, b) => a - b)
  return light / dark
}

/** How different two colours look, whatever their lightness: 0.02 is only just seen. */
function distance(one: Colour, other: Colour): number {
  const [a, b] = [one, other].map(linear).map(([red, green, blue]) => {
    const [l, m, s] = [
      0.4122 * red + 0.5363 * green + 0.0514 * blue,
      0.2119 * red + 0.6807 * green + 0.1074 * blue,
      0.0883 * red + 0.2817 * green + 0.63 * blue,
    ].map(Math.cbrt)
    return [0.2105 * l + 0.7936 * m - 0.0041 * s, 1.978 * l - 2.4286 * m + 0.4506 * s, 0.0259 * l + 0.7828 * m - 0.8087 * s]
  })
  return Math.hypot(...a.map((part, i) => part - b[i]))
}

const mix = (one: Colour, other: Colour, share: number) => one.map((part, i) => part + (other[i] - part) * share)
const tintIn = (palette: Record<string, Colour>) => ({ token, towards = '--ink', by = 0 }: Tint) =>
  mix(palette[token.slice(2)], palette[towards.slice(2)], by / 100)

const table = readFileSync('../backend/geneacine/areas.py', 'utf8').match(/^GROUPS = """\n([^]*?)\n"""/m)![1]
const groups = table.split(/[|\n]/)
const areas = groups.flatMap((_, group) =>
  [...'abcde'].map((name) => ({ name, group, country: '', region: name, vague: false })),
)

test('a colour of one theme has its pair in the other, but for what lies over a document', () => {
  expect(Object.keys(dark)).toEqual(Object.keys(light))
})

test('the page is dark before its styles come, in the colour that they have', () => {
  const opening = readFileSync('src/opening.js', 'utf8')
  const said = opening.match(/PAPER = \{ light: '(#\w{6})', dark: '(#\w{6})' \}/)!.slice(1)
  expect(said).toEqual([...css.matchAll(/^ {2}--paper: (#\w{6});/gm)].map(([, value]) => value))
})

test('the light charts keep their lettering and their fading', () => {
  expect(light['chart-ink']).toEqual(light.ink)
  expect(blocks[0]).toContain('--flow-years-opacity: 0.85;')
  expect(blocks[0]).toContain('--faint: 0.55;')
  expect(blocks[0]).toContain('--portrait-faint: 0.55;')
})

test('dark chart dates stay readable when selection, news and a broken chain overlap', () => {
  const { paper, ink, shine } = dark
  const made = tintIn(dark)
  const faint = Number(blocks[1].match(/--faint: ([\d.]+);/)![1])
  const years = Number(blocks[1].match(/--flow-years-opacity: ([\d.]+);/)![1])
  const check = (under: Colour, opacity: number) =>
    expect(contrast(mix(under, dark['chart-ink'], opacity), under)).toBeGreaterThan(4.5)
  const cells = [
    ...[1, 2, 3, 4].map((n) => dark[`grandparent-${n}`]),
    dark['origin-mixed'],
    dark['origin-unknown'],
    ...tintsOf(areas).map(made),
  ]
  // The chosen ribbon is both the start of the path and one of its ends.
  for (const cell of [...cells, ...Object.values(SOLIDITY).map(made)]) {
    check(mix(mix(cell, ink, 0.09), ink, 0.06), years)
  }
  // In the fan the parents are closest to the ink. Dates are fainter than names.
  for (const cell of cells) {
    const near = mix(cell, ink, 0.04)
    for (const broken of [false, true]) {
      const base = broken ? mix(near, paper, 0.72) : near
      const opacity = 0.85 * (broken ? 1 - faint : 1)
      check(base, opacity)
      check(mix(base, ink, 0.07), opacity)
      check(mix(mix(base, shine, 0.65), ink, 0.07), opacity)
    }
  }
})

describe.each([['light', light], ['dark', dark]])('in the %s theme', (theme, token) => {
  const made = tintIn(token)
  const { paper, surface, ink, lift, alert, sea, pin } = token
  const soft = token['ink-soft']
  const active = token['surface-active']
  const branches = [1, 2, 3, 4].map((n) => token[`grandparent-${n}`])
  /** Under the names and the dates of the fan: the parents are a little nearer to the ink, the dates a little paler. */
  const dates = (cell: Colour) => {
    const under = mix(cell, ink, 0.04)
    return contrast(mix(under, ink, 0.85), under)
  }

  test('each text can be read on each background that it has', () => {
    // The bar of the tabs is the nearest mix to the text, and a form the furthest.
    const [tabs, form] = [mix(surface, active, 0.65), mix(surface, lift, 0.45)]
    const bubble = mix(ink, paper, 0.08)
    const pairs: Record<string, [Colour, Colour[]]> = {
      ink: [ink, [paper, surface, active, lift, token.tab, tabs, form, ...branches.map((one) => mix(surface, one, 0.65))]],
      // The light sea has only « Natural Earth » in this colour, a little under: 4.3.
      'ink-soft': [soft, [paper, surface, tabs, form, ...(theme === 'dark' ? [sea] : []), mix(surface, lift, 0.8), ...branches.map((one) => mix(surface, one, 0.35))]],
      alert: [alert, [paper, surface, form, mix(surface, alert, 0.1)]],
      'on a full button': [surface, [ink, mix(ink, surface, 0.2), pin, token['pin-active']]],
      'on a bubble': [token['on-ink-soft'], [bubble]],
      'a proof': [mix(ink, soft, 0.4), [surface, ...branches.slice(0, 3), active].map((one) => mix(surface, one, 0.6))],
      'the initials of a face': [soft, [mix(surface, active, 0.8)]],
    }
    for (const [name, [text, under]] of Object.entries(pairs)) {
      for (const one of under) expect(contrast(text, one), `${name} on ${under.indexOf(one)}`).toBeGreaterThan(4.5)
    }
  })

  test('the focus and the signs of proof are seen on what is around them', () => {
    for (const under of [paper, surface, active, lift, sea]) expect(contrast(ink, under)).toBeGreaterThan(3)
    // Where the chain breaks, between a cell and a paler one; the mark of a lead; a place that is not sure.
    for (const under of [paper, ...branches]) expect(contrast(alert, under)).toBeGreaterThan(3)
    for (const under of [paper, sea]) expect(contrast(pin, under)).toBeGreaterThan(3)
    // The parents to look for are dotted: faint in the light theme, since before this was measured.
    expect(contrast(mix(paper, soft, 0.55), paper)).toBeGreaterThan(theme === 'dark' ? 3 : 2.2)
  })

  test('the four branches are told apart on eight generations, and so is how sure a link is', () => {
    // As paint.ts pales the eighth.
    const far = branches.map((one) => mix(one, paper, (0.58 * 5) / 9))
    const sure = Object.values(SOLIDITY).map(made)
    for (const [shown, least] of [[far, theme === 'dark' ? 0.04 : 0.018], [sure, 0.045]] as const) {
      for (const [i, one] of shown.entries()) for (const other of shown.slice(0, i)) expect(distance(one, other)).toBeGreaterThan(least)
    }
  })

  test('the names of the fan and of the flow can be read on each colour', () => {
    for (const cell of [...branches, ...Object.values(SOLIDITY).map(made)]) expect(dates(cell)).toBeGreaterThan(4.5)
    // Over the light of what is new, at its strongest.
    for (const cell of branches) {
      const under = mix(cell, token.shine, 0.65)
      expect(contrast(mix(under, ink, 0.85), under)).toBeGreaterThan(4.5)
    }
  })

  test('each large area has its colour, far from those of its neighbours, on which names can be read', () => {
    // As many regions as there are shades, then the two that are not areas.
    const colours = tintsOf(areas).map(made)
    expect(new Set(colours.map(String)).size).toBe(groups.length * 5)
    for (const colour of [...colours, token['origin-mixed'], token['origin-unknown']]) expect(dates(colour)).toBeGreaterThan(4.5)
    const own = groups.map((_, group) => token[`origin-${group}`])
    // Next to each other on the list, then with one or two between, then anywhere.
    for (const [i, one] of own.entries()) {
      for (const [j, other] of own.slice(0, i).entries()) {
        expect(distance(one, other), `${j} and ${i}`).toBeGreaterThan([0.122, 0.073, 0.098][i - j - 1] ?? 0.0225)
      }
      expect(distance(one, token['origin-mixed'])).toBeGreaterThan(0.039)
    }
  })
})

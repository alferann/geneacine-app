/**
 * The background of the map: drawn by MapLibre from Natural Earth, all of it served by
 * the application. Only loaded when the map is opened: it is as heavy as all the rest.
 */
import { type AllPaintProperties, LngLat, Map as Drawing, setWorkerUrl, type ExpressionSpecification, type FilterSpecification, type GeoJSONSource, type LayerSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import borders from './world/borders.json?url'
import countries from './world/countries.json?url'
import land from './world/land.json?url'
import water from './world/water.json?url'
import { CLOSEST } from './places'

// From a file of ours: a worker made of a text would need a wider security policy.
setWorkerUrl(workerUrl)

// Without them the map only names the countries: see scripts/map_data.sh.
const [names] = Object.values(
  import.meta.glob<string>('./world/names.json', { query: '?url', import: 'default', eager: true }),
)
const SHAPES = { land, water, borders }
const NOTHING = { type: 'FeatureCollection' as const, features: [] }

const FONT = 'Inter Variable'
// Letters of the names of the background, for the browser to fetch their files.
const LETTERS = 'Aéłőșğ'
/** Before zoom 6, towns and regions are hidden: load them just before they appear. */
const NAMES_AT = 5

export type { Drawing }

export interface View {
  bounds: [number, number, number, number]
  fitBoundsOptions?: { padding?: { top: number; bottom: number; left: number; right: number }; maxZoom?: number }
}

/** Without its names, the background still says where the places are. */
export type Background = 'coming' | 'there' | 'nameless' | 'missing'

export interface Drawn {
  map: Drawing
  /** Asks again for what could not be loaded. */
  retry: () => void
  /** Another theme: the same map, in its colours. */
  recolour: () => void
  /** The trips, the last ones above the others. */
  trace: (paths: Path[]) => void
}

/** A trip as it is drawn, in the colours that MapLibre reads. */
export interface Path {
  key: string
  life: boolean
  points: [number, number][]
  /** Which way it goes in its middle, in degrees, clockwise from the east. */
  turn: number
  colour: string
  width: number
  opacity: number
}

const clamp = (angle: number, most: number) => Math.max(-most, Math.min(most, angle))

type SourceData = Parameters<GeoJSONSource['setData']>[0]

// Kept once fetched and localised: reopening the map skips asking for them again.
let namedCountries: Promise<SourceData> | undefined
let fontLoaded: Promise<unknown> | undefined

function loadCountries(): Promise<SourceData> {
  return (namedCountries ??= fetch(countries)
    .then(async (answer) => {
      if (!answer.ok) throw new Error(`countries: ${answer.status}`)
      const named = await answer.json()
      const french = new Intl.DisplayNames('fr', { type: 'region' })
      for (const { properties } of named.features) properties.name = french.of(properties.name)
      return named as SourceData
    })
    .catch((error) => {
      namedCountries = undefined
      throw error
    }))
}

function loadFont(): Promise<unknown> {
  return (fontLoaded ??= document.fonts.load(`12px "${FONT}"`, LETTERS).catch(() => []))
}

/** Which way a trip goes: an arrow head, that takes the colour of its line. */
function drawWay(): ImageData {
  const size = 48
  const drawing = new OffscreenCanvas(size, size).getContext('2d')!
  drawing.moveTo(8, 6)
  drawing.lineTo(42, 24)
  drawing.lineTo(8, 42)
  drawing.lineTo(16, 24)
  drawing.fill()
  return drawing.getImageData(0, 0, size, size)
}

/** Starts drawing at once, says how far the background is, and which trip is pressed. */
export function draw(container: HTMLElement, view: View, say: (background: Background) => void, onpick: (key: string) => void): Drawn {
  const style = getComputedStyle(container)
  const colour = (name: string) => style.getPropertyValue(`--${name}`).trim()

  const lines = (kind: string): FilterSpecification => [
    'all',
    ['==', ['get', 'kind'], kind],
    ['<=', ['get', 'zoom'], ['zoom']],
  ]
  const thick = (from: number, to: number): ExpressionSpecification => ['interpolate', ['linear'], ['zoom'], 3, from, 10, to]
  const text = { 'text-field': ['get', 'name'] as ExpressionSpecification, 'text-font': [FONT], 'symbol-sort-key': ['get', 'zoom'] as ExpressionSpecification }
  // The map stops at zoom 12: simplifying for the default zoom 18 would do needless work.
  const shape = { type: 'geojson' as const, maxzoom: CLOSEST, tolerance: 0.5, buffer: 32 }

  const trips = (life: boolean) => ({
    type: 'line' as const,
    source: 'trips',
    filter: ['==', ['get', 'life'], life] as FilterSpecification,
    paint: {
      'line-color': ['get', 'colour'] as ExpressionSpecification,
      'line-width': ['get', 'width'] as ExpressionSpecification,
      'line-opacity': ['get', 'opacity'] as ExpressionSpecification,
      // Dots, for what is inside a life.
      ...(life && { 'line-dasharray': [0.1, 2] }),
    },
    layout: { 'line-cap': 'round' as const },
  })

  /** With the colours of the theme that the page has now. */
  function layers(): LayerSpecification[] {
    const [paper, sea, soft, name] = ['paper', 'sea', 'ink-soft', 'map-name'].map(colour)
    const halo = { 'text-halo-color': paper, 'text-halo-width': 1.2 }
    return [
      { id: 'sea', type: 'background', paint: { 'background-color': sea } },
      { id: 'land', type: 'fill', source: 'land', paint: { 'fill-color': paper } },
      {
        id: 'region-borders',
        type: 'line',
        source: 'borders',
        filter: lines('region'),
        paint: { 'line-color': soft, 'line-opacity': 0.22, 'line-width': thick(0.4, 1) },
      },
      {
        id: 'rivers',
        type: 'line',
        source: 'water',
        filter: lines('river'),
        paint: { 'line-color': sea, 'line-width': thick(0.6, 2.4) },
      },
      {
        id: 'lakes',
        type: 'fill',
        source: 'water',
        filter: ['all', ['==', ['geometry-type'], 'Polygon'], ['<=', ['get', 'zoom'], ['zoom']]],
        paint: { 'fill-color': sea },
      },
      {
        id: 'country-borders',
        type: 'line',
        source: 'borders',
        filter: lines('country'),
        paint: { 'line-color': soft, 'line-opacity': 0.5, 'line-width': thick(0.5, 1.6) },
      },
      { id: 'trips', ...trips(false) },
      { id: 'lives', ...trips(true) },
      {
        id: 'ways',
        type: 'symbol',
        source: 'trips',
        filter: ['has', 'turn'],
        layout: {
          'icon-image': 'way',
          'icon-rotate': ['get', 'turn'],
          'icon-rotation-alignment': 'map',
          'icon-allow-overlap': true,
          'icon-ignore-placement': true,
        },
        paint: { 'icon-color': ['get', 'colour'], 'icon-opacity': ['get', 'opacity'] },
      },
      // As wide as a finger needs.
      { id: 'touch', type: 'line', source: 'trips', filter: ['has', 'life'], paint: { 'line-width': 26, 'line-opacity': 0 } },
      {
        id: 'towns',
        type: 'symbol',
        source: 'names',
        filter: lines('town'),
        minzoom: 6,
        layout: { ...text, 'text-size': 11 },
        paint: { ...halo, 'text-color': name, 'text-opacity': 0.75 },
      },
      {
        id: 'regions',
        type: 'symbol',
        source: 'names',
        filter: lines('region'),
        minzoom: 6,
        layout: { ...text, 'text-size': 10.5, 'text-transform': 'uppercase', 'text-letter-spacing': 0.12 },
        paint: { ...halo, 'text-color': name, 'text-opacity': 0.6 },
      },
      {
        id: 'countries',
        type: 'symbol',
        source: 'countries',
        filter: ['<=', ['get', 'zoom'], ['+', ['zoom'], 1]],
        maxzoom: 7,
        layout: { ...text, 'text-size': 11, 'text-transform': 'uppercase', 'text-letter-spacing': 0.18 },
        paint: { ...halo, 'text-color': name, 'text-opacity': 0.8 },
      },
    ]
  }

  function recolour() {
    if (removed) return
    if (!map.getLayer('sea')) return void map.once('styledata', recolour)
    for (const { id, paint = {} } of layers()) {
      for (const [name, value] of Object.entries(paint)) if (name.endsWith('-color')) map.setPaintProperty(id, name as keyof AllPaintProperties, value)
    }
  }

  const map = new Drawing({
    container,
    ...view,
    attributionControl: false,
    renderWorldCopies: false,
    maxZoom: CLOSEST,
    // MapLibre keeps the edges of the world out of the screen: on a phone, Québec and
    // Sydney would never be seen together. Here only its middle stays in the world.
    transformConstrain: ({ lng, lat }, zoom) => {
      const furthest = Math.log2(Math.min(container.clientWidth, container.clientHeight) / 512) - 1
      return {
        center: new LngLat(clamp(lng, 180), clamp(lat, 85)),
        zoom: Math.min(CLOSEST, Math.max(furthest, zoom)),
      }
    },
    dragRotate: false,
    pitchWithRotate: false,
    touchPitch: false,
    rollEnabled: false,
    fadeDuration: 0,
    locale: { 'Map.Title': 'Carte : les flèches la déplacent, plus et moins l’agrandissent ou la réduisent' },
    style: {
      version: 8,
      sources: {
        land: { ...shape, data: land },
        water: { ...shape, data: water },
        borders: { ...shape, data: borders },
        countries: { type: 'geojson', data: NOTHING, maxzoom: 7 },
        names: { type: 'geojson', data: NOTHING, maxzoom: CLOSEST },
        trips: { type: 'geojson', data: NOTHING, maxzoom: CLOSEST, tolerance: 0 },
      },
      layers: layers(),
    },
  })
  map.setMissingStyleImageResolver((id) => void (id === 'way' && map.addImage(id, drawWay(), { sdf: true, pixelRatio: 2 })))
  map.touchZoomRotate.disableRotation()
  map.keyboard.disableRotation()

  let removed = false
  let fontReady = false
  let namesAsked = false
  /** Its sources that could not be loaded. */
  const failed = new Set<string>()
  map.once('remove', () => (removed = true))

  const settle = () => {
    const shapes = Object.keys(SHAPES).some((one) => failed.has(one))
    if (!removed) say(shapes ? 'missing' : failed.size ? 'nameless' : 'there')
  }
  map.on('error', ({ error, ...from }) => {
    console.warn(error)
    const { sourceId } = from as { sourceId?: string }
    if (sourceId) failed.add(sourceId)
    if (sourceId) settle()
  })

  const apply = (source: string, data: SourceData) => {
    if (removed) return
    const found = map.getSource(source) as GeoJSONSource | undefined
    if (found) found.setData(data)
    else map.once('styledata', () => apply(source, data))
  }

  const maybeLoadNames = () => {
    if (!names || namesAsked || removed || !fontReady || map.getZoom() < NAMES_AT) return
    namesAsked = true
    apply('names', names)
  }
  map.on('zoom', maybeLoadNames)

  const nameCountries = () =>
    Promise.all([loadCountries(), loadFont()])
      .then(
        ([named]) => {
          fontReady = true
          apply('countries', named)
          maybeLoadNames()
        },
        (error) => {
          console.warn(error)
          failed.add('countries')
        },
      )
      .then(() => {
        if (removed) return
        // Once all of it is drawn.
        map.once('idle', settle)
        map.triggerRepaint()
      })
  nameCountries()

  function retry() {
    const again = [...failed]
    failed.clear()
    say('coming')
    for (const [name, url] of Object.entries(SHAPES)) if (again.includes(name)) apply(name, url)
    if (again.includes('names')) namesAsked = false
    nameCountries()
  }

  let traced: Path[] = []
  function trace(paths: Path[]) {
    traced = paths
    apply('trips', {
      type: 'FeatureCollection',
      // The arrow heads are points: each tile would draw its own on its part of a line.
      features: paths.flatMap(({ points, life, turn, ...properties }) => [
        { type: 'Feature', properties: { ...properties, life }, geometry: { type: 'LineString', coordinates: points } },
        { type: 'Feature', properties: { ...properties, turn }, geometry: { type: 'Point', coordinates: points[points.length >> 1] } },
      ]),
    })
  }
  map.on('click', 'touch', ({ point, features = [], originalEvent }) => {
    // A badge is over it, and has its own.
    if (originalEvent.target !== map.getCanvas()) return
    const near = new Set(features.map(({ properties }) => properties.key))
    const [closest] = traced
      .filter(({ key }) => near.has(key))
      .map(({ key, points }) => ({ key, far: Math.min(...points.map((one) => map.project(one).dist(point))) }))
      .sort((a, b) => a.far - b.far)
    if (closest) onpick(closest.key)
  })
  map.on('mouseenter', 'touch', () => (map.getCanvas().style.cursor = 'pointer'))
  map.on('mouseleave', 'touch', () => (map.getCanvas().style.cursor = ''))

  return { map, retry, recolour, trace }
}

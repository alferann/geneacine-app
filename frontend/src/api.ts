import { keepAddress } from './address'
import type { Ancestry, Person } from './ancestry'
import { sayLate } from './copy.svelte'
import type { Form, Preview, Said, Saved } from './editing/forms'
import type { FunFacts, Mark } from './fan/facts'
import type { Detail, Kind, Library } from './gallery/library'
import type { Migrations } from './map/migrations'
import type { Atlas } from './map/places'
import type { Origins, PersonOrigins } from './origins/origins'
import type { News, Seen, Undoing } from './news/words'
import type { Corners, Known, Titled } from './person/known'
import type { Climbing } from './research/climb'
import type { AllGaps, PersonGaps } from './research/gaps'
import type { Progress } from './research/progress'
import type { Pace, Research } from './research/words'
import type { Index } from './search/search'
import { LOGIN } from './session'
import type { Chronology } from './time/chronology'
import type { DocumentForm } from './viewer/filing'
import type { Links } from './viewer/links'
import type { Readings, Words } from './viewer/reading'
import type { Area } from './viewer/view'

export const UNREACHABLE = 'Le serveur ne répond pas.'

/** What a refusal gives beside its sentence, for the screen to go on. */
interface More {
  /** Those who would not be presumed alive any more: to be confirmed. */
  dead?: Person[]
  /** Those who would not be confidential any more: to be confirmed too. */
  lifted?: Person[]
  /** The tree changed in between: what it says now, and what was sent. As they are. */
  now?: unknown
  yours?: unknown
}

/** An error whose message is written for the user. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status = 0,
    readonly more: More = {},
  ) {
    super(message)
  }
}

/** The ancestors of this person, or of the one at the centre of the tree. */
export function loadAncestry(centre: string | null = null, fetcher?: typeof fetch): Promise<Ancestry> {
  return ask(`/api/ancestry${centre === null ? '' : `?centre=${encodeURIComponent(centre)}`}`, fetcher)
}

/** All that the tree says of somebody. */
export function loadPerson(id: string, fetcher?: typeof fetch): Promise<Known> {
  return ask(`/api/person?id=${encodeURIComponent(id)}`, fetcher)
}

/** What is missing about each of their ancestors, and what was tried. */
export function loadGaps(centre: string | null, fetcher?: typeof fetch): Promise<AllGaps> {
  return ask(`/api/gaps${centre === null ? '' : `?centre=${encodeURIComponent(centre)}`}`, fetcher)
}

/** The same of anybody, in detail. */
export function loadPersonGaps(id: string, fetcher?: typeof fetch): Promise<PersonGaps> {
  return ask(`/api/gaps/person?id=${encodeURIComponent(id)}`, fetcher)
}

/** What dominates in the origins of each ancestor of this person. */
export function loadOrigins(centre: string, fetcher?: typeof fetch): Promise<Origins> {
  return ask(`/api/origins?centre=${encodeURIComponent(centre)}`, fetcher)
}

/** Each share of somebody, and why. */
export function loadPersonOrigins(id: string, fetcher?: typeof fetch): Promise<PersonOrigins> {
  return ask(`/api/origins/person?id=${encodeURIComponent(id)}`, fetcher)
}

/** What the search looks in. */
export function loadIndex(fetcher?: typeof fetch): Promise<Index> {
  return ask('/api/search', fetcher)
}

/** Every place of the tree, and what happened there. */
export function loadAtlas(fetcher?: typeof fetch): Promise<Atlas> {
  return ask('/api/places', fetcher)
}

/** Where the lines moved. The branches are those of this person. */
export function loadMigrations(centre: string | null, fetcher?: typeof fetch): Promise<Migrations> {
  return ask(`/api/migrations${centre === null ? '' : `?centre=${encodeURIComponent(centre)}`}`, fetcher)
}

/** What happened to the family, down the time, and its stories. The branches are those of this person. */
export function loadChronology(centre: string | null, fetcher?: typeof fetch): Promise<Chronology> {
  return ask(`/api/chronology${centre === null ? '' : `?centre=${encodeURIComponent(centre)}`}`, fetcher)
}

/** What is remarkable about the ancestors of this person. */
export function loadFunFacts(centre: string | null, fetcher?: typeof fetch): Promise<FunFacts> {
  return ask(`/api/fun-facts${centre === null ? '' : `?centre=${encodeURIComponent(centre)}`}`, fetcher)
}

/** Keep one or hide it, for good; neither with null. */
export async function markFunFact(id: string, state: Mark | null, fetcher?: typeof fetch): Promise<void> {
  const address = `/api/fun-facts?id=${encodeURIComponent(id)}`
  await (state ? ask(`${address}&state=${state}`, fetcher, 'PUT') : ask(address, fetcher, 'DELETE'))
}

/** Every document of the tree. */
export function loadLibrary(fetcher?: typeof fetch): Promise<Library> {
  return ask('/api/documents', fetcher)
}

/** One, with all that the tree says of it. */
export function loadDocument(id: string, fetcher?: typeof fetch): Promise<Detail> {
  return ask(`/api/document?id=${encodeURIComponent(id)}`, fetcher)
}

/** What to compare with it and why, and the details that were cut out of it. */
export function loadLinks(id: string, fetcher?: typeof fetch): Promise<Links> {
  return ask(`/api/document/alike?id=${encodeURIComponent(id)}`, fetcher)
}

/** Keep a part of the upright image as an image of its own: its identifier, as that of a document. */
export async function cutOut(document: string, page: number, part: Area, title: string, fetcher?: typeof fetch): Promise<string> {
  const { id } = await ask<{ id: string }>('/api/edit/document/clipping', fetcher, 'POST', json({ document, page, part, title }))
  return id
}

/** For good. Its document does not change. */
export async function removeCut(id: string, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/edit/document/clipping?id=${encodeURIComponent(id)}`, fetcher, 'DELETE')
}

/** Keep how a document is turned: 0, 90, 180 or 270 degrees, clockwise. */
export async function keepTurn(id: string, degrees: number, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/document/turn?id=${encodeURIComponent(id)}&degrees=${degrees}`, fetcher, 'PUT')
}

/** What was read on a document, and what waits to be. */
export function loadReadings(document: string, fetcher?: typeof fetch): Promise<Readings> {
  return ask(`/api/reading?document=${encodeURIComponent(document)}`, fetcher)
}

/** Have a part of the upright image read, before the pages that are read by themselves. */
export async function askReading(document: string, page: number, part: Area, fetcher?: typeof fetch): Promise<void> {
  await ask('/api/reading', fetcher, 'POST', json({ document, page, part }))
}

/** How many documents are read, and which ones are not. */
export function loadProgress(fetcher?: typeof fetch): Promise<Progress> {
  return ask('/api/reading/all', fetcher)
}

/** Stop or start again those that nobody asks for. */
export async function runReadings(running: boolean, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/reading/all?running=${running}`, fetcher, 'PUT')
}

/** Read or not. */
export async function removeReading(id: number, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/reading?id=${id}`, fetcher, 'DELETE')
}

/** Frame somebody in the upright image of a document: the number of their new portrait. */
export async function choosePortrait(person: string, document: string, frame: Corners, fetcher?: typeof fetch): Promise<number> {
  const corners = (['x1', 'y1', 'x2', 'y2'] as const).map((name) => `${name}=${frame[name].toFixed(3)}`)
  const address = `/api/portrait?person=${encodeURIComponent(person)}&document=${encodeURIComponent(document)}`
  return (await ask<{ portrait: number }>(`${address}&${corners.join('&')}`, fetcher, 'PUT')).portrait
}

export async function removePortrait(person: string, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/portrait?person=${encodeURIComponent(person)}`, fetcher, 'DELETE')
}

/** In bytes, as in portraits.py: what is larger is refused before it leaves. */
export const LARGEST_PHOTO = 50 * 2 ** 20

/** Send a photo of somebody: the document that it became. */
export function sendPhoto(person: string, photo: Blob, signal?: AbortSignal, fetcher?: typeof fetch): Promise<Titled> {
  return ask(`/api/photo?person=${encodeURIComponent(person)}`, fetcher, 'POST', { body: photo, signal })
}

/** Where a face is. `version` is only for the browser, which then asks for a new one. */
export function portraitAddress(person: string, version: string): string {
  return `/api/portrait/image?person=${encodeURIComponent(person)}&version=${version}`
}

/** Why an image did not come: an ApiError, or nothing when it would come now. */
export async function checkImage(address: string, fetcher?: typeof fetch): Promise<void> {
  const response = await request(address, fetcher)
  if (!response.ok) await read(response)
}

/** What is new, or one of the sheets that were seen. */
export function loadNews(sheet: string | null = null, fetcher?: typeof fetch): Promise<News> {
  return ask(`/api/news${sheet === null ? '' : `?sheet=${encodeURIComponent(sheet)}`}`, fetcher)
}

export async function loadSeen(fetcher?: typeof fetch): Promise<Seen[]> {
  return (await ask<{ sheets: Seen[] }>('/api/news/sheets', fetcher)).sheets
}

/** Up to what the sheet with this mark showed, and no further. */
export async function markSeen(mark: string, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/news/seen?mark=${encodeURIComponent(mark)}`, fetcher, 'PUT')
}

/** Something that waited for the user is done. */
export async function settle(id: number, done: boolean, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/news/waiting?id=${id}&done=${done}`, fetcher, 'PUT')
}

/** All that would go, or come back. */
export function askUndo(what: string, fetcher?: typeof fetch): Promise<Undoing> {
  return ask(`/api/news/undo?what=${encodeURIComponent(what)}`, fetcher)
}

/** Only what was shown: refused when it is not the same any more. `confirmed` are those
 * whom the user knows to be dead, `lifted` those who are not to be confidential any more. */
export async function undo(
  what: string,
  digest: string,
  agreed: { confirmed?: string[]; lifted?: string[] } = {},
  fetcher?: typeof fetch,
): Promise<void> {
  await ask(`/api/news/undo?${query({ what, digest, ...agreed })}`, fetcher, 'POST')
}

/** The true values of somebody, to correct them. They go back as they came: nothing is taken out of them. */
export async function loadForm(person: string, fetcher?: typeof fetch): Promise<Form> {
  return read(await request(`/api/edit?${query({ person })}`, fetcher), (as) => as)
}

/** A date as it is understood. Writes nothing. */
export async function understandDate(said: string, fetcher?: typeof fetch): Promise<string> {
  return (await ask<{ said: string }>('/api/edit/date', fetcher, 'POST', json({ said }))).said
}

export function savePerson(id: string, said: Said, fetcher?: typeof fetch): Promise<Saved> {
  return ask(`/api/edit/person?${query({ id })}`, fetcher, 'PUT', json(said))
}

/** Keep somebody confidential, or not any more: the user was told what can leave again. */
export function markPerson(id: string, kept: boolean, fetcher?: typeof fetch): Promise<Saved> {
  return ask(`/api/edit/private?${query({ id })}`, fetcher, 'PUT', json({ private: kept, lifted: kept ? [] : [id] }))
}

/** A new one without `id`. With `preview`, only what it would change. */
export function saveEvent(id: string | null, said: Said, preview: true, fetcher?: typeof fetch): Promise<Preview>
export function saveEvent(id: string | null, said: Said, preview?: false, fetcher?: typeof fetch): Promise<Saved>
export function saveEvent(id: string | null, said: Said, preview = false, fetcher?: typeof fetch): Promise<Preview | Saved> {
  const where = query({ ...(id !== null && { id }), ...(preview && { preview }) })
  return ask(`/api/edit/event${where && `?${where}`}`, fetcher, id === null ? 'POST' : 'PUT', json(said))
}

/** Give them somebody. With `preview`, only what it would change. */
export function saveLink(what: 'parent' | 'child' | 'couple', said: Said, preview: true, fetcher?: typeof fetch): Promise<Preview>
export function saveLink(what: 'parent' | 'child' | 'couple', said: Said, preview?: false, fetcher?: typeof fetch): Promise<Saved>
export function saveLink(what: string, said: Said, preview = false, fetcher?: typeof fetch): Promise<Preview | Saved> {
  return ask(`/api/edit/${what}${preview ? '?preview=true' : ''}`, fetcher, 'POST', json(said))
}

/** What can be corrected of a document. It goes back as it came. */
export async function loadDocumentForm(id: string, fetcher?: typeof fetch): Promise<DocumentForm> {
  return read(await request(`/api/edit/document?${query({ id })}`, fetcher), (as) => as)
}

/** Its own date. Null gives back the one that it had. */
export function saveDocumentDate(id: string, said: { version: string; date: string | null }, fetcher?: typeof fetch): Promise<Saved> {
  return ask(`/api/edit/document?${query({ id })}`, fetcher, 'PUT', json(said))
}

/** What it is. Null is for what its title and its links say; `before` is what was there. */
export async function saveKind(id: string, kind: Kind | null, before: Kind | null, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/edit/document/kind?${query({ id, ...(kind && { kind }), ...(before && { before }) })}`, fetcher, 'PUT')
}

/** Its title and its summary: null goes back to what a model wrote. `before` is what the user had written until then. */
export async function saveCaption(id: string, { title, summary }: Words, before: Words, fetcher?: typeof fetch): Promise<void> {
  const said = { title, summary, before: { title: before.title, summary: before.summary } }
  await ask(`/api/edit/document/caption?${query({ id })}`, fetcher, 'PUT', json(said))
}

/** Take off an event, a parent or a couple, or a document of somebody; or delete a photo. Only the links have a preview. */
export function takeOff(what: 'parent' | 'couple', said: Said, preview: true, fetcher?: typeof fetch): Promise<Preview>
export function takeOff(what: 'event' | 'parent' | 'couple' | 'document' | 'document/person', said: Said, preview?: false, fetcher?: typeof fetch): Promise<Saved>
export function takeOff(what: string, said: Said, preview = false, fetcher?: typeof fetch): Promise<Preview | Saved> {
  return ask(`/api/edit/${what}?${query(preview ? { ...said, preview } : said)}`, fetcher, 'DELETE')
}

/** The searches: what runs, what is next, and what the user is asked. */
export function loadResearch(fetcher?: typeof fetch): Promise<Research> {
  return ask('/api/research', fetcher)
}

/** At the end of the queue. Without a question: all that is missing about this person. */
export async function addSearch(
  question: string,
  about: string | { person: string; other: string } | null = null,
  fetcher?: typeof fetch,
): Promise<void> {
  const subject = typeof about === 'string' || about === null ? { person: about } : about
  await ask('/api/research', fetcher, 'POST', json({ question, ...subject }))
}

export async function removeSearch(id: number, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/research?id=${id}`, fetcher, 'DELETE')
}

/** One that ended, from the beginning. */
export async function searchAgain(id: number, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/research/again?id=${id}`, fetcher, 'PUT')
}

export async function moveSearch(id: number, up: boolean, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/research/move?id=${id}&up=${up}`, fetcher, 'PUT')
}

/** Null when the user does not know. False when the searches will not be told the answer. */
export async function replyTo(id: number, text: string | null, fetcher?: typeof fetch): Promise<boolean> {
  return (await ask<{ told: boolean }>(`/api/research/reply?id=${id}`, fetcher, 'PUT', json({ text }))).told
}

/** The question comes back tomorrow. */
export async function askLater(id: number, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/research/later?id=${id}`, fetcher, 'PUT')
}

export async function setPace({ running, start, end, most }: Pace, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/research/pace?running=${running}&start=${start}&end=${end}&most=${most}`, fetcher, 'PUT')
}

/** What all the next searches are told; nothing when it is empty. */
export async function setInstructions(text: string, fetcher?: typeof fetch): Promise<void> {
  await ask('/api/research/instructions', fetcher, 'PUT', json({ text }))
}

/** Going up from somebody. Null when nobody started it. */
export async function loadClimb(fetcher?: typeof fetch): Promise<Climbing | null> {
  const found = await ask<Climbing | { climb: null }>('/api/climb', fetcher)
  return found.climb ? (found as Climbing) : null
}

/** Refused with a 409 when another one is there, unless this one is to replace it. */
export async function startClimb(person: string, replace = false, fetcher?: typeof fetch): Promise<void> {
  await ask('/api/climb', fetcher, 'POST', json({ person, replace }))
}

export async function runClimb(running: boolean, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/climb?running=${running}`, fetcher, 'PUT')
}

/** Leave somebody aside, or take them back. */
export async function passPerson(id: string, passed: boolean, fetcher?: typeof fetch): Promise<void> {
  await ask(`/api/climb/pass?${query({ id })}`, fetcher, passed ? 'PUT' : 'DELETE')
}

/** A list gives its name again for each. */
function query(said: Said): string {
  const each = Object.entries(said).flatMap(([name, one]) => (Array.isArray(one) ? one : [one]).map((value) => [name, `${value}`]))
  return `${new URLSearchParams(each)}`
}

/** What the user writes goes in the body: an address is kept in logs. */
function json(said: object): RequestInit {
  return { body: JSON.stringify(said), headers: { 'Content-Type': 'application/json' } }
}

export type Size = 'small' | 'screen' | 'full'

/** Where the image of a document is. Without `turn`, as the user turned it. */
export function imageAddress(id: string, size: Size, { page = 1, turn }: { page?: number; turn?: number } = {}): string {
  const turned = turn === undefined ? '' : `&turn=${turn}`
  return `/api/document/image?id=${encodeURIComponent(id)}&size=${size}&page=${page}${turned}`
}

// Characters that turn the direction of what follows them: in a text that came from
// outside, they can make an address or a proof read as another one.
const TURNING = /[\u202a-\u202e\u2066-\u2069]/g

// What holds identifiers: they are sent back to the server as they are.
const KEYS = ['id', 'you', 'people', 'leads', 'around', 'places', 'media', 'photo']

export function clean(value: unknown, name = ''): unknown {
  if (typeof value === 'string') return KEYS.includes(name) ? value : value.replace(TURNING, '')
  if (Array.isArray(value)) return value.map((one) => clean(one, name))
  if (value === null || typeof value !== 'object') return value
  return Object.fromEntries(Object.entries(value).map(([key, one]) => [key, clean(one, key)]))
}

async function ask<T>(address: string, fetcher?: typeof fetch, method = 'GET', more?: RequestInit): Promise<T> {
  const response = await request(address, fetcher, method, more)
  return response.status === 204 ? (undefined as T) : read(response)
}

async function request(address: string, fetcher: typeof fetch = fetch, method = 'GET', more?: RequestInit): Promise<Response> {
  let response: Response
  try {
    response = await fetcher(address, { method, ...more })
  } catch {
    throw new ApiError(UNREACHABLE)
  }
  // The session ended while the page was open.
  if (response.status === 401) location.replace(keepAddress(LOGIN))
  if (response.headers.get('X-Copy') === 'late') sayLate()
  return response
}

async function read<T>(response: Response, tidy: (answer: unknown) => unknown = clean): Promise<T> {
  const answer = await response.json().catch(() => null)
  if (response.ok && answer) return tidy(answer) as T
  const said = typeof answer?.detail === 'string' ? answer.detail : UNREACHABLE
  const { dead, lifted, now, yours } = answer ?? {}
  const more = { dead: dead && (clean(dead) as Person[]), lifted: lifted && (clean(lifted) as Person[]), now, yours }
  throw new ApiError(said, response.status, more)
}

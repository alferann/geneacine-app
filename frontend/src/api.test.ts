import { expect, test } from 'vitest'
import {
  addSearch,
  ApiError,
  askLater,
  askReading,
  askUndo,
  checkImage,
  choosePortrait,
  imageAddress,
  keepTurn,
  loadAncestry,
  loadClimb,
  loadDocument,
  loadDocumentForm,
  loadForm,
  loadIndex,
  loadNews,
  loadOrigins,
  loadPerson,
  loadPersonOrigins,
  loadReadings,
  loadResearch,
  loadSeen,
  markPerson,
  markSeen,
  moveSearch,
  passPerson,
  removePortrait,
  removeReading,
  removeSearch,
  replyTo,
  runClimb,
  saveDocumentDate,
  saveEvent,
  saveKind,
  saveLink,
  searchAgain,
  sendPhoto,
  setInstructions,
  setPace,
  settle,
  startClimb,
  takeOff,
  understandDate,
  undo,
} from './api'
import { copy } from './copy.svelte'

test('the ancestors of somebody are asked for by identifier', async () => {
  let asked: unknown
  const answer = { you: 'I1', people: [], choices: [] }
  const found = await loadAncestry('I 1&2', async (url) => {
    asked = url
    return Response.json(answer)
  })
  expect(asked).toBe('/api/ancestry?centre=I%201%262')
  expect(found).toEqual(answer)
})

test('somebody and the search are asked for in their own way', async () => {
  const asked: unknown[] = []
  const note = async (url: unknown) => (asked.push(url), Response.json({}))
  await loadPerson('I 1&2', note)
  await loadIndex(note)
  await loadOrigins('I 1&2', note)
  await loadPersonOrigins('I 1&2', note)
  expect(asked).toEqual([
    '/api/person?id=I%201%262',
    '/api/search',
    '/api/origins?centre=I%201%262',
    '/api/origins/person?id=I%201%262',
  ])
})

test('a document is asked for by its identifier, whatever is in it', async () => {
  const asked: unknown[] = []
  await loadDocument('O 1&2', async (url) => (asked.push(url), Response.json({})))
  await keepTurn('O 1&2', 90, async (url, how) => (asked.push(url, how?.method), new Response(null, { status: 204 })))
  expect(asked).toEqual([
    '/api/document?id=O%201%262',
    '/api/document/turn?id=O%201%262&degrees=90',
    'PUT',
  ])
  expect(imageAddress('../O&1', 'small')).toBe('/api/document/image?id=..%2FO%261&size=small&page=1')
  expect(imageAddress('O1', 'full', { page: 2, turn: 0 })).toBe('/api/document/image?id=O1&size=full&page=2&turn=0')
})

test('a part of a document is asked for by its page and its place, and nothing else', async () => {
  const asked: unknown[] = []
  const note = async (url: unknown, how?: RequestInit) => {
    asked.push(`${how?.method} ${url}`, ...(how?.body ? [JSON.parse(how.body as string)] : []))
    return how?.method === 'DELETE' ? new Response(null, { status: 204 }) : Response.json({ id: 3, readings: [] })
  }
  await loadReadings('O 1&2', note)
  await askReading('O1', 2, [10, 20.5, 60, 70], note)
  await removeReading(3, note)
  expect(asked).toEqual([
    'GET /api/reading?document=O%201%262',
    'POST /api/reading',
    { document: 'O1', page: 2, part: [10, 20.5, 60, 70] },
    'DELETE /api/reading?id=3',
  ])
})

test('a portrait is a frame, and a photo is sent as it is', async () => {
  const asked: unknown[] = []
  const photo = new Blob(['jpeg'])
  const note = async (url: unknown, how?: RequestInit) => {
    asked.push(url, how?.method)
    if (how?.body) expect(how.body).toBe(photo)
    return how?.method === 'DELETE' ? new Response(null, { status: 204 }) : Response.json({ portrait: 12 })
  }
  expect(await choosePortrait('I&1', 'O 1', { x1: 1 / 3, y1: 0, x2: 50, y2: 100 }, note)).toBe(12)
  await removePortrait('I&1', note)
  // Neither the name of the file nor what it is: the server looks for itself.
  await sendPhoto('I&1', photo, undefined, note)
  expect(asked).toEqual([
    '/api/portrait?person=I%261&document=O%201&x1=0.333&y1=0.000&x2=50.000&y2=100.000',
    'PUT',
    '/api/portrait?person=I%261',
    'DELETE',
    '/api/photo?person=I%261',
    'POST',
  ])
})

test('only « Vu », « C’est fait » and the last button write something about what is new', async () => {
  const asked: unknown[] = []
  const note = async (url: RequestInfo | URL, how?: RequestInit) => {
    asked.push(`${how?.method ?? 'GET'} ${url}`)
    return Response.json({ sheets: [] })
  }
  await loadNews(null, note)
  await loadNews('4&5', note)
  expect(await loadSeen(note)).toEqual([])
  await askUndo('a1&2', note)
  await markSeen('12-3-4', note)
  await settle(7, false, note)
  await undo('s12', 'c0de', {}, note)
  await undo('u12', 'c0de', { confirmed: ['I1', 'I&2'] }, note)
  await undo('u13', 'c0de', { lifted: ['I1'] }, note)
  expect(asked).toEqual([
    'GET /api/news',
    'GET /api/news?sheet=4%265',
    'GET /api/news/sheets',
    'GET /api/news/undo?what=a1%262',
    'PUT /api/news/seen?mark=12-3-4',
    'PUT /api/news/waiting?id=7&done=false',
    'POST /api/news/undo?what=s12&digest=c0de',
    'POST /api/news/undo?what=u12&digest=c0de&confirmed=I1&confirmed=I%262',
    'POST /api/news/undo?what=u13&digest=c0de&lifted=I1',
  ])
})

test('what the user writes for a search is never in an address', async () => {
  const asked: unknown[] = []
  const note = async (url: RequestInfo | URL, how?: RequestInit) => {
    asked.push(`${how?.method ?? 'GET'} ${url}${how?.body ? ` ${how.body}` : ''}`)
    return Response.json({ told: false })
  }
  await loadResearch(note)
  await addSearch('Où est-il né ?', null, note)
  await addSearch('', 'I&1', note)
  await addSearch('Prouver le lien avec son père', { person: 'I&1', other: 'I&2' }, note)
  await removeSearch(3, note)
  await searchAgain(3, note)
  await moveSearch(3, true, note)
  expect(await replyTo(4, 'Une tante', note)).toBe(false)
  await replyTo(4, null, note)
  await askLater(4, note)
  await setPace({ running: true, start: 1, end: 6, most: 2 }, note)
  await setInstructions('Un registre\nà la fois', note)
  expect(asked).toEqual([
    'GET /api/research',
    'POST /api/research {"question":"Où est-il né ?","person":null}',
    'POST /api/research {"question":"","person":"I&1"}',
    'POST /api/research {"question":"Prouver le lien avec son père","person":"I&1","other":"I&2"}',
    'DELETE /api/research?id=3',
    'PUT /api/research/again?id=3',
    'PUT /api/research/move?id=3&up=true',
    'PUT /api/research/reply?id=4 {"text":"Une tante"}',
    'PUT /api/research/reply?id=4 {"text":null}',
    'PUT /api/research/later?id=4',
    'PUT /api/research/pace?running=true&start=1&end=6&most=2',
    'PUT /api/research/instructions {"text":"Un registre\\nà la fois"}',
  ])
})

test('what the user corrects is never in an address, and a preview says that it is one', async () => {
  const asked: unknown[] = []
  const note = async (url: RequestInfo | URL, how?: RequestInit) => {
    asked.push(`${how?.method ?? 'GET'} ${url}${how?.body ? ` ${how.body}` : ''}`)
    return Response.json({ said: '1850' })
  }
  expect(await understandDate('en 1850', note)).toBe('1850')
  await saveEvent(null, { person: 'I1' }, false, note)
  await saveEvent('E&1', { date: '1850' }, false, note)
  await saveLink('parent', { person: 'I1' }, true, note)
  await saveLink('child', { person: 'I1' }, false, note)
  await takeOff('parent', { link: 3, person: 'I&1' }, true, note)
  await takeOff('event', { id: 'E1', confirmed: ['I1', 'I2'] }, false, note)
  await markPerson('I&1', true, note)
  await markPerson('I&1', false, note)
  expect(asked).toEqual([
    'POST /api/edit/date {"said":"en 1850"}',
    'POST /api/edit/event {"person":"I1"}',
    'PUT /api/edit/event?id=E%261 {"date":"1850"}',
    'POST /api/edit/parent?preview=true {"person":"I1"}',
    'POST /api/edit/child {"person":"I1"}',
    'DELETE /api/edit/parent?link=3&person=I%261&preview=true',
    'DELETE /api/edit/event?id=E1&confirmed=I1&confirmed=I2',
    'PUT /api/edit/private?id=I%261 {"private":true,"lifted":[]}',
    // The form said what can leave again.
    'PUT /api/edit/private?id=I%261 {"private":false,"lifted":["I&1"]}',
  ])
})

test('a document is corrected by its identifier, and nothing said is what is worked out', async () => {
  const asked: unknown[] = []
  const note = async (url: RequestInfo | URL, how?: RequestInit) => {
    asked.push(`${how?.method ?? 'GET'} ${url}${how?.body ? ` ${how.body}` : ''}`)
    return how?.method === 'PUT' && `${url}`.includes('/kind') ? new Response(null, { status: 204 }) : Response.json({})
  }
  await saveDocumentDate('O&1', { version: 'v', date: null }, note)
  await saveKind('O1', 'acte', null, note)
  await saveKind('O1', null, 'acte', note)
  await takeOff('document/person', { id: 'O1', person: 'I1', version: 'v' }, false, note)
  await takeOff('document', { id: 'O1', version: 'v' }, false, note)
  expect(asked).toEqual([
    'PUT /api/edit/document?id=O%261 {"version":"v","date":null}',
    'PUT /api/edit/document/kind?id=O1&kind=acte',
    'PUT /api/edit/document/kind?id=O1&before=acte',
    'DELETE /api/edit/document/person?id=O1&person=I1&version=v',
    'DELETE /api/edit/document?id=O1&version=v',
  ])
})

test('the values of a form go back as they came', async () => {
  const form = { given: 'Aubin\u202e' }
  expect(await loadDocumentForm('O1', async () => Response.json(form))).toEqual(form)
  expect(await loadForm('I1', async () => Response.json(form))).toEqual(form)
})

test('a refusal gives what the screen needs to go on', async () => {
  const now = { version: 'b', given: 'Aubin\u202e' }
  const conflict = async () => Response.json({ detail: 'Comparez.', now, yours: { given: 'Anne' } }, { status: 409 })
  await expect(saveEvent('E1', {}, false, conflict)).rejects.toEqual(new ApiError('Comparez.', 409, { now, yours: { given: 'Anne' } }))
  const dying = async () => Response.json({ detail: 'Confirmez.', dead: [{ id: 'I1', given: 'Anne\u202e' }] }, { status: 409 })
  const error = await saveEvent('E1', {}, false, dying).catch((error) => error)
  expect(error.more.dead).toEqual([{ id: 'I1', given: 'Anne' }])
  const lifting = async () => Response.json({ detail: 'Confirmez.', lifted: [{ id: 'I1', given: 'Anne\u202e', living: true }] }, { status: 409 })
  const other = await undo('u1', 'c0de', {}, lifting).catch((error) => error)
  expect(other.more.lifted).toEqual([{ id: 'I1', given: 'Anne', living: true }])
})

test('a copy of the tree that is late is said once', async () => {
  const late = async () => new Response(null, { status: 204, headers: { 'X-Copy': 'late' } })
  await removePortrait('I1', async () => new Response(null, { status: 204 }))
  expect(copy.late).toBe(false)
  await removePortrait('I1', late)
  expect(copy.late).toBe(true)
  copy.late = false
  await removePortrait('I1', late)
  expect(copy.late).toBe(false)
})

test('the message of the server reaches the user', async () => {
  const refused = async () => Response.json({ detail: 'Introuvable.' }, { status: 404 })
  await expect(loadAncestry(null, refused)).rejects.toEqual(new ApiError('Introuvable.', 404))
})

test('an image says why it did not come', async () => {
  const answers = (status: number) => async () =>
    status === 200 ? new Response('jpeg') : Response.json({ detail: 'Abîmé.' }, { status })
  await expect(checkImage('/a', answers(200))).resolves.toBeUndefined()
  await expect(checkImage('/a', answers(422))).rejects.toEqual(new ApiError('Abîmé.', 422))
  const offline = async () => Promise.reject(new Error('offline'))
  await expect(checkImage('/a', offline)).rejects.toEqual(new ApiError('Le serveur ne répond pas.'))
})

test('a network failure and a broken answer are said the same way', async () => {
  const offline = async () => Promise.reject(new Error('offline'))
  await expect(loadAncestry(null, offline)).rejects.toThrow('Le serveur ne répond pas.')
  const broken = async () => new Response('<html>', { status: 502 })
  await expect(loadAncestry(null, broken)).rejects.toThrow('Le serveur ne répond pas.')
})

test('no text of the tree can turn what is written after it', async () => {
  const places = [{ id: 'I\u202e1', label: 'Ain\u202e', people: ['I\u202e1'] }]
  const tree = async () => Response.json({ surname: 'Aubin\u202e\u2067', living: null, nick: 'أمل', places })
  expect(await loadPerson('I1', tree)).toEqual({
    surname: 'Aubin',
    living: null,
    nick: 'أمل',
    // An identifier goes back to the server: another one would be somebody else.
    places: [{ id: 'I\u202e1', label: 'Ain', people: ['I\u202e1'] }],
  })
})

test('the climb starts, replaces another one, stops, and passes somebody', async () => {
  const asked: string[] = []
  const note = async (address: unknown, init?: RequestInit) => {
    asked.push(`${init?.method} ${address}${init?.body ? ` ${init.body}` : ''}`)
    return init?.method === 'GET' ? Response.json({ climb: null }) : new Response(null, { status: 204 })
  }
  expect(await loadClimb(note)).toBeNull()
  await startClimb('I&1', false, note)
  await startClimb('I&1', true, note)
  await runClimb(false, note)
  await passPerson('I&1', true, note)
  await passPerson('I&1', false, note)
  expect(asked).toEqual([
    'GET /api/climb',
    'POST /api/climb {"person":"I&1","replace":false}',
    'POST /api/climb {"person":"I&1","replace":true}',
    'PUT /api/climb?running=false',
    'PUT /api/climb/pass?id=I%261',
    'DELETE /api/climb/pass?id=I%261',
  ])
})

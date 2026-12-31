import { afterEach, expect, test, vi } from 'vitest'
import { Faces } from './faces'

afterEach(() => {
  vi.unstubAllGlobals()
})

function fakeDom() {
  const asked: string[] = []
  class FakeImage {
    src = ''
    decode() {
      asked.push(this.src)
      return Promise.resolve()
    }
  }
  vi.stubGlobal('Image', FakeImage)
  vi.stubGlobal('document', {
    createElement: () => ({
      width: 0,
      height: 0,
      getContext: () => ({
        arc: () => {},
        clip: () => {},
        drawImage: () => {},
        imageSmoothingQuality: 'high',
      }),
    }),
  })
  return asked
}

test('the same ancestor in several cells is asked for once, and a new version replaces it', async () => {
  const asked = fakeDom()
  const faces = new Faces(() => {})
  const first = '/api/portrait/image?person=I0001&version=1.0'
  expect(faces.get(first, 60)).toBeNull()
  expect(faces.get(first, 60)).toBeNull()
  expect(faces.get(first, 120)).toBeNull()
  faces.load(true)
  expect(asked).toEqual([first])
  await Promise.resolve()
  await Promise.resolve()
  expect(faces.get(first, 60)?.width).toBe(80)

  // After a rotation or a new portrait, the old cached version is replaced.
  const next = '/api/portrait/image?person=I0001&version=1.1'
  expect(faces.get(next, 60)).toBeNull()
  faces.load(true)
  expect(asked).toEqual([first, next])
  await Promise.resolve()
  await Promise.resolve()
  expect(faces.get(next, 60)?.width).toBe(80)
  expect(faces.get(first, 60)).toBeNull()
})

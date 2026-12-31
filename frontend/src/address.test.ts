import { expect, test } from 'vitest'
import { keepAddress, readAddress, writeAddress } from './address'

test('an address says the same thing when it is written again', () => {
  for (const address of [
    '',
    '?centre=I1&personne=I%262',
    '?vue=documents&document=O1&avec=O2&qui=I1&type=acte&lieu=P1&depuis=1800&jusqua=1850&tri=-titre',
    '?vue=index',
    '?vue=flux&centre=I1&personne=I2',
    '?personne=I1&nouveautes=historique&annuler=a12',
    '?vue=documents&recherches=oui',
    '?centre=I1&personne=I2&recherches=inconnu',
    '?vue=lieux&lieu=P1&depuis=1800&jusqua=1850',
    '?vue=liste',
    '?vue=trajets&trajet=lignee~P1~P2&branche=I4&depuis=1701&jusqua=1800',
    '?vue=chronologie&personne=I2&branche=I4&moment=recit~I1~I2&depuis=1701',
  ]) {
    expect(writeAddress(readAddress(address))).toBe(address)
  }
})

test('what is not an address of ours is as if nothing was said', () => {
  expect(readAddress('?vue=ailleurs&depuis=-3&jusqua=1e3&centre=')).toEqual(readAddress(''))
})

test('nothing else goes through the login', () => {
  expect(keepAddress('/', '?centre=I%201&next=https://evil.example')).toBe('/?centre=I%201')
  expect(keepAddress('/', '?personne=I%262&next=x&centre=I1')).toBe('/?centre=I1&personne=I%262')
  expect(keepAddress('/', '?next=//evil.example&centre=')).toBe('/')
  expect(keepAddress('/', '?document=O1&vue=documents')).toBe('/?vue=documents&document=O1')
})

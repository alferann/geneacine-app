export const LOGIN = '/connexion.html'

const SILENT = 'Le serveur ne répond pas.'

/** Whether this browser is signed in, and whether a password was ever chosen. */
export type Session = { open: boolean; password: boolean }

/** Null when the server does not answer. */
export async function readSession(fetcher: typeof fetch = fetch): Promise<Session | null> {
  try {
    const response = await fetcher('/api/session')
    return response.ok ? await response.json() : null
  } catch {
    return null
  }
}

/** Null when it worked, otherwise what to tell the user. */
export async function signIn(
  password: string,
  fetcher: typeof fetch = fetch,
): Promise<string | null> {
  try {
    const response = await fetcher('/api/session', { method: 'POST', body: password })
    if (response.ok) return null
    const detail = (await response.json())?.detail
    return typeof detail === 'string' && detail ? detail : SILENT
  } catch {
    return SILENT
  }
}

/** False when this browser may still be signed in. */
export async function signOut(fetcher: typeof fetch = fetch): Promise<boolean> {
  try {
    const response = await fetcher('/api/session', { method: 'DELETE' })
    // 401: the session had already ended.
    return response.ok || response.status === 401
  } catch {
    return false
  }
}

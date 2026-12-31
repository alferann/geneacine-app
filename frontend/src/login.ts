import { mount } from 'svelte'
import './app.css'
import Login from './Login.svelte'
import { keepAddress } from './address'
import { readSession } from './session'

const session = await readSession()
// A link from another site comes without the cookie, even when signed in.
if (session?.open) location.replace(keepAddress('/'))
else mount(Login, { target: document.getElementById('app')!, props: { session } })

/** The false Codex and Claude of the tests, in place of the true ones: those spend the quotas of the user. */
import { execFile } from 'node:child_process'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { promisify } from 'node:util'

const BACKEND = join(import.meta.dirname, '../../backend')

/** To close once done. */
export async function falseModels() {
  const home = await mkdtemp(join(tmpdir(), 'geneacine-'))
  const env = { ...process.env, HOME: home, PATH: `${join(BACKEND, 'tests/fakes')}:${process.env.PATH}` }
  const run = async (program, ...options) => (await promisify(execFile)(join(BACKEND, '.venv/bin', program), options, { env })).stdout
  const say = async (codex, claude) => {
    await writeFile(join(home, 'codex.json'), JSON.stringify(codex))
    await writeFile(join(home, 'claude.json'), JSON.stringify(claude))
  }
  return {
    run,
    /** The search that comes next, on an invented site with only this page: https://demo.invalid/page.html. */
    async search(page, codex, claude) {
      await say(codex, claude)
      await mkdir(join(home, 'site'), { recursive: true })
      await writeFile(join(home, 'site/page.html'), page)
      return run('python', '-I', join(BACKEND, 'tests/work_with_site.py'), join(home, 'site'))
    },
    /** One thing that waits, done as this says. Claude has no quota left, unless what it does is said. */
    async work(plan, claude = { read: { says: [{ type: 'result', is_error: true, api_error_status: 429 }], code: 1 } }) {
      await say(plan, claude)
      return run('geneacine', 'travailler')
    },
    close: () => rm(home, { recursive: true, force: true }),
  }
}

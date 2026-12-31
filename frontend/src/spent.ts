/** For the tests: the milliseconds of calculation since then. The clock also counts what the machine does for others. */
export function spent(since = 0): number {
  const { user, system } = process.threadCpuUsage()
  return (user + system) / 1000 - since
}

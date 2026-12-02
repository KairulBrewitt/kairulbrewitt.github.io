/**
 * One place that finds Playwright and Chromium, so every script works both on
 * a laptop (npm install in marketing/) and in a Claude Code cloud session,
 * where Playwright is installed globally and must not be installed again.
 */
import { createRequire } from 'node:module'
import { existsSync } from 'node:fs'

let cached = null

export async function playwright() {
  if (cached) return cached
  try {
    cached = await import('playwright')
  } catch {
    const globals = [
      process.env.PLAYWRIGHT_GLOBAL,
      '/opt/node22/lib/node_modules/',
      '/usr/local/lib/node_modules/',
      '/usr/lib/node_modules/',
    ].filter(Boolean)
    for (const dir of globals) {
      try {
        cached = createRequire(dir)('playwright')
        break
      } catch {
        /* try the next one */
      }
    }
  }
  if (!cached) {
    throw new Error('Playwright not found. Run `npm install` in marketing/ and then `npx playwright install chromium`.')
  }
  return cached
}

/** Launches Chromium, preferring a preinstalled build when one exists. */
export async function launch() {
  const { chromium } = await playwright()
  const opts = {}
  if (process.env.CHROME_PATH && existsSync(process.env.CHROME_PATH)) opts.executablePath = process.env.CHROME_PATH
  return chromium.launch(opts)
}

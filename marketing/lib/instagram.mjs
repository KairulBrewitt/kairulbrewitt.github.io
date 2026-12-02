/**
 * A small Instagram Graph API client: trial reel publishing (resumable upload),
 * reel insights, account snapshots and, with Facebook Login tokens, hashtag and
 * business discovery research.
 *
 * Needs, in marketing/.env (never committed) or the environment:
 *   IG_USER_ID       the Instagram professional account id
 *   IG_ACCESS_TOKEN  a token with instagram_business_basic and
 *                    instagram_business_content_publish (Instagram Login), or
 *                    instagram_basic, instagram_content_publish,
 *                    instagram_manage_insights (Facebook Login; set
 *                    graphHost to graph.facebook.com in config.json)
 *
 * The token is only ever sent to the Graph host and the upload host, and is
 * scrubbed from every error message.
 */
import { readFileSync, statSync } from 'node:fs'
import { config, loadEnv } from './data.mjs'

export function client() {
  loadEnv()
  const cfg = config()
  const token = process.env.IG_ACCESS_TOKEN
  const userId = process.env.IG_USER_ID
  if (!token || !userId) {
    throw new Error('Instagram is not connected: set IG_USER_ID and IG_ACCESS_TOKEN in marketing/.env (see .env.example). Until then, post from the Instagram app and record it with `reels posted <id>`.')
  }
  const base = `https://${cfg.graphHost}/${cfg.graphVersion}`
  const scrub = (s) => String(s).split(token).join('***')

  async function call(method, path, params = {}) {
    const url = new URL(`${base}/${path}`)
    const body = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) if (v != null) (method === 'GET' ? url.searchParams : body).set(k, typeof v === 'object' ? JSON.stringify(v) : String(v))
    const res = await fetch(url, { method, headers: { Authorization: `Bearer ${token}` }, body: method === 'GET' ? undefined : body })
    const json = await res.json().catch(() => ({}))
    if (!res.ok || json.error) {
      const e = new Error(scrub(`${method} ${path}: ${json.error?.message || res.status}`))
      e.code = json.error?.code; e.sub = json.error?.error_subcode
      throw e
    }
    return json
  }

  return {
    userId, cfg,
    get: (path, params) => call('GET', path, params),
    post: (path, params) => call('POST', path, params),

    /** Step 1: a REELS container marked as a trial reel, for resumable upload. */
    async createTrialReel({ caption, thumbOffsetMs, graduation = cfg.graduation, trial = true }) {
      const params = { media_type: 'REELS', upload_type: 'resumable', caption, thumb_offset: thumbOffsetMs }
      if (trial) params.trial_params = { graduation_strategy: graduation }
      return call('POST', `${userId}/media`, params)
    },

    /** Step 2: send the MP4 bytes straight from disk. No public URL needed. */
    async upload(container, file) {
      const size = statSync(file).size
      const uri = container.uri || `https://rupload.facebook.com/ig-api-upload/${cfg.graphVersion}/${container.id}`
      const res = await fetch(uri, { method: 'POST', headers: { Authorization: `OAuth ${token}`, offset: '0', file_size: String(size) }, body: readFileSync(file) })
      const json = await res.json().catch(() => ({}))
      if (!res.ok || json.success === false || json.error) throw new Error(scrub(`upload: ${json.error?.message || json.debug_info?.message || res.status}`))
      return json
    },

    /** Step 3: wait for Instagram to finish processing the video. */
    async waitReady(id, { timeoutMs = 10 * 60e3, every = 6e3 } = {}) {
      const t0 = Date.now()
      for (;;) {
        const s = await call('GET', id, { fields: 'status_code,status' })
        if (s.status_code === 'FINISHED') return s
        if (s.status_code === 'ERROR' || s.status_code === 'EXPIRED') throw new Error(`container ${id}: ${s.status_code} ${s.status || ''}`)
        if (Date.now() - t0 > timeoutMs) throw new Error(`container ${id} still ${s.status_code} after ${timeoutMs / 1000}s`)
        await new Promise((r) => setTimeout(r, every))
      }
    },

    /** Step 4: publish. */
    publish: (creationId) => call('POST', `${userId}/media_publish`, { creation_id: creationId }),
    media: (id) => call('GET', id, { fields: 'id,permalink,timestamp,media_product_type,caption' }),
    account: () => call('GET', userId, { fields: 'username,followers_count,media_count' }),

    /**
     * Reel insights. Meta renames and retires metrics often (plays and
     * impressions went in 2025, views replaced them), so ask for the lot and
     * fall back to one at a time for whatever this API version still serves.
     */
    async insights(mediaId, metrics = ['views', 'reach', 'likes', 'comments', 'shares', 'saved', 'total_interactions', 'ig_reels_avg_watch_time', 'ig_reels_video_view_total_time', 'follows', 'profile_visits']) {
      const read = (r) => Object.fromEntries((r.data || []).map((m) => [m.name, m.values?.[0]?.value ?? m.total_value?.value ?? null]))
      try {
        return read(await call('GET', `${mediaId}/insights`, { metric: metrics.join(',') }))
      } catch {
        const out = {}
        for (const m of metrics) {
          try { Object.assign(out, read(await call('GET', `${mediaId}/insights`, { metric: m }))) } catch { /* not served for this media */ }
        }
        return out
      }
    },

    /** Research (Facebook Login only): top posts for a hashtag. */
    async hashtagTop(tag) {
      const h = await call('GET', 'ig_hashtag_search', { user_id: userId, q: tag })
      const id = h.data?.[0]?.id
      if (!id) return []
      const r = await call('GET', `${id}/top_media`, { user_id: userId, fields: 'id,caption,media_type,media_product_type,like_count,comments_count,permalink,timestamp', limit: 50 })
      return r.data || []
    },

    /** Research (Facebook Login only): another professional account's recent posts. */
    async discover(username) {
      const fields = `business_discovery.username(${username}){username,followers_count,media_count,media.limit(40){id,caption,media_type,media_product_type,like_count,comments_count,permalink,timestamp}}`
      const r = await call('GET', userId, { fields })
      return r.business_discovery
    },
  }
}

/** The caption exactly as posted: caption, then the hashtags. */
export const fullCaption = (spec) => [spec.caption, (spec.hashtags || []).map((h) => '#' + h).join(' ')].filter(Boolean).join('\n\n')

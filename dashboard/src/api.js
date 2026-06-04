// API base + a tiny polling hook. VITE_API_URL is injected at build time.
import { useEffect, useState } from 'react'

export const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'
export const DEFAULT_STORE_ID = import.meta.env.VITE_STORE_ID || 'ST1008'
export const STORE_ID = DEFAULT_STORE_ID
export const STORE_IDS = (import.meta.env.VITE_STORE_IDS || 'ST1007,ST1008')
  .split(',')
  .map((id) => id.trim())
  .filter(Boolean)

export async function getJSON(path) {
  const res = await fetch(`${API_URL}${path}`)
  if (!res.ok) throw new Error(`${path} -> ${res.status}`)
  return res.json()
}

// Poll an endpoint every `ms` and expose {data, error, connected}.
export function usePoll(path, ms = 3000) {
  const [data, setData] = useState(null)
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let alive = true
    const tick = () =>
      getJSON(path)
        .then((d) => { if (alive) { setData(d); setConnected(true) } })
        .catch(() => { if (alive) setConnected(false) })
    tick()
    const id = setInterval(tick, ms)
    return () => { alive = false; clearInterval(id) }
  }, [path, ms])

  return { data, connected }
}

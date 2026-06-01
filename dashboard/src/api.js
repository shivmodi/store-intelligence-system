// Centralised API/WebSocket base URLs.
// VITE_API_URL is injected at build/run time (see docker-compose / .env).
export const API_URL =
  import.meta.env.VITE_API_URL || 'http://localhost:8000'

export const WS_URL = API_URL.replace(/^http/, 'ws') + '/ws/stream'

export async function getJSON(path) {
  const res = await fetch(`${API_URL}${path}`)
  if (!res.ok) throw new Error(`${path} -> ${res.status}`)
  return res.json()
}

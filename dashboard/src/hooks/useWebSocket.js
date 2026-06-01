import { useEffect, useRef, useState } from 'react'
import { WS_URL } from '../api'

// Connects to the backend WebSocket, auto-reconnects with backoff, and exposes
// the latest tick payload plus a rolling buffer of recent live events.
export function useWebSocket(maxEvents = 30) {
  const [connected, setConnected] = useState(false)
  const [tick, setTick] = useState(null)
  const [liveEvents, setLiveEvents] = useState([])
  const wsRef = useRef(null)
  const retryRef = useRef(0)

  useEffect(() => {
    let stopped = false

    const connect = () => {
      if (stopped) return
      const ws = new WebSocket(WS_URL)
      wsRef.current = ws

      ws.onopen = () => {
        setConnected(true)
        retryRef.current = 0
      }

      ws.onmessage = (msg) => {
        try {
          const data = JSON.parse(msg.data)
          setTick(data)
          if (data.events && data.events.length) {
            setLiveEvents((prev) =>
              [...data.events.reverse(), ...prev].slice(0, maxEvents))
          }
        } catch (e) {
          /* ignore malformed frame */
        }
      }

      ws.onclose = () => {
        setConnected(false)
        if (stopped) return
        const delay = Math.min(1000 * 2 ** retryRef.current, 10000)
        retryRef.current += 1
        setTimeout(connect, delay)
      }

      ws.onerror = () => ws.close()
    }

    connect()
    return () => {
      stopped = true
      wsRef.current && wsRef.current.close()
    }
  }, [maxEvents])

  return { connected, tick, liveEvents }
}

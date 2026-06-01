// Live annotated frame. Prefers the WebSocket-delivered base64 frame; falls
// back to polling the /frame MJPEG-style endpoint if the socket has none yet.
import { useEffect, useState } from 'react'
import { API_URL } from '../api'

export default function VideoFeed({ frame, cameraOnline }) {
  const [fallback, setFallback] = useState(null)

  useEffect(() => {
    if (frame) return // socket is supplying frames
    const id = setInterval(() => {
      setFallback(`${API_URL}/frame?t=${Date.now()}`)
    }, 1000)
    return () => clearInterval(id)
  }, [frame])

  const src = frame ? `data:image/jpeg;base64,${frame}` : fallback

  return (
    <div className="card">
      <h2>
        Live Feed{' '}
        <span style={{ color: cameraOnline ? 'var(--green)' : 'var(--red)' }}>
          ● {cameraOnline ? 'LIVE' : 'OFFLINE'}
        </span>
      </h2>
      {src ? (
        <img className="feed-img" src={src} alt="store feed" />
      ) : (
        <div className="feed-placeholder">No frame available</div>
      )}
    </div>
  )
}

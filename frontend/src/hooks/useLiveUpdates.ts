import { useEffect, useState } from 'react'
import type { Item } from '../api/types'

const RECONNECT_DELAY = 2_000

/**
 * Keeps the live updates connection open. `onOpen` also runs after each reconnection, because
 * updates sent in between are lost. Both functions must stay the same between renders.
 */
export function useLiveUpdates(onOpen: () => void, onUpdate: (item: Item) => void): { connected: boolean } {
  const [connected, setConnected] = useState(true)

  useEffect(() => {
    let source: EventSource
    let timer: number | undefined

    function connect() {
      source = new EventSource('/events')
      source.onopen = () => {
        setConnected(true)
        onOpen()
      }
      source.addEventListener('item_updated', (event) => onUpdate(JSON.parse(event.data)))
      source.onerror = () => {
        setConnected(false)
        // The browser reconnects by itself after a dropped connection, but gives up after an
        // error response, which is what Vite sends while the backend is stopped.
        if (source.readyState === EventSource.CLOSED) timer = window.setTimeout(connect, RECONNECT_DELAY)
      }
    }

    connect()
    return () => {
      window.clearTimeout(timer)
      source.close()
    }
  }, [onOpen, onUpdate])

  return { connected }
}

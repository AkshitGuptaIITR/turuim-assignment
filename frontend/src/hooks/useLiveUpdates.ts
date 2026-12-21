import { useEffect, useState } from 'react'
import type { Item } from '../api/types'

const RECONNECT_DELAY = 2_000

/**
 * Keeps the live updates connection open. `onOpen` runs when the connection opens and after each
 * reconnection, because updates sent in between are lost. Both functions must stay the same between renders.
 */
export function useLiveUpdates(onOpen: () => void, onUpdate: (item: Item) => void): { connected: boolean } {
  const [connected, setConnected] = useState(true)

  useEffect(() => {
    let source: EventSource
    let timer: number | undefined
    let closed = false
    let needsInitialLoad = true

    function connect() {
      source = new EventSource('/events')
      source.onopen = () => {
        if (closed) return
        needsInitialLoad = false
        setConnected(true)
        onOpen()
      }
      source.addEventListener('item_updated', (event) => {
        if (!closed) onUpdate(JSON.parse(event.data))
      })
      source.onerror = () => {
        if (closed) return
        setConnected(false)
        // If the initial stream fails (e.g. backend is stopped), still trigger the initial load
        // once so the UI shows the load error instead of staying on "Loading…".
        if (needsInitialLoad) {
          needsInitialLoad = false
          onOpen()
        }
        // The browser reconnects by itself after a dropped connection, but gives up after an
        // error response, which is what Vite sends while the backend is stopped.
        if (source.readyState === EventSource.CLOSED) timer = window.setTimeout(connect, RECONNECT_DELAY)
      }
    }

    connect()
    return () => {
      closed = true
      window.clearTimeout(timer)
      source.close()
    }
  }, [onOpen, onUpdate])

  return { connected }
}

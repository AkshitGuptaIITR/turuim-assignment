import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // Same origin for the browser, so the backend needs no CORS setup.
    proxy: {
      '/ingest': backend,
      '/items': backend,
      '/query': backend,
      '/messages': backend,
      '/events': {
        target: backend,
        configure: (proxy) => {
          // If the backend stops, Vite would leave this connection open, and the app would never reconnect.
          proxy.on('proxyRes', (fromBackend, _request, toBrowser) => {
            fromBackend.on('close', () => {
              if (!fromBackend.complete) toBrowser.destroy()
            })
          })
        },
      },
    },
  },
})

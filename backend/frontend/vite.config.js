import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The backend the dev server forwards to: another port with API_TARGET, when
// 5001 is taken.
const api = process.env.API_TARGET ?? 'http://localhost:5001'

export default defineConfig({
  plugins: [react()],
  build: {
    sourcemap: true,
  },
  server: {
    proxy: {
      // Everything FastAPI serves besides the SPA shell goes to the backend on
      // port 5001: the API and its OpenAPI docs.
      '/api': api,
      '/docs': api,
      '/redoc': api,
      '/openapi.json': api,
    }
  }
})

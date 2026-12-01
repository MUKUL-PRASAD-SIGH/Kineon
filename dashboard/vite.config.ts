import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Forward only the API the dashboard uses: doctor routes, the capture labeller at /capture and the guardian page.
// The phone uses the backend directly.
const proxy = {
  '^/v1/(doctor|links|verify)(/|$)': 'http://localhost:8000',
  '^/v2/(capture|model|patients|alerts|doctor|auth|guardian)(/|$)': 'http://localhost:8000',
}

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
})

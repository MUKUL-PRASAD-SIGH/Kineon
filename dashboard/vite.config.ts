import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Forward only the API the dashboard uses: doctor routes, the capture labeller at /capture and the guardian page.
// The phone uses the backend directly.
// KINEON_API points it at another backend, e.g. a throwaway demo one: KINEON_API=http://localhost:8794 npm run dev
const api = process.env.KINEON_API ?? 'http://localhost:8000'
const proxy = {
  '^/v1/(doctor|links|verify)(/|$)': api,
  '^/v2/(capture|model|patients|alerts|doctor|auth|guardian)(/|$)': api,
}

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
})

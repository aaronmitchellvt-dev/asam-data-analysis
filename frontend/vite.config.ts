import tailwindcss from '@tailwindcss/vite'
import { tanstackRouter } from '@tanstack/router-plugin/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [
    // Must come before react(): generates src/routeTree.gen.ts from the files in src/routes/
    tanstackRouter({ target: 'react', autoCodeSplitting: true }),
    react(),
    tailwindcss(),
  ],
  server: {
    port: 5173,
    strictPort: true, // the S3 CORS rule allows exactly http://localhost:5173
    // The browser calls /api/... on this dev server, which forwards it to Flask.
    // Same origin for the browser, so no CORS needed for API calls.
    proxy: { '/api': 'http://localhost:5000' },
  },
})

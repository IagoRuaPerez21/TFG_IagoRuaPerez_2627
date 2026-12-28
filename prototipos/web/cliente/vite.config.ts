import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    vue(),
    vueDevTools(),
  ],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    proxy: {
      // En desarrollo, Vite sirve la página en el puerto 5173 y el servidor FastAPI
      // está en el 8000. El cliente siempre se conecta a /ws de su propia dirección
      // y Vite lo redirige a FastAPI. Sin ws: true solo redirigiría peticiones HTTP
      // normales y el WebSocket no llegaría a conectar.
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
})

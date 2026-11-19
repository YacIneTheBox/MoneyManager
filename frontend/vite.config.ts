import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/settings': 'http://127.0.0.1:8000',
      '/fixed-bills': 'http://127.0.0.1:8000',
      '/savings-goals': 'http://127.0.0.1:8000',
      '/merchant-rules': 'http://127.0.0.1:8000',
      '/calendar': 'http://127.0.0.1:8000',
      '/budget': 'http://127.0.0.1:8000',
      '/events': 'http://127.0.0.1:8000',
      '/transactions': 'http://127.0.0.1:8000',
      '/health': 'http://127.0.0.1:8000',
      '/auth': 'http://127.0.0.1:8000',
      '/accounts': 'http://127.0.0.1:8000',
      '/bank': 'http://127.0.0.1:8000',
      '/ai': 'http://127.0.0.1:8000',
      '/assistant': 'http://127.0.0.1:8000',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
});

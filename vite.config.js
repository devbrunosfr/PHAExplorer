import { defineConfig } from 'vite';

export default defineConfig({
  base: './',
  server: {
    host: '127.0.0.1', port: 3000, strictPort: true,
    allowedHosts: process.env.ML_PREVIEW_HOST ? [process.env.ML_PREVIEW_HOST] : [],
    proxy: {
      '/api/ml': {
        target: process.env.ML_PROXY_TARGET || 'http://127.0.0.1:5001',
        changeOrigin: false,
        rewrite: (path) => path.replace(/^\/api\/ml/, ''),
      },
      '/api/assistant': {
        target: process.env.ASSISTANT_PROXY_TARGET || 'http://127.0.0.1:5001',
        changeOrigin: false,
      },
    },
  },
  preview: { host: '127.0.0.1', port: 3000, strictPort: true },
  build: { rollupOptions: { output: { manualChunks: { three: ['three'] } } } },
});

import { defineConfig } from 'vite';
import { resolve } from 'node:path';

export default defineConfig({
  build: {
    rollupOptions: {
      input: {
        main: resolve(__dirname, 'index.html'),
        blog: resolve(__dirname, 'blog/index.html'),
        sedona: resolve(__dirname, 'blog/sedona-medalhao/index.html'),
        azsamples: resolve(__dirname, 'blog/azure-maps-em-python/index.html'),
      },
    },
  },
});

import type { ClientRequest, IncomingMessage } from 'node:http';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

/**
 * Development server: the Studio talks only to the Bioimage Agent server
 * (REST, WebSocket events, MCP and health endpoints). `BIA_DEV_SERVER`
 * overrides the default local server address.
 */
const target = process.env.BIA_DEV_SERVER ?? 'http://127.0.0.1:8765';
const targetOrigin = new URL(target).origin;
const DEV_PORT = 5173;
const DEV_ORIGINS = new Set([`http://127.0.0.1:${DEV_PORT}`, `http://localhost:${DEV_PORT}`]);

/**
 * The server accepts state-changing requests and WebSocket upgrades only from
 * the origin it serves. A request from the development Studio is presented
 * with the server's origin; any other Origin is forwarded unchanged, so the
 * server still rejects cross-site requests that reach it through this proxy.
 */
function presentTrustedOrigin(proxyReq: ClientRequest, req: IncomingMessage): void {
  const origin = req.headers.origin;
  if (typeof origin === 'string' && DEV_ORIGINS.has(origin.toLowerCase())) proxyReq.setHeader('origin', targetOrigin);
}

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: DEV_PORT,
    strictPort: true,
    proxy: {
      '/api': {
        target,
        ws: true,
        changeOrigin: true,
        configure: (proxy) => {
          proxy.on('proxyReq', presentTrustedOrigin);
          proxy.on('proxyReqWs', presentTrustedOrigin);
        },
      },
      '/mcp': { target, changeOrigin: true },
      '/health': { target, changeOrigin: true },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: true,
    chunkSizeWarningLimit: 2000,
  },
  test: {
    include: ['src/**/*.test.ts'],
    environment: 'node',
  },
});

import { readFileSync } from 'node:fs'
import { Agent } from 'node:https'
import { networkInterfaces } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ command, mode, isPreview }) => {
  const config = {
    plugins: [react(), tailwindcss()],
    resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  }
  if (command !== 'serve' || isPreview !== false) return config

  const { NETSTORAGE_API_INTERFACE, NETSTORAGE_API_ORIGIN, NETSTORAGE_CERT_DIR } = loadEnv(
    mode, fileURLToPath(new URL('.', import.meta.url)), 'NETSTORAGE_',
  )
  if (!NETSTORAGE_CERT_DIR) {
    throw new Error('Set NETSTORAGE_CERT_DIR in .env.local to the directory containing ca.crt and client.pem')
  }

  const target = new URL(NETSTORAGE_API_ORIGIN || 'https://45.130.43.27:8443')
  if (target.protocol !== 'https:') throw new Error('NETSTORAGE_API_ORIGIN must use HTTPS')
  const ca = readFileSync(join(NETSTORAGE_CERT_DIR, 'ca.crt'))
  const pem = readFileSync(join(NETSTORAGE_CERT_DIR, 'client.pem'))
  const agent = new Agent({ ca, cert: pem, key: pem })
  if (NETSTORAGE_API_INTERFACE) {
    const createConnection = agent.createConnection.bind(agent)
    agent.createConnection = (options, callback) => {
      // The interface can receive a new IPv4 address while Vite is running.
      const localAddress = networkInterfaces()[NETSTORAGE_API_INTERFACE]
        ?.find(address => address.family === 'IPv4' && !address.internal)?.address
      return createConnection({ ...options, localAddress }, callback)
    }
  }

  return {
    ...config,
    server: {
      host: '127.0.0.1',
      cors: false,
      proxy: {
        '/api/v1/': {
          target: target.origin,
          changeOrigin: true,
          secure: true,
          agent,
        },
      },
    },
  }
})

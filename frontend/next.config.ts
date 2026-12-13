import type { NextConfig } from 'next'

const backendOrigin = (
  process.env.BACKEND_INTERNAL_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  'http://127.0.0.1:8000'
)
  .replace('://localhost', '://127.0.0.1')
  .replace(/\/+$/, '')

const nextConfig: NextConfig = {
  reactStrictMode: true,
  output: 'standalone',
  async rewrites() {
    return [
      { source: '/health', destination: `${backendOrigin}/health` },
      { source: '/api/:path*', destination: `${backendOrigin}/api/:path*` },
    ]
  },
}

export default nextConfig

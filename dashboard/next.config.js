/** @type {import('next').NextConfig} */
const nextConfig = {
  // Allow cross connections or proxy logic if required
  async rewrites() {
    return [
      {
        source: '/api/chat',
        destination: 'http://127.0.0.1:8080/chat'
      },
      {
        source: '/api/stats',
        destination: 'http://127.0.0.1:8000/stats'
      }
    ]
  }
}

module.exports = nextConfig

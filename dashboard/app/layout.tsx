import type { Metadata } from 'next'
import './globals.css'

export const metadata: Metadata = {
  title: 'Hermes FinanceBot',
  description: 'Powered by Hermes LLM Optimization',
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en">
      <body className="bg-gray-900 text-white flex h-screen overflow-hidden">
        {children}
      </body>
    </html>
  )
}

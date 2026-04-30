'use client'

import React, { useState, useEffect } from 'react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts'
import ReactMarkdown from 'react-markdown'
import SplitDemo from './components/SplitDemo'

type Message = {
  role: 'user' | 'assistant'
  content: string
  cache_tier?: string
  latency_ms?: number
  cost_saved?: number
}

const PRESET_QUESTIONS = [
  "What is EMI?",
  "Calculate EMI on 50 lakh home loan for 20 years at 8.5%",
  "Compare PPF vs ELSS for tax saving",
  "What is repo rate and how does it affect home loans?",
  "What is CIBIL score and how to improve it?",
  "Explain SIP in mutual funds",
]

function Badge({ tier }: { tier: string }) {
  let color = 'bg-gray-600'
  let label = 'API CALL'
  if (tier === 'L0_EXACT') {
    color = 'bg-green-600'
    label = 'L0 EXACT'
  } else if (tier === 'L1_FINGERPRINT') {
    color = 'bg-blue-600'
    label = 'L1 FINGERPRINT'
  } else if (tier === 'L2_SEMANTIC') {
    color = 'bg-yellow-600'
    label = 'L2 SEMANTIC'
  }
  return (
    <span className={`px-2 py-1 text-xs font-bold rounded ${color}`}>
      {label}
    </span>
  )
}

export default function Page() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [stats, setStats] = useState<any>(null)

  useEffect(() => {
    const fetchStats = async () => {
      try {
        const res = await fetch('http://localhost:8000/stats')
        if (res.ok) {
          const data = await res.json()
          console.log('Stats data:', data)
          setStats(data)
        } else {
          console.error('Stats fetch failed with status:', res.status)
        }
      } catch (e) {
        console.error('Stats fetch error:', e)
      }
    }
    fetchStats()
    const timer = setInterval(fetchStats, 2000)
    return () => clearInterval(timer)
  }, [])

  const sendMessage = async (text: string) => {
    if (!text.trim()) return

    const newMsgs: Message[] = [...messages, { role: 'user', content: text }]
    setMessages(newMsgs)
    setInput('')

    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 
            'Content-Type': 'application/json',
            'Authorization': 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJkZW1vX3VzZXIifQ.RXI-5tTkZ_EX2xL3JoI0YkFFeZSBAISQTL9VhVxxo7U'
        },
        body: JSON.stringify({
          system: "You are a helpful Indian finance assistant. Answer concisely.",
          messages: newMsgs,
          source_feature: "financebot_chat",
          source_user_id: "demo_user"
        })
      })
      const data = await res.json()
      // assuming structure returned based on pipeline expectations
      setMessages([...newMsgs, { 
        role: 'assistant', 
        content: data.response || data.normalized_prompt || "Processed Request", // Adjust as per gate response
        cache_tier: data.cache_tier || 'MISS',
        latency_ms: data.latency_actual_ms || 0,
        cost_saved: data.cost_saved_usd || 0
      }])
    } catch (e) {
      setMessages([...newMsgs, { role: 'assistant', content: 'Connection error' }])
    }
  }

  return (
    <div className="flex w-full h-full">
      {/* Left panel */}
      <div className="w-[40%] border-r border-gray-700 flex flex-col bg-white text-black h-full">
        <div className="p-4 border-b border-gray-200 flex-shrink-0">
          <h1 className="text-xl font-extrabold text-blue-900">Hermes FinanceBot</h1>
          <p className="text-sm text-gray-500">Powered by Hermes LLM Optimization</p>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.map((m, i) => (
            <div key={i} className={`p-3 rounded-lg max-w-[85%] ${m.role === 'user' ? 'bg-blue-100 ml-auto' : 'bg-gray-100 mr-auto'}`}>
              <div className="font-bold text-xs text-gray-400 mb-1 tracking-wider uppercase">{m.role === 'user' ? 'You' : 'Bot'}</div>
              {m.role === 'assistant' ? (
                <div className="text-sm prose prose-sm max-w-none"><ReactMarkdown>{m.content}</ReactMarkdown></div>
              ) : (
                <div className="text-sm">{m.content}</div>
              )}
              {m.role === 'assistant' && m.cache_tier && (
                <div className="mt-2 flex items-center space-x-2">
                  <Badge tier={m.cache_tier} />
                  <span className="text-xs text-gray-500">{m.latency_ms?.toFixed(0)} ms latency</span>
                  {m.cost_saved && m.cost_saved > 0 ? (
                    <span className="text-xs font-bold text-green-600">${m.cost_saved.toFixed(5)} saved</span>
                  ) : null}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="p-4 border-t border-gray-200">
          <div className="flex flex-wrap gap-2 mb-4">
            {PRESET_QUESTIONS.map(q => (
              <button 
                key={q} 
                onClick={() => sendMessage(q)}
                className="bg-gray-100 hover:bg-gray-200 text-xs px-2 py-1 rounded-full border border-gray-300"
              >
                {q}
              </button>
            ))}
          </div>
          <div className="flex">
            <input 
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && sendMessage(input)}
              className="flex-1 border border-gray-300 rounded-l px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-blue-500"
              placeholder="Ask a finance question..."
            />
            <button 
              onClick={() => sendMessage(input)}
              className="bg-blue-600 text-white px-4 py-2 font-bold rounded-r"
            >
              Send
            </button>
          </div>
        </div>
      </div>

      {/* Right panel */}
      <div className="w-[60%] p-6 flex flex-col overflow-y-auto bg-gray-900 h-full text-white">
        <h2 className="text-2xl font-bold mb-6">Live Metrics Dashboard</h2>

        <div className="grid grid-cols-3 gap-4 mb-8">
          <div className="bg-gray-800 p-4 rounded-lg shadow border border-gray-700">
            <h3 className="text-sm text-gray-400">Cache Hit Rate</h3>
            <p className="text-3xl font-bold text-green-400">
              {stats ? (stats.cache_hit_rate * 100).toFixed(1) : 0}%
            </p>
          </div>
          <div className="bg-gray-800 p-4 rounded-lg shadow border border-gray-700">
            <h3 className="text-sm text-gray-400">Total Cost Saved</h3>
            <p className="text-3xl font-bold text-green-400">
              ${stats ? stats.total_cost_saved_usd?.toFixed(4) : "0.0000"}
            </p>
          </div>
          <div className="bg-gray-800 p-4 rounded-lg shadow border border-gray-700">
            <h3 className="text-sm text-gray-400">Avg Latency</h3>
            <p className="text-3xl font-bold text-white">
              {stats ? (stats.avg_latency_ms || 0).toFixed(0) : 0} ms
            </p>
          </div>
          <div className="bg-gray-800 p-4 rounded-lg shadow border border-gray-700">
            <h3 className="text-sm text-gray-400">Answer Quality Score</h3>
            <p className="text-3xl font-bold text-blue-400">
              {stats ? (stats.avg_quality_score?.toFixed(2) || "1.00") : "1.00"} / 1.0
            </p>
          </div>
          <div className="bg-gray-800 p-4 rounded-lg shadow border border-gray-700 col-span-2">
            <h3 className="text-sm text-gray-400 mb-2">Model Tier Distribution</h3>
            <div className="flex gap-4">
              {['TIER1', 'TIER2', 'TIER3'].map(t => (
                <div key={t} className="flex-1">
                  <div className="text-xs text-gray-400 mb-1">{t}</div>
                  <div className="h-2 w-full bg-gray-700 rounded overflow-hidden">
                    <div 
                      className="h-full bg-blue-500" 
                      style={{ width: `${stats && stats.total_requests ? ((stats.tier_distribution?.[t] || 0) / stats.total_requests * 100) : 0}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="flex-1 bg-gray-800 p-4 rounded-lg shadow border border-gray-700 mb-6 min-h-[300px]">
          <h3 className="text-sm text-gray-400 mb-4">Cost Over Time (USD)</h3>
          <ResponsiveContainer width="100%" height="80%">
            <LineChart data={stats?.cost_history || []}>
              <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
              <XAxis dataKey="request_num" stroke="#9CA3AF" />
              <YAxis stroke="#9CA3AF" />
              <Tooltip contentStyle={{ backgroundColor: '#1F2937', border: 'none', color: '#fff' }} />
              <Legend />
              <Line type="monotone" dataKey="unoptimized" stroke="#ef4444" name="Unoptimized Cost" strokeWidth={2} dot={false} />
              <Line type="monotone" dataKey="optimized" stroke="#10b981" name="Hermes Cost" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>

        <SplitDemo stats={stats} />
      </div>
    </div>
  )
}

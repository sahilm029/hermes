'use client'
import React, { useState, useEffect } from 'react'

export default function SplitDemo({ stats }: { stats: any }) {
  const [simulatedCost, setSimulatedCost] = useState(0)

  useEffect(() => {
    const timer = setInterval(() => {
      setSimulatedCost(prev => prev + 0.002)
    }, 1000)
    return () => clearInterval(timer)
  }, [])

  const hermesCost = stats?.total_cost_actual_usd || 0

  return (
    <div className="bg-gray-800 p-4 rounded-lg shadow border border-gray-700 flex flex-col">
      <h3 className="text-xl font-bold text-center mb-6">Split Screen Demo</h3>
      <div className="flex w-full items-center justify-between space-x-8 text-center flex-1">
        <div className="flex-1 border-r border-gray-700 pr-8">
          <h4 className="text-lg text-red-400 font-bold mb-4">Without Hermes</h4>
          <div className="text-3xl">${simulatedCost.toFixed(4)}</div>
          <p className="text-sm text-gray-500 mt-2">Cost grows blindly.</p>
        </div>
        
        <div className="flex-none px-4 flex flex-col items-center">
          <div className="font-bold text-gray-400 text-sm uppercase">Savings Difference</div>
          <div className="text-4xl text-green-500 font-extrabold my-2">
            ${Math.max(0, simulatedCost - hermesCost).toFixed(4)}
          </div>
        </div>

        <div className="flex-1 pl-8">
          <h4 className="text-lg text-green-400 font-bold mb-4">With Hermes</h4>
          <div className="text-3xl">${hermesCost.toFixed(4)}</div>
          <p className="text-sm text-gray-500 mt-2">Cache warming flattens the curve.</p>
        </div>
      </div>
    </div>
  )
}
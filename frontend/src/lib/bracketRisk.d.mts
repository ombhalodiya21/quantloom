export interface BracketRiskInput {
  side: 'BUY' | 'SELL'
  entry: string
  quantity: string
  takeProfit?: string
  stopLoss?: string
}

export interface BracketRiskResult {
  riskAmount: string | null
  targetReward: string | null
  notional: string
  riskReward: string | null
  takeProfitDelta: string | null
  stopLossDelta: string | null
}

export function calculateBracketRisk(input: BracketRiskInput): BracketRiskResult

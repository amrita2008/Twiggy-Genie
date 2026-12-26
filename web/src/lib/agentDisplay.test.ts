import { describe, expect, it } from 'vitest'
import {
  assistantErrorCopy,
  friendlyToolError,
  isSafetyCode,
  summarizeToolResult,
  toolLabel,
} from './agentDisplay'

describe('agent display helpers', () => {
  it('maps tool names to friendly activity labels', () => {
    expect(toolLabel('search_restaurants')).toBe('Searching restaurants')
    expect(toolLabel('unknown_tool')).toBe('Working on your request')
  })

  it('marks allergen and approval errors as safety blocks', () => {
    expect(isSafetyCode('ALLERGEN_CONFLICT')).toBe(true)
    expect(isSafetyCode('UNKNOWN_TOOL:drop_table')).toBe(true)
    expect(isSafetyCode('MCP_TIMEOUT')).toBe(false)
  })

  it('returns plain safety copy without raw codes', () => {
    expect(friendlyToolError('DIET_CONFLICT')).toBe('This dish does not match your diet.')
    expect(friendlyToolError('ALLERGEN_CONFLICT')).toContain('declared allergens')
    expect(friendlyToolError('SOMETHING_NEW')).toBe('That action could not be completed.')
  })

  it('summarizes real tool results for the activity card', () => {
    expect(
      summarizeToolResult('search_restaurants', { results: [{ restaurant_id: 'R1' }] }),
    ).toBe('1 restaurant found')
    expect(summarizeToolResult('preview_order', { total_inr: 240 })).toBe('Summary ready · ₹240')
    expect(
      summarizeToolResult('place_order', { id: 'o1', status: 'PLACED' }),
    ).toBe('Order placed and confirmed')
    expect(
      summarizeToolResult('track_order', { status: 'PREPARING', eta_minutes_remaining: 12 }),
    ).toBe('Status: preparing · 12 min remaining')
  })

  it('gives a clear message when the LLM is not configured', () => {
    expect(assistantErrorCopy('LLM_NOT_CONFIGURED')).toContain('not configured')
    expect(assistantErrorCopy('RATE_LIMITED')).toContain('Too many requests')
    expect(assistantErrorCopy('CUSTOM', 'Short message')).toBe('Short message')
  })
})

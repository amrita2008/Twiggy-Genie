import { describe, expect, it } from 'vitest'
import { resolveApiUrl } from './api'

describe('resolveApiUrl', () => {
  it('keeps relative paths for same-origin deployments', () => {
    expect(resolveApiUrl('/api/cart', '')).toBe('/api/cart')
  })

  it('prefixes the configured backend base URL and trims trailing slashes', () => {
    expect(resolveApiUrl('/api/cart', 'https://api.example.com/')).toBe(
      'https://api.example.com/api/cart',
    )
    expect(resolveApiUrl('api/cart', 'https://api.example.com')).toBe(
      'https://api.example.com/api/cart',
    )
  })
})

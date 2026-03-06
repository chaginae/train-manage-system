import { useState, useCallback } from 'react'

const API_BASE = '/api'

export function useApi() {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)

  const fetchJson = useCallback(async (url, options = {}) => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetch(url, { ...options, headers: { 'Content-Type': 'application/json', ...options.headers } })
      if (!res.ok) throw new Error(res.statusText)
      return await res.json()
    } catch (e) {
      setError(e.message)
      return null
    } finally {
      setLoading(false)
    }
  }, [])

  const fetchBlob = useCallback(async (url, options = {}) => {
    setLoading(true)
    setError(null)
    try {
      const res = await fetch(url, { ...options, headers: { 'Content-Type': 'application/json', ...options.headers } })
      if (!res.ok) throw new Error(res.statusText)
      return await res.blob()
    } catch (e) {
      setError(e.message)
      return null
    } finally {
      setLoading(false)
    }
  }, [])

  return { fetchJson, fetchBlob, loading, error, API_BASE }
}

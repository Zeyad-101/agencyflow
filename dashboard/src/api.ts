import { useEffect, useState } from "react"

export async function get(path: string, signal: AbortSignal) {
  const response = await fetch("/v1/clients" + path, { signal, cache: "no-store" })
  if (!response.ok) throw new Error("Unable to load records")
  return response.json()
}

// Discard stale responses and never render the previous client's data while switching.
export function useRecords<T>(key: string, load: (signal: AbortSignal) => Promise<T>) {
  const [state, set] = useState<{ key: string; data?: T; error?: boolean }>()
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    load(signal).then(data => {
      if (!signal.aborted) set({ key, data })
    }).catch(() => {
      if (!signal.aborted) set({ key, error: true })
    })
    return () => controller.abort()
  }, [key])
  return state?.key === key ? state : {}
}

import { useCallback, useEffect, useState } from 'react'
import { errorMessage } from '../api/client'

/**
 * Loads a list when the app opens, and again whenever `load` is called. Each response is merged into
 * what is already shown, because live updates and new answers can arrive before it.
 * `fetchList` and `merge` must stay the same between renders.
 */
export function useLoadedList<T>(fetchList: () => Promise<T[]>, merge: (current: T[], incoming: T[]) => T[]) {
  const [list, setList] = useState<T[]>([])
  const [loaded, setLoaded] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const response = await fetchList()
      setList((current) => merge(current, response))
      setLoaded(true)
      setLoadError(null)
    } catch (error) {
      setLoadError(errorMessage(error))
    }
  }, [fetchList, merge])

  useEffect(() => {
    void load()
  }, [load])

  const add = useCallback((incoming: T[]) => setList((current) => merge(current, incoming)), [merge])

  return { list, setList, loaded, loadError, load, add }
}

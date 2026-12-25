import { useEffect, useRef, useState, useSyncExternalStore } from 'react'

const query = '(max-width: 759px)'

/** Phones get a list and a date box in place of the board. */
export const useNarrow = () =>
  useSyncExternalStore(
    (tell) => {
      const m = window.matchMedia(query)
      m.addEventListener('change', tell)
      return () => m.removeEventListener('change', tell)
    },
    () => window.matchMedia(query).matches,
  )

/** Width of an element in pixels, so that text in a drawing keeps its size. */
export function useWidth<T extends Element>(start: number) {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(start)
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === 'undefined') return
    const watch = new ResizeObserver(([entry]) => entry && setWidth(entry.contentRect.width))
    watch.observe(ref.current)
    return () => watch.disconnect()
  }, [])
  return [ref, width] as const
}

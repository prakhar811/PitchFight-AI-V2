import { useEffect, useRef, useState } from 'react'

const DURATION_MS = 700

function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

// One small, isolated rAF loop per mount, torn down on unmount — not a
// continuous animation. Respects prefers-reduced-motion by rendering the
// final value immediately (set at init, no animation effect runs at all).
export function CountUpNumber({ value, className }: { value: number; className?: string }) {
  const [display, setDisplay] = useState(() => (prefersReducedMotion() ? value : 0))
  const frame = useRef<number | undefined>(undefined)

  useEffect(() => {
    if (prefersReducedMotion()) return

    const start = performance.now()
    const step = (now: number) => {
      const progress = Math.min((now - start) / DURATION_MS, 1)
      setDisplay(Math.round(value * progress))
      if (progress < 1) frame.current = requestAnimationFrame(step)
    }
    frame.current = requestAnimationFrame(step)
    return () => {
      if (frame.current) cancelAnimationFrame(frame.current)
    }
  }, [value])

  return <span className={className}>{display}</span>
}

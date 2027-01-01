const BAR_HEIGHTS = [40, 70, 100, 55, 85, 45, 65]

// Decorative "listening" indicator — reinforces the live-session moment
// without implying real audio capture (V2 is text-only). Pure CSS
// animation; the global prefers-reduced-motion override in index.css
// freezes it for anyone who's asked for less motion.
export function Waveform({ className = '' }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={`flex h-4 items-end gap-[3px] ${className}`}
    >
      {BAR_HEIGHTS.map((height, index) => (
        <span
          key={index}
          className="w-[3px] rounded-full bg-red-500/70 motion-safe:animate-pulse"
          style={{
            height: `${height}%`,
            animationDuration: '1100ms',
            animationDelay: `${index * 90}ms`,
          }}
        />
      ))}
    </span>
  )
}

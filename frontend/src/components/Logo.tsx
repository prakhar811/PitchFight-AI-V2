// The PF mark used across the sidebar, landing header and auth panel —
// a red tile with a slanted "PF" monogram, matching the references'
// brand lockup. Pure CSS/SVG, no image asset.
export function LogoMark({ size = 40 }: { size?: number }) {
  return (
    <span
      aria-hidden
      className="inline-flex shrink-0 items-center justify-center rounded-[6px] bg-red-500 font-display font-black text-text-inverse"
      style={{
        width: size,
        height: size,
        fontSize: size * 0.44,
        letterSpacing: '-0.06em',
        transform: 'skewX(-8deg)',
        boxShadow: '0 0 22px -6px var(--pf-red-glow)',
      }}
    >
      <span style={{ transform: 'skewX(8deg)' }}>PF</span>
    </span>
  )
}

export function Wordmark({
  size = 'md',
  tagline,
}: {
  size?: 'sm' | 'md' | 'lg'
  tagline?: string
}) {
  const markSize = size === 'lg' ? 48 : size === 'sm' ? 30 : 40
  const textSize = size === 'lg' ? 'text-2xl' : size === 'sm' ? 'text-base' : 'text-xl'

  return (
    <div className="flex items-center gap-3">
      <LogoMark size={markSize} />
      <div className="leading-none">
        <div className={`font-display font-extrabold tracking-tight text-text-primary ${textSize}`}>
          PitchFight <span className="text-red-500">AI</span>
        </div>
        {tagline && <div className="pf-meta mt-1.5">{tagline}</div>}
      </div>
    </div>
  )
}

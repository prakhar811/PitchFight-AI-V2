import { JUDGE_DISPLAY_NAME, judgeAssetUrl, type JudgePersonaType } from '../lib/judgeAssets'

// The avatar assets are square headshots with generous headroom, so at
// small sizes the face becomes a dark speck. This crops in on the upper
// third so the judge stays recognizable in lists, chat bubbles and chips.
export function JudgeAvatar({
  personaType,
  size = 36,
  decorative = true,
  className = '',
}: {
  personaType: JudgePersonaType | string
  size?: number
  decorative?: boolean
  className?: string
}) {
  const name = JUDGE_DISPLAY_NAME[personaType as JudgePersonaType] ?? 'Judge'

  return (
    <span
      className={`relative inline-block shrink-0 overflow-hidden rounded-full bg-surface-2 ${className}`}
      style={{ width: size, height: size }}
    >
      <img
        src={judgeAssetUrl(personaType, 'avatar')}
        alt={decorative ? '' : name}
        aria-hidden={decorative || undefined}
        loading="lazy"
        className="h-full w-full scale-[1.45] object-cover object-[center_18%]"
      />
    </span>
  )
}

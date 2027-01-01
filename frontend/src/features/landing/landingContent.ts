import { Mic, ShieldQuestion, Target } from 'lucide-react'
import type { JudgePersonaType } from '../../lib/judgeAssets'

// Landing-only presentational copy. Nothing here is fabricated product
// data — the focus tags and round count are the same real facts already
// shown on the setup/arena screens (JUDGE_FOCUS_TAGS, MAX_BATTLE_ROUNDS);
// this is just prose built from them for the marketing page.

export const STEPS = [
  {
    n: '01',
    icon: Mic,
    title: 'Pitch your vision',
    body: 'Present your idea, market and plan in a real-world scenario.',
  },
  {
    n: '02',
    icon: ShieldQuestion,
    title: 'Face the questions',
    body: 'Get tough, unscripted follow-ups from AI judges with different perspectives.',
  },
  {
    n: '03',
    icon: Target,
    title: 'Sharpen your story',
    body: 'Receive a detailed scorecard and actionable feedback on every dimension.',
  },
] as const

// One signature opening line per judge — same interrogation style as their
// real JUDGE_FOCUS_TAGS, written as a spoken question for the hero/judge
// cards.
export const JUDGE_SIGNATURE_QUESTION: Record<JudgePersonaType, string> = {
  skeptical_vc: 'What stops a bigger player from building this tomorrow?',
  technical_judge: "Walk me through why this couldn't just be a script.",
  hackathon_judge: 'Show me it working. Right now.',
}

export const JUDGE_PRESSURE_STYLE: Record<JudgePersonaType, string> = {
  skeptical_vc: 'Presses on market size, moat, and revenue logic.',
  technical_judge: 'Tests whether AI is even necessary here.',
  hackathon_judge: 'Wants the demo working, not the deck.',
}

export const MAX_BATTLE_ROUNDS = 6

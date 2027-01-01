import type { PitchCreate } from '../../types/api'

// Local-only placeholder content for "Use sample pitch" — never sent to
// the backend until the user actually submits the form themselves.
export const SAMPLE_PITCH: PitchCreate = {
  startup_name: 'StudyPlanner AI',
  problem: 'Students struggle to plan study schedules around deadlines and energy levels.',
  target_users: 'College students juggling multiple courses',
  solution: "An AI planner that adapts a student's study schedule daily based on progress.",
  why_ai: "Static planners don't adapt; an AI planner reschedules automatically as plans slip.",
  traction: '300 student signups from two campuses',
  competitors: 'Notion, Google Calendar, generic to-do apps',
  ask: '$25k pre-seed to fund the first semester pilot',
}

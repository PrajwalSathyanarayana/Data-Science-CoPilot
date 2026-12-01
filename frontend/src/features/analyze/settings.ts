import type { AnalysisSettings } from '@/api/analyze'

import { AUTO } from './TargetPicker'

// Turn the answers into the settings the server understands
export function settingsFrom(target: string, answers: Record<string, string>, hypotheses: number, models: number) {
  const settings: AnalysisSettings = { hypothesis_count: hypotheses, model_rec_count: models }
  if (target !== AUTO) settings.target_column = target
  const units: Record<string, string> = {}
  for (const [setting, option] of Object.entries(answers)) {
    if (setting === 'date_dayfirst') settings.date_dayfirst = option === 'day_first'
    else if (setting.startsWith('units.')) units[setting.slice('units.'.length)] = option
  }
  if (Object.keys(units).length) settings.units = units
  return settings
}

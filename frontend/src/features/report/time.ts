// Times shown on the report pages: the time an analysis has taken, and what is left of a guest's report.

export function elapsedText(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`
}

export function timeLeft(expiresIso: string, now: number) {
  const minutes = Math.max(0, Math.floor((Date.parse(expiresIso) - now) / 60000))
  return { days: Math.floor(minutes / 1440), hours: Math.floor((minutes % 1440) / 60), minutes: minutes % 60 }
}

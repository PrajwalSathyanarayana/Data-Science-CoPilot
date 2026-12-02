// The password rule. Supabase itself enforces 8+ characters with letters and digits; this page also refuses the
// easy guesses below, before anything is sent. A script calling Supabase directly can skip these page checks.

const COMMON = new Set([
  'password',
  'password1',
  'passw0rd',
  '12345678',
  '123456789',
  '1234567890',
  'qwerty123',
  'qwertyuiop',
  'iloveyou',
  'letmein1',
  'admin123',
  'welcome1',
  'abc12345',
  '11111111',
  'football1',
  'monkey123',
  'dragon123',
  'sunshine1',
  'strata123',
  'password123',
  'qwerty12',
  'baseball1',
  'trustno1',
  'princess1',
])
const RUNS = ['abcdefghijklmnopqrstuvwxyz', '01234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm']

export interface PasswordCheck {
  key: 'length' | 'mix' | 'common' | 'sequence' | 'repeat' | 'personal'
  ok: boolean
  text: string
}

function hasRun(lower: string): boolean {
  for (let i = 0; i + 4 <= lower.length; i++) {
    const part = lower.slice(i, i + 4)
    const back = [...part].reverse().join('')
    if (RUNS.some((run) => run.includes(part) || run.includes(back))) return true
  }
  return false
}

// Each rule and whether the password meets it. `personal` holds the names, username and email's first part.
export function passwordChecks(password: string, personal: string[]): PasswordCheck[] {
  const lower = password.toLowerCase()
  const typed = password.length > 0
  const mine = personal.filter((p) => p.length >= 3).some((p) => lower.includes(p.toLowerCase()))
  return [
    { key: 'length', ok: password.length >= 8 && password.length <= 72, text: '8 to 72 characters' },
    { key: 'mix', ok: /[A-Za-z]/.test(password) && /\d/.test(password), text: 'At least one letter and one number' },
    { key: 'common', ok: typed && !COMMON.has(lower), text: 'Not a commonly used password' },
    { key: 'sequence', ok: typed && !hasRun(lower), text: 'No runs like 1234, abcd or qwer' },
    { key: 'repeat', ok: typed && !/(.)\1\1\1/.test(password), text: 'No character 4 times in a row' },
    { key: 'personal', ok: typed && !mine, text: "Doesn't contain your name, username or email" },
  ]
}

// 0 (nothing typed) to 4 (strong), for the meter under the password
export function passwordStrength(password: string, checks: PasswordCheck[]): 0 | 1 | 2 | 3 | 4 {
  if (!password) return 0
  // Too short, or no letter-and-number mix: Supabase itself would refuse it
  if (checks.some((c) => (c.key === 'length' || c.key === 'mix') && !c.ok)) return 1
  const met = checks.filter((c) => c.ok).length
  if (met <= 3) return 1
  if (met <= 5) return 2
  return password.length >= 12 ? 4 : 3
}

export const STRENGTH_LABELS = ['', 'Too weak', 'Weak', 'Good', 'Strong'] as const

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@.]+$/
// A few well-known throwaway inboxes, refused on the page; the server's sign-up check has the full list
const THROWAWAY = /@(mailinator\.com|guerrillamail\.com|10minutemail\.com|yopmail\.com|tempmail\.com|trashmail\.com)$/i

export function emailProblem(email: string, signingUp: boolean): string | null {
  const value = email.trim()
  if (!value) return 'Enter your email address.'
  if (!EMAIL.test(value)) return 'Enter a valid email address, like name@example.com.'
  if (signingUp && THROWAWAY.test(value)) {
    return "Please use a permanent email address. Temporary inboxes can't be used to sign up."
  }
  return null
}

export const USERNAME_RULE = /^[A-Za-z0-9_]{3,30}$/

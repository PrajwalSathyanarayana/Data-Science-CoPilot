// Supabase's sign-in errors in plain words. A wrong email or password gets one message either way, so the page
// never says whether an account exists for an email.

const MESSAGES: Record<string, string> = {
  invalid_credentials: "That email and password don't match an account. Check them and try again.",
  email_not_confirmed: 'Confirm your email first: open the link we sent you, then sign in.',
  user_already_exists: 'An account with this email already exists. Sign in instead.',
  email_exists: 'An account with this email already exists. Sign in instead.',
  weak_password: 'That password is too easy to guess. Please choose another.',
  same_password: 'Choose a password different from your current one.',
  over_request_rate_limit: 'Too many tries. Please wait a minute and try again.',
  over_email_send_rate_limit: 'Too many emails sent. Please wait a few minutes and try again.',
  captcha_failed: "The bot check didn't pass. Please try again.",
  mfa_verification_failed: "That code didn't work. Check your authenticator app and try again.",
  mfa_challenge_expired: 'That code expired. Enter the new one your app shows.',
  otp_expired: 'That link has expired. Ask for a new one.',
  identity_already_exists: 'That sign-in is already linked to another Strata account.',
  manual_linking_disabled: "Linking that sign-in isn't turned on yet. Please use email instead.",
  signup_disabled: "New accounts can't be created right now. Please try again later.",
  anonymous_provider_disabled: "Guest sessions aren't turned on yet. Please sign up instead.",
  reauthentication_needed: 'For your safety, sign out and sign in again, then change your password.',
  single_identity_not_deletable: "This is your only way to sign in, so it can't be removed.",
  insufficient_aal: 'Enter your two-step sign-in code first: sign out and sign in again.',
  mfa_factor_name_conflict: 'An authenticator app is already being set up. Cancel it and try again.',
}
const FALLBACK = 'Something went wrong while signing in. Please try again.'

export function authMessage(error: unknown): string {
  if (!error || typeof error !== 'object') return FALLBACK
  const { code, status, message } = error as { code?: unknown; status?: unknown; message?: unknown }
  if (typeof code === 'string' && MESSAGES[code]) return MESSAGES[code]
  // Messages Strata's own sign-up check sends back through Supabase (a refused email, too many accounts) are
  // written for people; anything from a server fault stays generic
  if (typeof status === 'number' && status >= 400 && status < 500 && typeof message === 'string' && message) {
    return message
  }
  return FALLBACK
}

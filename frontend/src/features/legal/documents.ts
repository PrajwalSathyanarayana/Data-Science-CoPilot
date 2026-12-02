import privacyText from '../../../../legal/privacy.md?raw'
import termsText from '../../../../legal/terms.md?raw'

import { type LegalDoc, parseLegal } from './legalText'

// The two committed legal files, read once when the Legal page's code loads. Editing a file in legal/ changes the
// site on the next build, with no copy of the text to keep in step.
export const LEGAL_DOCS: Record<'privacy' | 'terms', LegalDoc> = {
  privacy: parseLegal(privacyText, 'privacy'),
  terms: parseLegal(termsText, 'terms'),
}

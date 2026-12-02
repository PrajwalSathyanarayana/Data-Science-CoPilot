// The account page's three kinds of button: the main action, a quieter one, and an outlined one (Cancel)

const BASE =
  'inline-flex min-h-11 items-center justify-center gap-2 rounded-[10px] text-[15px] disabled:cursor-not-allowed'

export const BUTTON = {
  primary: `${BASE} bg-primary px-[18px] font-semibold text-on-primary disabled:opacity-60`,
  secondary: `${BASE} border border-line-strong bg-raised px-3.5 text-text disabled:opacity-60`,
  plain: `${BASE} border border-line-strong bg-transparent px-4 text-text disabled:opacity-60`,
}

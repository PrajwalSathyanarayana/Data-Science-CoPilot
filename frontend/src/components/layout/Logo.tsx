import mark from '@/assets/brand/strata-mark.svg'

// The Strata mark with the wordmark as text (Inter), so it is crisp at any size and the same on every device.
export function Logo({ size = 'md' }: { size?: 'sm' | 'md' }) {
  const small = size === 'sm'
  return (
    <span className="flex items-center gap-2.5">
      <img src={mark} alt="" width={small ? 30 : 36} height={small ? 26 : 32} className="block" />
      <span className={`font-semibold tracking-tight text-text ${small ? 'text-base' : 'text-[21px]'}`}>Strata</span>
    </span>
  )
}

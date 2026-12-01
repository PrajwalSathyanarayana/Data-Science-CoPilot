import { JOURNEY } from './content'

// "One number, from your file to your report": the steps light up in turn while a dot travels down them.
export function TrustJourney() {
  return (
    <figure className="m-0 flex flex-col gap-3.5 rounded-[14px] border border-line bg-surface p-5">
      <figcaption className="text-[13px] font-semibold tracking-[0.08em] text-faint uppercase">
        One number, from your file to your report
      </figcaption>
      <div className="relative flex flex-col gap-2.5 pl-6.5">
        <span aria-hidden="true" className="absolute top-[8%] bottom-[8%] left-2 w-0.5 bg-line" />
        <span aria-hidden="true" className="journey-dot absolute left-[3px] size-3 rounded-full bg-primary" />
        {JOURNEY.map((step, i) => (
          <div
            key={step.label}
            className="journey-step flex flex-col gap-1 rounded-[10px] px-3.5 py-2.5"
            style={{ animationDelay: `${i * 1.5}s` }}
          >
            <span className={`text-[13px] font-semibold ${step.color}`}>{step.label}</span>
            <span className="font-mono text-sm text-text">{step.value}</span>
          </div>
        ))}
      </div>
      <p className="m-0 text-[13px] text-faint">From the weather sample: rainfall_mm, insight 3.</p>
    </figure>
  )
}

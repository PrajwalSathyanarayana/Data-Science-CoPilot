// Stands in for a page that is still being built, so every address already works. Each one is replaced by its
// real page in a later step.
export function Placeholder({ title }: { title: string }) {
  return (
    <section className="mx-auto max-w-[880px] px-6 py-16">
      <h1 className="m-0 text-3xl font-bold">{title}</h1>
      <p className="mt-3 text-muted">This page is being built.</p>
    </section>
  )
}

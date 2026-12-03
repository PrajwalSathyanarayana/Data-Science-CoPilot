// The home page's fixed text. The four samples are made-up datasets; each opens a real Strata report, made once by
// scripts/make_examples.py (the slugs match backend/utils/examples.py, which a backend test checks).

export const SAMPLES = [
  {
    slug: 'hospital-readmissions',
    domain: 'Healthcare',
    band: 'bg-band-1',
    file: 'hospital_readmissions.xlsx',
    type: 'Excel',
    question: 'Which patients are readmitted within 30 days?',
    shows: 'A yes/no outcome that is rare, a long-tailed length of stay, and an Excel file.',
  },
  {
    slug: 'online-orders',
    domain: 'Retail',
    band: 'bg-band-3',
    file: 'online_orders.csv',
    type: 'CSV',
    question: 'What drives the value of an order?',
    shows: 'Predicting a number, with straight-line, curved and outlier-driven links between columns.',
  },
  {
    slug: 'city-energy-daily',
    domain: 'Energy',
    band: 'bg-band-4',
    file: 'city_energy_daily.csv',
    type: 'CSV',
    question: 'How does daily power use follow the weather?',
    shows: 'Day-first dates, trends over time, missing sensor days and a heatwave spike.',
  },
  {
    slug: 'customer-usage',
    domain: 'Subscriptions',
    band: 'bg-band-5',
    file: 'customer_usage.csv',
    type: 'CSV',
    question: 'What drives how much a customer spends each month?',
    shows: 'No column chosen, so Strata suggests one: monthly spend. Placeholders like "?" and a mostly empty column.',
  },
] as const

export const STEPS = [
  {
    color: 'text-band-1-ink',
    title: 'Upload your file',
    text: 'A CSV or Excel file. Strata checks it in a second, with no AI, and shows which columns can be predicted.',
  },
  {
    color: 'text-band-3-ink',
    title: 'Answer only what it needs',
    text: 'Pick the column to predict, or let Strata suggest one. If your dates or units are unclear, it asks; otherwise there is nothing to fill in.',
  },
  {
    color: 'text-band-5',
    title: 'Read your report',
    text: 'Insights, interactive charts, hypotheses and models to try, ready in about a minute. Download the PDF and the notebook.',
  },
] as const

export const TRUST = [
  {
    title: 'Python calculates every number',
    text: 'Means, correlations, outliers and percentages are computed with pandas and SciPy on every row of your file.',
  },
  {
    title: 'Every number is checked against your data',
    text: 'An insight whose numbers do not match the calculations is rewritten or removed before you see it.',
  },
  {
    title: 'You can re-run it yourself',
    text: 'The notebook re-computes the numbers from your file, so anyone can check the report.',
  },
] as const

// One real number from the weather sample (insight 3), followed from the file to the report
export const JOURNEY = [
  { color: 'text-band-1-ink', label: 'Your file', value: 'rainfall_mm, 340 rows' },
  { color: 'text-band-3-ink', label: 'Python calculates', value: 'mean = 4.59, median = 1.00' },
  { color: 'text-band-4', label: 'AI explains', value: '"... mean 4.59 vs median 1.00 ..."' },
  { color: 'text-band-5', label: 'Strata checks, then shows it', value: '4.59 and 1.00 match the calculation' },
] as const

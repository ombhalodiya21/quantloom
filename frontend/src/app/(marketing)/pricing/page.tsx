import Link from 'next/link'

const FEATURES = [
  ['Self-hosted', 'Unlimited', 'Included', 'Included'],
  ['Strategy IDE and backtests', 'Included', 'Included', 'Included'],
  ['Bring your own broker/data keys', 'Included', 'Included', 'Included'],
  ['Hosted workspace', 'Self-managed', 'Managed', 'Managed'],
  ['Shared team controls', '—', '—', 'Included'],
  ['Support', 'Community', 'Email', 'Priority'],
]

export default function PricingPage() {
  return <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8"><p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-emerald)]">Straightforward choices</p><h1 className="mt-3 font-display text-4xl font-semibold">Choose where QuantLoom runs.</h1><p className="mt-3 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">The self-hosted core is $0 forever. Hosted options are presented as availability tiers; contact us for current plans and pricing.</p><div className="mt-9 grid gap-4 md:grid-cols-3">{[
    { name: 'Self-Hosted Open Source', price: '$0 Forever', note: 'Run it on infrastructure you control.', items: ['MIT-licensed core', 'Docker and OCI ARM64', 'BYOK broker integrations'] },
    { name: 'Pro Cloud', price: 'Early access', note: 'A managed workspace for individual research.', items: ['Managed workspace', 'Personal projects', 'Email support'] },
    { name: 'Team / Institutional', price: 'Contact for pricing', note: 'Shared operations for research teams.', items: ['Shared workspaces', 'Team access controls', 'Priority support'] },
  ].map((tier) => <article key={tier.name} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"><h2 className="text-sm font-semibold">{tier.name}</h2><p className="mt-4 font-display text-2xl font-semibold">{tier.price}</p><p className="mt-2 min-h-10 text-xs text-[var(--text-muted)]">{tier.note}</p><ul className="mt-5 space-y-2 text-xs">{tier.items.map((item) => <li key={item} className="border-t border-[var(--border-subtle)] pt-2">{item}</li>)}</ul><Link href={tier.name.startsWith('Self') ? '/lab' : '/contact'} className="mt-6 inline-flex rounded-md bg-[var(--accent-blue)] px-3 py-2 text-xs font-semibold text-[var(--text-on-accent)]">{tier.name.startsWith('Self') ? 'Get started' : 'Contact us'}</Link></article>)}</div><h2 className="mt-14 font-display text-2xl font-semibold">Feature comparison</h2><div className="mt-4 overflow-x-auto rounded-xl border border-[var(--border-subtle)]"><table className="w-full min-w-[620px] border-collapse text-left text-xs"><thead className="bg-[var(--bg-elevated)]"><tr>{['Feature', 'Self-hosted', 'Pro Cloud', 'Team / Institutional'].map((title) => <th key={title} className="px-4 py-3 font-mono text-[10px] uppercase tracking-wide">{title}</th>)}</tr></thead><tbody>{FEATURES.map((row) => <tr key={row[0]} className="border-t border-[var(--border-subtle)]">{row.map((value, index) => <td key={index} className="px-4 py-3">{value}</td>)}</tr>)}</tbody></table></div></div>
}

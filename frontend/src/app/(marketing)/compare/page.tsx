const ROWS = [
  ['Source and control', 'Open source; self-hostable', 'Hosted platform', 'You own each component'],
  ['Strategy runtime', 'Python sandbox and editor', 'Platform-specific research tools', 'Choose, patch, and operate'],
  ['Data and brokerage', 'Bring your own providers', 'Platform integrations', 'Build each integration'],
  ['Operations', 'Docker and OCI ARM64', 'Managed service', 'Your monitoring and deploys'],
  ['Cost model', 'Core software $0; infra is yours', 'Plan and data costs vary', 'Engineering and infra costs'],
]

export default function ComparePage() {
  return <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8"><p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-blue)]">Build vs buy</p><h1 className="mt-3 font-display text-4xl font-semibold">Compare workflow tradeoffs.</h1><p className="mt-3 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">This is a high-level workflow comparison. Product features and plans change; verify each provider’s current documentation before choosing.</p><div className="mt-8 overflow-x-auto rounded-xl border border-[var(--border-subtle)]"><table className="w-full min-w-[760px] border-collapse text-left text-xs"><thead className="bg-[var(--bg-elevated)]"><tr>{['Dimension', 'QuantLoom', 'QuantConnect', 'DIY Python scripts'].map((title) => <th key={title} className="px-4 py-3 font-mono text-[10px] uppercase">{title}</th>)}</tr></thead><tbody>{ROWS.map((row) => <tr key={row[0]} className="border-t border-[var(--border-subtle)]">{row.map((value, index) => <td key={index} className="px-4 py-4 leading-5">{value}</td>)}</tr>)}</tbody></table></div><p className="mt-4 text-[10px] leading-5 text-[var(--text-muted)]">QuantConnect is a separate product and is not affiliated with QuantLoom. This comparison does not rank investment results.</p></div>
}

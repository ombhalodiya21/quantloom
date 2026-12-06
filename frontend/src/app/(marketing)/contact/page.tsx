import { ContactForm } from '@/components/marketing/ContactForm'

export default function ContactPage() {
  return <div className="mx-auto grid max-w-5xl gap-10 px-5 py-14 sm:px-8 md:grid-cols-[0.8fr_1.2fr]"><section><p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-blue)]">Contact</p><h1 className="mt-3 font-display text-4xl font-semibold">Send a project note.</h1><p className="mt-4 text-sm leading-6 text-[var(--text-muted)]">Ask about the open-source project, report a documentation issue, or share a product question. Please do not send credentials or account details.</p></section><ContactForm /></div>
}

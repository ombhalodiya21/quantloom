import { SignInForm } from '@/components/marketing/SignInForm'

export default function SignInPage() {
  return <div className="mx-auto max-w-xl px-5 py-16 sm:px-8"><p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-blue)]">Workspace access</p><h1 className="mt-3 font-display text-4xl font-semibold">Sign in to QuantLoom.</h1><SignInForm /></div>
}

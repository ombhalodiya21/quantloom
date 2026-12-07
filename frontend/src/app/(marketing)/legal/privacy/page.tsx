import type { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Privacy Policy',
  description: 'How QuantLoom handles BYOK Fernet encryption, OAuth scopes, and GDPR exports.',
}

export default function PrivacyPage() {
  return (
    <article className="mx-auto max-w-3xl space-y-6 px-5 py-14 sm:px-8">
      <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
        Legal &amp; Security
      </p>
      <h1 className="font-display text-4xl font-semibold">Privacy Policy</h1>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">1. BYOK MultiFernet Encryption at Rest</h2>
        <p className="text-sm leading-6 text-[var(--text-muted)]">
          Broker secrets (Binance API secret, Kotak Neo MPIN/TOTP, Telegram bot tokens, and webhook
          URLs) are encrypted using PBKDF2-HMAC-SHA256 derived MultiFernet keys before database
          storage and scrubbed from logs.
        </p>
      </section>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">2. Minimal OAuth Scopes</h2>
        <p className="text-sm leading-6 text-[var(--text-muted)]">
          Optional Google and GitHub sign-in requests strictly basic profile identity (`email`,
          `name`) for session creation without accessing private repositories or external files.
        </p>
      </section>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">3. Data Export &amp; Account Deletion (GDPR)</h2>
        <p className="text-sm leading-6 text-[var(--text-muted)]">
          Self-hosted operators and signed-in users can export projects, backtests, and account
          records or permanently delete their account and associated credentials via Profile Settings.
        </p>
      </section>
    </article>
  )
}

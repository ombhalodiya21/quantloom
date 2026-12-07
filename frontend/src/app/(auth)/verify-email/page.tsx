'use client'

import { Suspense } from 'react'
import { useSearchParams } from 'next/navigation'
import { EmailVerificationFlow } from '@/components/auth/EmailVerificationFlow'

function VerifyEmailContent() {
  const search = useSearchParams()
  return <EmailVerificationFlow token={search.get('token') || ''} />
}

export default function VerifyEmailPage() {
  return <Suspense fallback={<main className="min-h-screen bg-[var(--bg-canvas)]" />}>
    <VerifyEmailContent />
  </Suspense>
}

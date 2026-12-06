import { Suspense } from 'react'
import { AuthForm } from '@/components/auth/AuthForm'
export default function VerifyEmailPage() { return <Suspense><AuthForm mode="verify-email" /></Suspense> }

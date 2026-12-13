import { NextRequest, NextResponse } from 'next/server'

const PROTECTED_PATHS = [
  '/lab',
  '/projects',
  '/settings',
  '/live',
  '/org',
  '/pipeline',
  '/resources',
  '/admin',
]
const AUTH_ENTRY_PATHS = ['/login', '/signup']

function isJwtUnexpired(token: string | undefined): boolean {
  if (!token) return false
  const parts = token.split('.')
  if (parts.length !== 3) return false
  try {
    const b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = b64.padEnd(b64.length + ((4 - (b64.length % 4)) % 4), '=')
    const payload = JSON.parse(atob(padded)) as { exp?: number }
    if (typeof payload.exp !== 'number') return false
    return payload.exp * 1000 > Date.now() + 5000
  } catch {
    return false
  }
}

function safeNextPath(raw: string | null): string {
  if (!raw || !raw.startsWith('/') || raw.startsWith('//')) return '/lab'
  return raw
}

export function middleware(request: NextRequest) {
  const path = request.nextUrl.pathname
  const sessionCookie = request.cookies.get('quantloom_session')?.value

  if (PROTECTED_PATHS.some((prefix) => path === prefix || path.startsWith(`${prefix}/`))) {
    if (!sessionCookie) {
      const login = new URL('/login', request.url)
      login.searchParams.set('next', path)
      return NextResponse.redirect(login)
    }
  }

  if (AUTH_ENTRY_PATHS.some((prefix) => path === prefix)) {
    if (isJwtUnexpired(sessionCookie)) {
      const target = safeNextPath(request.nextUrl.searchParams.get('next'))
      return NextResponse.redirect(new URL(target, request.url))
    }
  }

  return NextResponse.next()
}

export const config = {
  matcher: ['/((?!api|_next/static|_next/image|favicon.ico|.*\\..*).*)'],
}

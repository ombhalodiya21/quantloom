import { NextRequest, NextResponse } from 'next/server'

const protectedPaths = ['/lab', '/projects', '/settings', '/live', '/org', '/pipeline', '/resources', '/admin']

export function middleware(request: NextRequest) {
  const path = request.nextUrl.pathname
  if (protectedPaths.some((prefix) => path === prefix || path.startsWith(`${prefix}/`))) {
    if (!request.cookies.get('quantloom_session')?.value) {
      const login = new URL('/login', request.url)
      login.searchParams.set('next', path)
      return NextResponse.redirect(login)
    }
  }
  return NextResponse.next()
}

export const config = { matcher: ['/((?!api|_next/static|_next/image|favicon.ico|.*\\..*).*)'] }

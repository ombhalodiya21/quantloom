import type { MetadataRoute } from 'next'
import { loadAllDocs } from '@/lib/docs'
import { MARKETING_ARTICLES } from '@/lib/marketingArticles'

export default function sitemap(): MetadataRoute.Sitemap {
  const baseUrl = process.env.NEXT_PUBLIC_SITE_URL || 'http://localhost:3000'
  const staticRoutes = [
    '',
    '/pricing',
    '/compare',
    '/about',
    '/contact',
    '/status',
    '/strategies',
    '/samples',
    '/learn',
    '/data',
    '/blog',
    '/docs',
    '/changelog',
    '/community/forum',
    '/community/research',
    '/legal/terms',
    '/legal/privacy',
    '/legal/disclaimer',
  ]

  const docs = loadAllDocs().map((d) => `/docs/${d.slug}`)
  const blog = MARKETING_ARTICLES.map((a) => `/blog/${a.slug}`)

  return [...staticRoutes, ...docs, ...blog].map((route) => ({
    url: `${baseUrl}${route}`,
    changeFrequency: route === '' || route === '/strategies' ? 'daily' : 'weekly',
    priority: route === '' ? 1.0 : route.startsWith('/docs') ? 0.8 : 0.7,
  }))
}

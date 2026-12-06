import type { Metadata } from 'next'
import Link from 'next/link'
import { notFound } from 'next/navigation'
import { MARKETING_ARTICLES } from '@/lib/marketingArticles'

export function generateStaticParams() {
  return MARKETING_ARTICLES.map(({ slug }) => ({ slug }))
}

export async function generateMetadata({ params }: { params: Promise<{ slug: string }> }): Promise<Metadata> {
  const { slug } = await params
  const article = MARKETING_ARTICLES.find((item) => item.slug === slug)
  return article ? { title: `${article.title} | QuantLoom`, description: article.summary } : { title: 'Article not found | QuantLoom' }
}

export default async function BlogArticlePage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params
  const article = MARKETING_ARTICLES.find((item) => item.slug === slug)
  if (!article) notFound()
  return <article className="mx-auto max-w-3xl px-5 py-14 sm:px-8"><Link href="/blog" className="font-mono text-[10px] text-[var(--accent-blue)]">← All research notes</Link><p className="mt-8 font-mono text-[10px] uppercase tracking-widest text-[var(--accent-emerald)]">{article.category} · {article.readTime}</p><h1 className="mt-3 font-display text-4xl font-semibold leading-tight">{article.title}</h1><p className="mt-4 border-b border-[var(--border-subtle)] pb-7 text-sm leading-6 text-[var(--text-muted)]">{article.summary}</p><div className="space-y-8 py-8">{article.sections.map(({ heading, body }) => <section key={heading}><h2 className="font-display text-xl font-semibold">{heading}</h2><p className="mt-3 text-sm leading-7 text-[var(--text-muted)]">{body}</p></section>)}</div>{article.source && <p className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-xs leading-5">Primary source: <a href={article.source.href} target="_blank" rel="noreferrer" className="text-[var(--accent-blue)] underline">{article.source.label}</a></p>}<p className="mt-8 border-t border-[var(--border-subtle)] pt-5 text-[10px] leading-5 text-[var(--text-muted)]">This article is educational information, not investment, legal, or regulatory advice. Trading can result in loss.</p></article>
}

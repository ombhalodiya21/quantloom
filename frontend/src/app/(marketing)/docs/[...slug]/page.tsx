import { notFound } from 'next/navigation'
import { DocsPortalShell } from '@/components/docs/DocsPortalShell'
import { loadAllDocs, loadDocBySlug } from '@/lib/docs'

export function generateStaticParams() {
  return loadAllDocs().map((doc) => ({ slug: [doc.slug] }))
}

export default async function DocsArticlePage({
  params,
}: {
  params: Promise<{ slug: string[] }>
}) {
  const { slug } = await params
  const joined = slug.join('/')
  const docs = loadAllDocs()
  const activeDoc = loadDocBySlug(joined) || loadDocBySlug(slug[0] || '')
  if (!activeDoc) {
    notFound()
  }
  return <DocsPortalShell docs={docs} activeDoc={activeDoc} />
}

import { DocsPortalShell } from '@/components/docs/DocsPortalShell'
import { loadAllDocs } from '@/lib/docs'

export default function DocsIndexPage() {
  const docs = loadAllDocs()
  const activeDoc = docs[0]
  if (!activeDoc) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16 text-center text-sm text-[var(--text-muted)]">
        Documentation content unavailable.
      </div>
    )
  }
  return <DocsPortalShell docs={docs} activeDoc={activeDoc} />
}

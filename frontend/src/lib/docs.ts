import fs from 'node:fs'
import path from 'node:path'

export interface DocHeading {
  id: string
  text: string
  level: 2 | 3
}

export interface DocPage {
  slug: string
  title: string
  category: string
  order: number
  summary: string
  content: string
  headings: DocHeading[]
}

function resolveDocsDirectory(): string {
  const candidates = [
    path.join(process.cwd(), 'content', 'docs'),
    path.join(process.cwd(), 'frontend', 'content', 'docs'),
  ]
  for (const dir of candidates) {
    if (fs.existsSync(dir)) return dir
  }
  return candidates[0]
}

export function slugifyHeading(raw: string): string {
  return raw
    .toLowerCase()
    .replace(/[`*_~]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
}

function parseFrontmatter(raw: string): { meta: Record<string, string>; body: string } {
  if (!raw.startsWith('---')) {
    return { meta: {}, body: raw }
  }
  const endIdx = raw.indexOf('\n---', 3)
  if (endIdx === -1) {
    return { meta: {}, body: raw }
  }
  const header = raw.slice(3, endIdx).trim()
  const body = raw.slice(endIdx + 4).trimStart()
  const meta: Record<string, string> = {}
  for (const line of header.split(/\r?\n/)) {
    const colon = line.indexOf(':')
    if (colon <= 0) continue
    const key = line.slice(0, colon).trim()
    const value = line.slice(colon + 1).trim()
    meta[key] = value
  }
  return { meta, body }
}

function extractHeadings(body: string): DocHeading[] {
  const headings: DocHeading[] = []
  let inCode = false
  for (const line of body.split(/\r?\n/)) {
    if (line.trim().startsWith('```')) {
      inCode = !inCode
      continue
    }
    if (inCode) continue
    if (line.startsWith('## ')) {
      const text = line.slice(3).trim()
      headings.push({ id: slugifyHeading(text), text, level: 2 })
    } else if (line.startsWith('### ')) {
      const text = line.slice(4).trim()
      headings.push({ id: slugifyHeading(text), text, level: 3 })
    }
  }
  return headings
}

export function loadAllDocs(): DocPage[] {
  const dir = resolveDocsDirectory()
  if (!fs.existsSync(dir)) return []
  const files = fs
    .readdirSync(dir)
    .filter((f) => f.endsWith('.md'))
    .sort()

  const docs: DocPage[] = files.map((file) => {
    const raw = fs.readFileSync(path.join(dir, file), 'utf-8')
    const { meta, body } = parseFrontmatter(raw)
    const fallbackSlug = file.replace(/^\d+-/, '').replace(/\.md$/, '')
    return {
      slug: meta.slug || fallbackSlug,
      title: meta.title || fallbackSlug,
      category: meta.category || 'Documentation',
      order: Number(meta.order || 99),
      summary: meta.summary || '',
      content: body,
      headings: extractHeadings(body),
    }
  })

  return docs.sort((a, b) => a.order - b.order)
}

export function loadDocBySlug(slug: string): DocPage | null {
  return loadAllDocs().find((d) => d.slug === slug) || null
}

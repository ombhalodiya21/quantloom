import { IdeWorkspace } from '@/components/IdeWorkspace'

export default async function ProjectLabPage({ params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params
  return <IdeWorkspace projectId={projectId} />
}

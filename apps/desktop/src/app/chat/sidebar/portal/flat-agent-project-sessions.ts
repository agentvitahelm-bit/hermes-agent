import type { SessionInfo } from '@/hermes'
import type { AgentSidebarOwner } from '@/store/agent-sidebar-preferences'
import type { $portalLocalProjectSessions, $portalProjectSessions, AgentPortalProjects } from '@/store/portal-projects'
import { activePortalProjects, mergePortalProjectView } from '@/store/portal-projects'
import { portalProjectSessionsEntry } from '@/store/portal-projects-local'

export function flattenAgentProjectSessions(params: {
  agentProjects: AgentPortalProjects
  agentSessions: readonly SessionInfo[]
  allAgentSessionsById: ReadonlyMap<string, SessionInfo>
  archivedIds: ReadonlySet<string>
  backendOwnerMap?: ReadonlyMap<string, string>
  backendSupportsProjectId: boolean
  filtering: boolean
  filterSession?: (row: SessionInfo) => boolean
  isPinned: (id: string, row?: Pick<SessionInfo, 'connection_id' | 'id' | 'profile'>) => boolean
  localProjectSessions: ReturnType<typeof $portalLocalProjectSessions.get>
  optimisticMap: Readonly<Record<string, string | null | undefined>>
  owner: AgentSidebarOwner
  projectSessionsCache: ReturnType<typeof $portalProjectSessions.get>
  removedIds: ReadonlySet<string>
  resolvedMap?: ReadonlyMap<string, string | null>
}): SessionInfo[] {
  const merged = new Map(params.agentSessions.map(row => [row.id, row]))

  for (const project of activePortalProjects(params.agentProjects.projects)) {
    const loadedProjectSessions = params.agentSessions.filter(row => params.resolvedMap?.get(row.id) === project.id)
    const view = mergePortalProjectView({
      agentProjects: params.agentProjects,
      allAgentSessionsById: params.allAgentSessionsById,
      archivedIds: params.archivedIds,
      backendEntry: portalProjectSessionsEntry(
        project,
        params.owner,
        params.projectSessionsCache,
        params.localProjectSessions
      ),
      backendOwnerMap: params.backendOwnerMap,
      backendSupportsProjectId: params.backendSupportsProjectId,
      filtering: params.filtering,
      filterSession: params.filterSession,
      isPinned: params.isPinned,
      loadedProjectSessions,
      optimisticMap: params.optimisticMap,
      owner: params.owner,
      project,
      removedIds: params.removedIds,
      searching: false
    })

    for (const row of view.sessions) {
      if (!merged.has(row.id)) {
        merged.set(row.id, row)
      }
    }
  }

  return [...merged.values()]
}

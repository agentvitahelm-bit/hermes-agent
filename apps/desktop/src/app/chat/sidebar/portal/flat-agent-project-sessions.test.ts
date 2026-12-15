import { describe, expect, it } from 'vitest'

import type { AgentPortalProjects, PortalProjectBackendSessions } from '@/store/portal-projects'
import { portalProjectCacheKey } from '@/store/portal-projects'
import { makeSessionInfo } from '@/test/session-info'

import { flattenAgentProjectSessions } from './flat-agent-project-sessions'

const owner = { connectionId: null, profile: 'default' }
const project = { backend: true, createdAt: 1, id: 'p1', name: 'VitaHelm' }
const agentProjects: AgentPortalProjects = { projects: [project], sessionProject: {} }

function backendEntry(sessions: ReturnType<typeof makeSessionInfo>[]): PortalProjectBackendSessions {
  return {
    failed: false,
    hasMore: false,
    loading: false,
    sessionCount: sessions.length,
    sessionIds: sessions.map(row => row.id),
    sessions
  }
}

describe('flattenAgentProjectSessions', () => {
  it('keeps hydrated project-only chats in the flat agent list and deduplicates current rows', () => {
    const currentProjectChat = makeSessionInfo({ id: 'current', profile: 'default', project_id: 'p1' })
    const looseChat = makeSessionInfo({ id: 'loose', profile: 'default', project_id: '' })
    const olderProjectChat = makeSessionInfo({ id: 'older', profile: 'default', project_id: 'p1' })
    const current = [currentProjectChat, looseChat]

    const flattened = flattenAgentProjectSessions({
      agentProjects,
      agentSessions: current,
      allAgentSessionsById: new Map(current.map(row => [row.id, row])),
      archivedIds: new Set(),
      backendOwnerMap: new Map([
        ['current', 'p1'],
        ['older', 'p1']
      ]),
      backendSupportsProjectId: true,
      filtering: false,
      isPinned: () => false,
      localProjectSessions: {},
      optimisticMap: {},
      owner,
      projectSessionsCache: {
        [portalProjectCacheKey(owner, 'p1')]: backendEntry([currentProjectChat, olderProjectChat])
      },
      removedIds: new Set(),
      resolvedMap: new Map([
        ['current', 'p1'],
        ['loose', null]
      ])
    })

    expect(flattened.map(row => row.id)).toEqual(['current', 'loose', 'older'])
  })
})

import { describe, expect, it } from 'vitest'

import type { AgentPortalProjects } from '@/store/portal-projects'
import { makeSessionInfo } from '@/test/session-info'

import { bucketAgentSessions } from './agent-session-buckets'

const owner = { connectionId: null, profile: 'default' }
const agentProjects: AgentPortalProjects = {
  projects: [{ backend: true, createdAt: 1, id: 'p1', name: 'VitaHelm' }],
  sessionProject: {}
}

function context(groupProjects: boolean) {
  return {
    agentProjects,
    backendSupportsProjectId: true,
    draftsLoose: false,
    groupProjects,
    optimisticMap: {},
    owner
  }
}

describe('bucketAgentSessions', () => {
  const projectChat = makeSessionInfo({ id: 'project-chat', profile: 'default', project_id: 'p1' })
  const looseChat = makeSessionInfo({ id: 'loose-chat', profile: 'default', project_id: '' })

  it('keeps project membership when project folders are shown', () => {
    const buckets = bucketAgentSessions([projectChat, looseChat], context(true))

    expect(buckets.loadedByProject.get('p1')?.map(row => row.id)).toEqual(['project-chat'])
    expect(buckets.looseSessions.map(row => row.id)).toEqual(['loose-chat'])
  })

  it('returns every chat in the flat agent list when project folders are hidden', () => {
    const buckets = bucketAgentSessions([projectChat, looseChat], context(false))

    expect(buckets.loadedByProject.size).toBe(0)
    expect(buckets.looseSessions.map(row => row.id)).toEqual(['project-chat', 'loose-chat'])
  })
})

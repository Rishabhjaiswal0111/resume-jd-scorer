/**
 * Query keys shared across features, so one feature can refresh data another shows
 * (features never import each other).
 */
export const queryKeys = {
  me: ['auth', 'me'] as const,
  demo: ['auth', 'demo'] as const,
  jobs: ['jobs'] as const,
  archivedJobs: ['jobs', 'archived'] as const,
  job: (jobId: string) => [...queryKeys.jobs, jobId] as const,
  jobCandidates: (jobId: string) => [...queryKeys.jobs, jobId, 'candidates'] as const,
  jobPrep: (jobId: string) => [...queryKeys.jobs, jobId, 'prep'] as const,
  jobEngagement: (jobId: string) => [...queryKeys.jobs, jobId, 'engagement'] as const,
  jobPractice: (jobId: string) => [...queryKeys.jobs, jobId, 'practice'] as const,
  candidateEngagement: (jobId: string, jobCandidateId: string) =>
    [...queryKeys.jobs, jobId, 'candidates', jobCandidateId, 'engagement'] as const,
  /** By the portal's API path: a link's token or the candidate's account. */
  portal: (base: string) => ['portal', base] as const,
  myJobs: ['me', 'jobs'] as const,
  myJob: (openingId: string) => ['me', 'jobs', openingId] as const,
  myPractice: (openingId: string) => ['me', 'jobs', openingId, 'practice'] as const,
  myResumes: ['me', 'resumes'] as const,
  myProfile: ['me', 'profile'] as const,
  analytics: ['analytics'] as const,
  analyticsCandidate: (userId: string) => ['analytics', 'candidates', userId] as const,
  analyticsJob: (jobId: string) => ['analytics', 'jobs', jobId] as const,
  programs: ['programs'] as const,
  jobCandidate: (jobId: string, jobCandidateId: string) =>
    [...queryKeys.jobs, jobId, 'candidates', jobCandidateId] as const,
  candidates: ['candidates'] as const,
  openings: ['openings'] as const,
  openingsList: (params: string) => [...queryKeys.openings, 'list', params] as const,
  opening: (openingId: string) => [...queryKeys.openings, 'one', openingId] as const,
  openingsSync: ['openings', 'sync'] as const,
  openingCompanies: ['openings', 'companies'] as const,
  openingCompany: (key: string) => ['openings', 'companies', key] as const,
  globalSearch: ['openings', 'global-search'] as const,
  board: (token: string) => ['board', token] as const,
  boardOpening: (token: string, openingId: string) => ['board', token, openingId] as const,
  search: (q: string) => [...queryKeys.candidates, 'search', q] as const,
}

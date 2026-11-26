import { useNavigate } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { PageHeader } from '@/components/ui/page-header'
import { useCreateJob } from '@/features/jobs/api'
import { JobForm } from '@/features/jobs/JobForm'

export function NewJobPage() {
  const create = useCreateJob()
  const navigate = useNavigate()
  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/jobs', label: 'All jobs' }} />
      <PageHeader
        title="New job"
        description="Upload the job description or paste it, check the preview, then add it."
      />
      <JobForm
        pending={create.isPending}
        error={create.error?.message}
        onSubmit={(jd) =>
          create.mutate(jd, {
            // Replace the form: Back from the new job shouldn't reopen an empty form.
            onSuccess: (job) => navigate(`/jobs/${job.id}`, { replace: true }),
          })
        }
      />
    </div>
  )
}

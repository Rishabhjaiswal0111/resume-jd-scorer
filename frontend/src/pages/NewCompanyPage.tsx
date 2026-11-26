import { useNavigate } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Card, CardContent } from '@/components/ui/card'
import { EmptyState } from '@/components/ui/empty-state'
import { PageHeader } from '@/components/ui/page-header'
import { Skeleton } from '@/components/ui/skeleton'
import { BLANK_COMPANY, useAddCompany, useCompanies } from '@/features/openings/companies-api'
import { CompanyForm } from '@/features/openings/CompanyForm'

/** Admin: add a company whose careers page is read for openings. */
export function NewCompanyPage() {
  const list = useCompanies()
  const add = useAddCompany()
  const navigate = useNavigate()

  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/openings/companies', label: 'Companies' }} />
      <PageHeader
        title="Add a company"
        description="Paste its careers page, check the details, Test that openings come back, then save. It is read in the next sync, or now with Check now."
      />
      {list.isPending && <Skeleton className="h-96" />}
      {list.data && !list.data.can_edit && (
        <EmptyState
          title="Only an admin can add companies"
          description="The company list is shared by every account. Ask an admin to add it."
        />
      )}
      {list.data?.can_edit && (
        <Card>
          <CardContent className="pt-4 sm:pt-6">
            <CompanyForm
              withDetect
              initial={BLANK_COMPANY}
              sectors={list.data.sectors}
              maxAgeDays={list.data.max_age_days}
              submitLabel="Add company"
              saving={add.isPending}
              error={add.isError ? add.error.message : null}
              onSubmit={(fields) =>
                add.mutate(fields, {
                  onSuccess: (c) =>
                    navigate(`/openings/companies/${c.key}`, {
                      replace: true,
                      state: { from: { path: '/openings/companies', label: 'Companies' } },
                    }),
                })
              }
            />
          </CardContent>
        </Card>
      )}
    </div>
  )
}

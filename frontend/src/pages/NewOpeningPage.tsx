import { useMemo } from 'react'
import { useNavigate } from 'react-router'

import { BackLink } from '@/components/ui/back-link'
import { Card, CardContent } from '@/components/ui/card'
import { PageHeader } from '@/components/ui/page-header'
import { useAddOpening } from '@/features/openings/api'
import { useCompanies } from '@/features/openings/companies-api'
import { blankOpening } from '@/features/openings/opening-fields'
import { OpeningForm } from '@/features/openings/OpeningForm'

/** Add an opening the team heard of directly; any team member can. */
export function NewOpeningPage() {
  const add = useAddOpening()
  const companies = useCompanies()
  const navigate = useNavigate()
  const initial = useMemo(blankOpening, [])

  return (
    <div className="space-y-6">
      <BackLink fallback={{ to: '/openings', label: 'Openings' }} />
      <PageHeader
        title="Add an opening"
        description="For a role that isn’t on a careers site we read: from a company’s HR, a referral or a campus drive. It stays until its last day to apply."
      />
      <Card>
        <CardContent className="pt-4 sm:pt-6">
          <OpeningForm
            initial={initial}
            sectors={companies.data?.sectors ?? []}
            submitLabel="Add opening"
            saving={add.isPending}
            error={add.isError ? add.error.message : null}
            onSubmit={(fields) =>
              add.mutate(fields, {
                // Replace the form: Back from the new opening shouldn't reopen it empty.
                onSuccess: (o) => navigate(`/openings/${o.id}`, { replace: true }),
              })
            }
          />
        </CardContent>
      </Card>
    </div>
  )
}

import { ArrowRight } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'

import { Logo } from '@/components/brand/logo'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Field } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { homeFor, useMe } from '@/features/auth/api'
import { useSignup } from '@/features/me/api'
import { useInstituteByCode } from '@/lib/programs'

/** A candidate makes their own account (the hiring team's accounts are made by an admin).
 * With their institute's code they join it; without one they start on their own plan.
 * `?code=` fills the institute code, `?ref=` a classmate's invite. */
export function SignupPage() {
  const me = useMe()
  const signup = useSignup()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [program, setProgram] = useState('')
  const [params] = useSearchParams()
  const [code, setCode] = useState(params.get('code') ?? '')
  const [college, setCollege] = useState('')
  const referral = params.get('ref')
  const { lookup, programs } = useInstituteByCode(code)
  const institute = lookup.data?.found ? lookup.data.name : null

  if (me.data) return <Navigate to={homeFor(me.data)} replace />

  function submit(event: FormEvent) {
    event.preventDefault()
    signup.mutate(
      {
        name: name.trim(),
        email: email.trim(),
        password,
        program_id: program || null,
        invite_code: code.trim() || null,
        college: institute ? null : college.trim() || null,
        referral_code: referral,
      },
      { onSuccess: () => navigate('/my/jobs', { replace: true }) },
    )
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-8 px-4 py-10">
      <Logo />
      <Card className="w-full max-w-sm">
        <CardContent className="space-y-6 pt-4 sm:pt-6">
          <div className="space-y-1">
            <h1 className="text-xl font-semibold">Create your candidate account</h1>
            <p className="text-sm text-muted-foreground">
              Find jobs, check your match and prepare.
            </p>
          </div>
          <form onSubmit={submit} className="space-y-4">
            <Field id="signup-name" label="Full name">
              <Input
                id="signup-name"
                autoComplete="name"
                required
                maxLength={120}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </Field>
            <Field id="signup-email" label="Email">
              <Input
                id="signup-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Field>
            <Field
              id="signup-code"
              label="Institute code"
              optional
              hint={
                institute
                  ? `Joining ${institute}`
                  : lookup.data && !lookup.data.found
                    ? 'That code isn’t right'
                    : 'From your placement cell. Leave empty to use JD Scorer on your own.'
              }
            >
              <Input
                id="signup-code"
                autoCapitalize="characters"
                maxLength={16}
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </Field>
            {!institute && (
              <Field id="signup-college" label="College" optional>
                <Input
                  id="signup-college"
                  maxLength={200}
                  value={college}
                  onChange={(e) => setCollege(e.target.value)}
                />
              </Field>
            )}
            {institute && (programs.data?.length ?? 0) > 0 && (
              <Field id="signup-program" label="Programme">
                <Select
                  id="signup-program"
                  required
                  value={program}
                  onChange={(e) => setProgram(e.target.value)}
                >
                  <option value="" disabled>
                    Pick your programme
                  </option>
                  {programs.data?.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
            <Field id="signup-password" label="Password" hint="At least 8 characters.">
              <Input
                id="signup-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
            {signup.isError && (
              <p role="alert" className="text-sm text-destructive">
                {signup.error.message}
              </p>
            )}
            <Button
              type="submit"
              className="w-full"
              pending={signup.isPending}
              pendingText="Creating account…"
            >
              Create account
              <ArrowRight aria-hidden />
            </Button>
          </form>
          <p className="text-center text-sm text-muted-foreground">
            Have an account?{' '}
            <Link to="/login" className="font-medium text-primary hover:underline">
              Sign in
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  )
}

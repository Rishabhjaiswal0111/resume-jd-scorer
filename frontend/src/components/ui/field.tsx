import type { ReactNode } from 'react'

/** A labelled form control: label above, the control, then a short hint below. */
export function Field(props: {
  id: string
  label: string
  hint?: ReactNode
  optional?: boolean
  className?: string
  children: ReactNode
}) {
  return (
    <div className={props.className ?? 'space-y-1.5'}>
      <label htmlFor={props.id} className="text-sm font-medium">
        {props.label}
        {props.optional && <span className="font-normal text-muted-foreground"> (optional)</span>}
      </label>
      {props.children}
      {props.hint && <p className="text-xs text-muted-foreground">{props.hint}</p>}
    </div>
  )
}

import { cva, type VariantProps } from 'class-variance-authority'
import { Loader2 } from 'lucide-react'
import { Children, isValidElement, type ComponentProps, type ReactNode } from 'react'

import { cn } from '@/lib/utils'

// shadcn/ui Button. This file is ours: edit variants here to restyle every button.
const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        default: 'bg-primary text-primary-foreground hover:bg-primary/90',
        secondary: 'bg-secondary text-secondary-foreground hover:bg-secondary/80',
        outline: 'border bg-background hover:bg-accent hover:text-accent-foreground',
        ghost: 'hover:bg-accent hover:text-accent-foreground',
        destructive: 'bg-destructive text-destructive-foreground hover:bg-destructive/90',
        link: 'text-primary underline-offset-4 hover:underline',
      },
      size: {
        default: 'h-9 px-4 py-2',
        sm: 'h-8 px-3 text-xs',
        lg: 'h-10 px-6',
        icon: 'size-9',
      },
    },
    defaultVariants: { variant: 'default', size: 'default' },
  },
)

export type ButtonProps = ComponentProps<'button'> &
  VariantProps<typeof buttonVariants> & {
    /**
     * The action it started is running: the button is disabled, its icon becomes a
     * spinner and it reads `pendingText` ("Saving…") when given. Every action button
     * uses this, so busy looks the same everywhere.
     */
    pending?: boolean
    pendingText?: ReactNode
  }

export function Button({
  className,
  variant,
  size,
  pending = false,
  pendingText,
  disabled,
  children,
  ...props
}: ButtonProps) {
  return (
    <button
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={disabled || pending}
      aria-busy={pending || undefined}
      {...props}
    >
      {pending ? (
        <>
          <Loader2 className="animate-spin" aria-hidden />
          {pendingText ?? withoutIcons(children)}
        </>
      ) : (
        children
      )}
    </button>
  )
}

/** The button's words without its leading icon (the spinner takes the icon's place). */
function withoutIcons(children: ReactNode): ReactNode {
  return Children.toArray(children).filter(
    (child) => !(isValidElement(child) && typeof child.type !== 'string'),
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export { buttonVariants }

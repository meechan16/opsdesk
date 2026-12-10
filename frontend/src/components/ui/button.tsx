import { Slot } from '@radix-ui/react-slot'
import { cva, type VariantProps } from 'class-variance-authority'
import { Loader2 } from 'lucide-react'
import { forwardRef, type ButtonHTMLAttributes } from 'react'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'focus-ring inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-full text-[13px] font-semibold transition-colors disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'bg-accent text-white hover:bg-accent-hover shadow-[0_6px_16px_-8px_rgba(45,127,224,0.7)]',
        cta: 'bg-orange text-white hover:bg-orange-hover shadow-[0_6px_16px_-8px_rgba(242,107,33,0.75)]',
        secondary: 'bg-white text-fg border border-border hover:bg-surface-2 hover:border-border-strong',
        ghost: 'text-muted hover:text-fg hover:bg-surface-2',
        danger: 'bg-danger/10 text-danger border border-danger/30 hover:bg-danger/15',
        warning: 'bg-orange/10 text-[#c2510f] border border-orange/35 hover:bg-orange/15',
        outline: 'border border-accent/40 text-accent hover:bg-accent/8',
      },
      size: { sm: 'h-7 px-3 text-[12px]', md: 'h-8.5 px-4', lg: 'h-11 px-6 text-[14px]', icon: 'h-8 w-8' },
    },
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
)

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean
  loading?: boolean
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild, loading, children, disabled, ...props }, ref) => {
    if (asChild) {
      return <Slot ref={ref} className={cn(buttonVariants({ variant, size }), className)} {...props}>{children}</Slot>
    }
    return (
      <button ref={ref} className={cn(buttonVariants({ variant, size }), className)} disabled={disabled || loading} {...props}>
        {loading && <Loader2 className="animate-spin" />}
        {children}
      </button>
    )
  },
)
Button.displayName = 'Button'

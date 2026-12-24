import type { ButtonHTMLAttributes, ReactNode } from 'react'

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger'
type ButtonSize = 'sm' | 'md' | 'lg'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
}

const variantClasses: Record<ButtonVariant, string> = {
  primary:
    'bg-[#FF845E] text-[#100E10] hover:bg-[#FFAD8E] active:scale-[0.98] shadow-[0_0_0_1px_rgba(255,211,188,0.28)] font-semibold',
  secondary:
    'bg-[#191719] text-[#FFF5ED] border border-[#FFF5ED]/15 hover:border-[#FF845E]/50 hover:bg-[#211D1E] active:scale-[0.98] font-medium',
  ghost:
    'bg-transparent text-[#C7BAB5] hover:text-[#FFF5ED] hover:bg-[#FFF5ED]/6 font-medium',
  danger:
    'bg-[#FF766F]/12 text-[#FF766F] border border-[#FF766F]/30 hover:bg-[#FF766F]/20 font-medium',
}

const sizeClasses: Record<ButtonSize, string> = {
  sm: 'h-8 px-3 text-xs rounded-full gap-1.5',
  md: 'h-10 px-4.5 text-sm rounded-full gap-2',
  lg: 'h-12 px-6.5 text-[15px] rounded-full gap-2.5',
}

export function Button({
  variant = 'primary',
  size = 'md',
  className = '',
  type = 'button',
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center whitespace-nowrap transition-[background-color,border-color,color,transform] duration-150 disabled:opacity-45 disabled:pointer-events-none cursor-pointer ${variantClasses[variant]} ${sizeClasses[size]} ${className}`}
      {...props}
    />
  )
}

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string
}

export function IconButton({
  label,
  className = '',
  type = 'button',
  children,
  ...props
}: IconButtonProps) {
  return (
    <button
      type={type}
      aria-label={label}
      title={label}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-full border border-[#FFF5ED]/12 bg-[#191719]/90 text-[#C7BAB5] hover:border-[#FF845E]/45 hover:text-[#FFF5ED] transition-colors duration-150 disabled:opacity-40 cursor-pointer ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}

export type PillTone = 'neutral' | 'copper' | 'risk' | 'positive' | 'warning'

const toneClasses: Record<PillTone, string> = {
  neutral: 'border-[#FFF5ED]/14 bg-[#FFF5ED]/6 text-[#C7BAB5]',
  copper: 'border-[#FF845E]/38 bg-[#FF845E]/12 text-[#FFD3BC]',
  risk: 'border-[#FF766F]/40 bg-[#FF766F]/12 text-[#FF9B96]',
  positive: 'border-[#9FCAB1]/38 bg-[#9FCAB1]/12 text-[#9FCAB1]',
  warning: 'border-[#E9B779]/38 bg-[#E9B779]/12 text-[#E9B779]',
}

export function StatusPill({
  tone = 'neutral',
  children,
  className = '',
}: {
  tone?: PillTone
  children: ReactNode
  className?: string
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono-tech text-[11px] tracking-[0.04em] uppercase whitespace-nowrap ${toneClasses[tone]} ${className}`}
    >
      {children}
    </span>
  )
}

export function NoticeBanner({
  tone = 'warning',
  title,
  children,
  action,
}: {
  tone?: 'warning' | 'risk' | 'neutral'
  title: string
  children: ReactNode
  action?: ReactNode
}) {
  const styles = {
    warning: 'border-[#E9B779]/30 bg-[#E9B779]/8 text-[#F2D5AE]',
    risk: 'border-[#FF766F]/35 bg-[#FF766F]/10 text-[#FFB3AF]',
    neutral: 'border-[#FFF5ED]/12 bg-[#191719] text-[#C7BAB5]',
  }[tone]
  return (
    <div
      role={tone === 'risk' ? 'alert' : 'status'}
      className={`flex flex-wrap items-start justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${styles}`}
    >
      <div className="space-y-0.5">
        <p className="font-medium text-[#FFF5ED]">{title}</p>
        <div className="text-xs leading-relaxed opacity-90">{children}</div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  )
}

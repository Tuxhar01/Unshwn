interface BrandMarkProps {
  className?: string
  showWordmark?: boolean
}

export function BrandMark({ className = '', showWordmark = true }: BrandMarkProps) {
  return (
    <span className={`inline-flex items-center gap-2.5 select-none ${className}`}>
      <svg
        width="26"
        height="26"
        viewBox="0 0 40 40"
        fill="none"
        aria-hidden="true"
        className="shrink-0"
      >
        <circle
          cx="20"
          cy="20"
          r="15.5"
          stroke="#FFF5ED"
          strokeOpacity="0.24"
          strokeWidth="1.5"
          strokeDasharray="7 5"
        />
        <line x1="11.5" y1="26.5" x2="21" y2="10.5" stroke="#FFAD8E" strokeWidth="2.7" strokeLinecap="round" />
        <line x1="16.5" y1="29.5" x2="26.5" y2="11.5" stroke="#FF845E" strokeWidth="2.7" strokeLinecap="round" />
        <line x1="21.5" y1="29" x2="30" y2="14.5" stroke="#B64D30" strokeWidth="2.7" strokeLinecap="round" />
      </svg>
      {showWordmark && (
        <span className="font-display text-[17px] font-bold tracking-[-0.02em] text-[#FFF5ED]">
          unshwn
        </span>
      )}
    </span>
  )
}

const PATHS = {
  plus: 'M8 3v10M3 8h10',
  bars: 'M3 13V8M8 13V3M13 13V6',
  sliders: 'M2 5h7M13 5h1M2 11h1M7 11h7M11 3v4M5 9v4',
  send: 'M8 13V3M3.5 7.5 8 3l4.5 4.5',
  close: 'm4 4 8 8M12 4l-8 8',
} as const

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

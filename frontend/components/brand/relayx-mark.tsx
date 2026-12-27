type RelayXMarkProps = {
  size?: number;
  className?: string;
};

export function RelayXMark({ size = 24, className }: RelayXMarkProps) {
  return (
    <svg aria-hidden="true" className={className} width={size} height={size} viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
      <path d="M8 10.5H20.5C27.2 10.5 31.5 14.6 31.5 21C31.5 27.4 27.2 31.5 20.5 31.5H8" stroke="currentColor" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M24 24L39.5 39.5M39.5 24L24 39.5" stroke="currentColor" strokeWidth="5" strokeLinecap="round" />
    </svg>
  );
}

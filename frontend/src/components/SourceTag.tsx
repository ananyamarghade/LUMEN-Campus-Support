interface SourceTagProps {
  source: string;
}

export function SourceTag({ source }: SourceTagProps) {
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded bg-paper border border-line text-[11px] font-medium text-[#4A606D] shrink-0">
      {source}
    </span>
  );
}

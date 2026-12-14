export function ChartSkeleton({ height = 160 }: { height?: number }) {
  return (
    <div
      className="rounded-lg border border-line bg-paper p-4 space-y-3 animate-pulse"
      style={{ minHeight: height }}
      aria-hidden="true"
    >
      <div className="flex items-center justify-between">
        <div className="h-3 w-40 bg-line rounded" />
        <div className="h-3 w-16 bg-line rounded" />
      </div>
      <div className="relative h-24 w-full rounded bg-surface border border-line overflow-hidden p-2 flex items-end gap-2">
        <div className="h-1/2 flex-1 bg-line/60 rounded" />
        <div className="h-2/3 flex-1 bg-line/60 rounded" />
        <div className="h-3/4 flex-1 bg-line/60 rounded" />
        <div className="h-1/2 flex-1 bg-line/60 rounded" />
        <div className="h-2/3 flex-1 bg-line/60 rounded" />
        <div className="h-1/3 flex-1 bg-line/60 rounded" />
      </div>
      <div className="h-2.5 w-3/4 bg-line rounded" />
    </div>
  );
}

export function PageSkeleton() {
  return (
    <div className="space-y-6 animate-pulse" aria-busy="true" aria-label="Loading view">
      <div className="h-36 rounded-xl bg-surface border border-line p-6">
        <div className="h-4 w-32 bg-line rounded mb-4" />
        <div className="h-7 w-2/3 bg-line rounded mb-3" />
        <div className="h-4 w-1/2 bg-line rounded" />
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <ChartSkeleton height={180} />
        <ChartSkeleton height={180} />
      </div>
    </div>
  );
}

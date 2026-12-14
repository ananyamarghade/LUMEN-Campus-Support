export function PageSkeleton() {
  return (
    <div className="space-y-6 animate-pulse" aria-busy="true" aria-label="Loading view">
      <div className="h-36 rounded-xl bg-surface border border-line p-6">
        <div className="h-4 w-32 bg-line rounded mb-4" />
        <div className="h-7 w-2/3 bg-line rounded mb-3" />
        <div className="h-4 w-1/2 bg-line rounded" />
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="h-44 rounded-xl bg-surface border border-line p-6">
          <div className="h-4 w-28 bg-line rounded mb-4" />
          <div className="h-24 w-full bg-paper rounded" />
        </div>
        <div className="h-44 rounded-xl bg-surface border border-line p-6">
          <div className="h-4 w-28 bg-line rounded mb-4" />
          <div className="h-24 w-full bg-paper rounded" />
        </div>
      </div>
    </div>
  );
}

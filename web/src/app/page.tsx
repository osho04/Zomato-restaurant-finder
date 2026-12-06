import { Suspense } from "react";

import { Hero, SetupError } from "@/components/states";
import { TableFinder } from "@/components/TableFinder";
import { Skeleton } from "@/components/ui/display";
import { getMeta } from "@/lib/server/backend";

const HEADER_NOTE = "Covers restaurants in Bangalore. Data from a static Zomato dataset snapshot.";

export default function Page() {
  // The shell is prerendered; the form options stream in from the API at request time.
  return (
    <Suspense fallback={<AppSkeleton />}>
      <App />
    </Suspense>
  );
}

async function App() {
  const result = await getMeta();
  if (!result.ok) {
    return (
      <main className="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-10 sm:px-8">
        <Hero note={HEADER_NOTE} />
        <SetupError error={result.error} />
      </main>
    );
  }
  return <TableFinder meta={result.meta} />;
}

function AppSkeleton() {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[360px_minmax(0,1fr)]" aria-busy="true">
      <aside className="hidden flex-col gap-5 border-r border-border bg-surface p-6 lg:flex">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-6 w-48" />
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} className="flex flex-col gap-2">
            <Skeleton className="h-4 w-28" />
            <Skeleton className="h-10 w-full rounded-md" />
          </div>
        ))}
      </aside>
      <main className="mx-auto flex w-full max-w-4xl flex-col gap-6 px-4 py-6 sm:px-8 sm:py-8 lg:px-12">
        <Hero note={HEADER_NOTE} />
        <div className="grid grid-cols-3 gap-4">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-28 rounded-md" />
          ))}
        </div>
      </main>
    </div>
  );
}

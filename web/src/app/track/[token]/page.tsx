import { Suspense } from "react";
import { TrackIncidentView } from "@/components/TrackIncidentView";
import { Card, Skeleton } from "@/components/ui";

async function TrackContent({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = await params;
  return <TrackIncidentView token={token} />;
}

export default function TrackPage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  return (
    <Suspense
      fallback={
        <main className="mx-auto w-full max-w-3xl px-4 py-8">
          <Card title="Loading grievance status...">
            <Skeleton lines={4} />
          </Card>
        </main>
      }
    >
      <TrackContent params={params} />
    </Suspense>
  );
}

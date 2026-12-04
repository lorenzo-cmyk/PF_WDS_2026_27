"use client";
import { DatasheetFailed } from "@/components/app/DatasheetView";

export default function Error({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="app-sheet">
      <DatasheetFailed onRetry={reset} />
    </main>
  );
}

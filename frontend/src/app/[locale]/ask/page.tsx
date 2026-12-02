import { Suspense } from "react";
import { AskView } from "@/components/ask-view";

export default function AskPage() {
  return (
    <Suspense fallback={null}>
      <AskView />
    </Suspense>
  );
}

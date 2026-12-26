"use client";

import { useEffect, useState } from "react";
import { ClockIcon } from "@/components/Icons";

export function AuthStartupNotice({ loading }: { loading: boolean }) {
  const [slow, setSlow] = useState(false);

  useEffect(() => {
    if (!loading) {
      setSlow(false);
      return;
    }
    const timer = window.setTimeout(() => setSlow(true), 120_000);
    return () => window.clearTimeout(timer);
  }, [loading]);

  return (
    <div className="auth-startup text-sm" role="status" aria-atomic="true">
      <ClockIcon width={18} height={18} aria-hidden="true" />
      <span>
        {!loading ? (
          <>After a period of inactivity, our server on Render may take <strong>about 2 minutes</strong> to wake up.</>
        ) : slow ? (
          <>This is taking longer than usual. Your request is still pending. Please keep this tab open.</>
        ) : (
          <>Waiting for the server. Startup can take <strong>about 2 minutes</strong>. Please keep this tab open.</>
        )}
      </span>
    </div>
  );
}

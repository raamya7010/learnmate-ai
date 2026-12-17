"use client";

import React, { useEffect, useState } from "react";
import { RefreshCw, WifiOff, Loader2 } from "lucide-react";
import { subscribeWakeState, WakeState, wakeUpBackend } from "@/lib/api";

export default function WakeUpBanner() {
  const [state, setState] = useState<WakeState>("ready");
  const [message, setMessage] = useState<string>("");
  const [retrying, setRetrying] = useState(false);

  useEffect(() => {
    return subscribeWakeState((nextState, msg) => {
      setState(nextState);
      if (msg) setMessage(msg);
    });
  }, []);

  if (state === "ready") return null;

  const handleManualRetry = async () => {
    setRetrying(true);
    setState("waking");
    setMessage("Attempting to reconnect to the LearnMate AI server...");
    await wakeUpBackend();
    setRetrying(false);
  };

  return (
    <div
      className={`w-full px-4 py-2.5 text-sm flex items-center justify-between gap-3 border-b ${
        state === "waking"
          ? "bg-amber-50 border-amber-200 text-amber-900"
          : "bg-red-50 border-red-200 text-red-900"
      }`}
    >
      <div className="flex items-center gap-2.5">
        {state === "waking" ? (
          <Loader2 className="w-4 h-4 animate-spin text-amber-600 shrink-0" />
        ) : (
          <WifiOff className="w-4 h-4 text-red-600 shrink-0" />
        )}
        <span className="font-medium">
          {message || "Connecting to LearnMate AI backend server..."}
        </span>
      </div>
      {state === "error" && (
        <button
          onClick={handleManualRetry}
          disabled={retrying}
          className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md bg-red-600 text-white text-xs font-semibold hover:bg-red-700 disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${retrying ? "animate-spin" : ""}`} />
          Retry
        </button>
      )}
    </div>
  );
}

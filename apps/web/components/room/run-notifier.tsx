"use client";

// Tells the client when a run needs them or is done, even when the tab is in the background: a toast, plus a
// browser notification once they allowed it. "Ready to publish" when the run waits for approval (the banner above
// has the Publish button); "Finished" with what went live. Watches status changes of the live run only.

import { Bell } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import type { RoomLive } from "@/lib/aentazo-types";
import { useToast } from "@/lib/toast";

function browserNotify(title: string, body: string) {
  if (typeof window === "undefined" || !("Notification" in window) || Notification.permission !== "granted") return;
  try {
    const n = new Notification(title, { body, tag: "aentazo-run" });
    n.onclick = () => {
      window.focus();
      n.close();
    };
  } catch {
    /* some browsers only allow notifications from a service worker */
  }
}

export function RunNotifier({ live, roomName }: { live: RoomLive | undefined; roomName: string }) {
  const toast = useToast();
  const seen = useRef<Record<string, string>>({});
  const [perm, setPerm] = useState<string>("unsupported"); // read after mount: the server render never shows the button
  const run = live?.run;

  useEffect(() => {
    if ("Notification" in window) setPerm(Notification.permission);
  }, []);

  useEffect(() => {
    if (!run) return;
    const prev = seen.current[run.id];
    seen.current[run.id] = run.status;
    if (prev === undefined || prev === run.status) return; // only announce changes seen while the page is open
    if (run.status === "awaiting_approval") {
      const body = "Review what the agents prepared and press Approve to publish it.";
      toast.info(`${roomName}: ready to publish`, body);
      browserNotify(`${roomName}: ready to publish`, body);
    } else if (run.status === "succeeded") {
      const body = `${run.pipeline_name} finished. See what was done under "Agent by agent".`;
      toast.success(`${roomName}: finished`, body);
      browserNotify(`${roomName}: finished`, body);
    } else if (run.status === "failed") {
      toast.error(`${roomName}: the run stopped`, run.error ?? "Open the run log for details.");
      browserNotify(`${roomName}: the run stopped`, run.error ?? "Open the run log for details.");
    }
  }, [run, roomName, toast]);

  if (perm !== "default") return null;
  return (
    <Button
      size="sm"
      variant="secondary"
      icon={<Bell className="size-3.5" />}
      onClick={async () => setPerm(await Notification.requestPermission())}
      title="Get a notification when a run is ready to publish or finished"
    >
      Notify me
    </Button>
  );
}

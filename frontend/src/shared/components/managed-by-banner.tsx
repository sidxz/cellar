"use client";

import { useAuthzHasRole } from "@duar-auth/nextjs";
import { ExternalLink, Lock } from "lucide-react";
import { useState } from "react";

import { Button } from "@/shared/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/shared/components/ui/dialog";
import { Label } from "@/shared/components/ui/label";
import { Textarea } from "@/shared/components/ui/textarea";
import { useAppConfig } from "@/shared/lib/app-config";
import { trustedReturnTarget } from "@/shared/lib/return-to";

/** Who manages a record (a campaign, a collection), as the API returns it. */
export interface ManagedBy {
  managed_by?: string | null;
  managed_url?: string | null;
  managed_label?: string | null;
}

interface ManagedByBannerProps {
  managed: ManagedBy;
  /** What releasing gives back to ChemCellar, shown in the release dialog. */
  releaseDescription: (label: string) => string;
  releasePlaceholder: string;
  /** Release with the admin's reason; call `done` once it has gone through. */
  onRelease: (reason: string, done: () => void) => void;
  releasing: boolean;
}

/** "Locked by <app>": another app manages this record and it is changed there.
 *  Links to the record there when the address is trusted; lets an admin release it.
 *  Same dark strip and lime accent as the way-back bar: both mean "the other app". */
export function ManagedByBanner({
  managed,
  releaseDescription,
  releasePlaceholder,
  onRelease,
  releasing,
}: ManagedByBannerProps) {
  const label = managed.managed_label ?? managed.managed_by ?? "another app";
  const { returnOrigins } = useAppConfig();
  const target = trustedReturnTarget(managed.managed_url ?? null, returnOrigins);
  const isAdmin = useAuthzHasRole("admin");
  const [open, setOpen] = useState(false);

  return (
    <div className="mb-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-lg bg-foreground px-4 py-2.5 text-sm text-background shadow-sm">
      <span className="inline-flex items-center gap-2 font-medium">
        <Lock className="size-4" aria-hidden />
        <span>Locked by {label}</span>
      </span>
      <div className="flex shrink-0 items-center gap-2">
        {isAdmin && (
          <Button
            variant="ghost"
            size="sm"
            className="text-background hover:bg-background/10 hover:text-background"
            onClick={() => setOpen(true)}
          >
            Release from {label}…
          </Button>
        )}
        {target && (
          <Button
            asChild
            size="sm"
            className="bg-lime-400 font-semibold text-black shadow-[0_0_12px_rgba(163,230,53,0.6)] hover:bg-lime-300"
          >
            <a href={target.url} target="_blank" rel="noopener noreferrer">
              Open in {label} <ExternalLink className="size-4" />
            </a>
          </Button>
        )}
      </div>
      {isAdmin && (
        <ReleaseDialog
          label={label}
          description={releaseDescription(label)}
          placeholder={releasePlaceholder}
          open={open}
          onOpenChange={setOpen}
          onRelease={onRelease}
          releasing={releasing}
        />
      )}
    </div>
  );
}

function ReleaseDialog({
  label,
  description,
  placeholder,
  open,
  onOpenChange,
  onRelease,
  releasing,
}: {
  label: string;
  description: string;
  placeholder: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRelease: (reason: string, done: () => void) => void;
  releasing: boolean;
}) {
  const [reason, setReason] = useState("");
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Release from {label}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="grid gap-2">
          <Label htmlFor="release-reason">Reason</Label>
          <Textarea
            id="release-reason"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder={placeholder}
          />
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            disabled={!reason.trim() || releasing}
            onClick={() => onRelease(reason.trim(), () => onOpenChange(false))}
          >
            Release
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

"use client";

import { ManagedByBanner as Banner } from "@/shared/components/managed-by-banner";
import { useReleaseCampaign } from "../../hooks/use-release-campaign";
import type { CampaignResponse } from "../../types";

/** "Locked by <app>" on a campaign another app manages; an admin can release it. */
export function ManagedByBanner({ campaign }: { campaign: CampaignResponse }) {
  const release = useReleaseCampaign();
  return (
    <Banner
      managed={campaign}
      releaseDescription={(label) =>
        `ChemCellar manages the campaign again: anyone who can edit it can change its stages, runs, columns and compounds here, and ${label} no longer can. The reason is recorded.`
      }
      releasePlaceholder="e.g. the round was abandoned in Daikon"
      onRelease={(reason, done) =>
        release.mutate({ campaignId: campaign.id, reason }, { onSuccess: done })
      }
      releasing={release.isPending}
    />
  );
}

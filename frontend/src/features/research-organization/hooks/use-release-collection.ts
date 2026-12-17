import { useMutation, useQueryClient } from "@tanstack/react-query";

import { API_V1, customInstance } from "@/shared/lib/api/custom-instance";
import type { CollectionResponse, ReleaseCollectionBody } from "@/shared/lib/api/model";
import { COLLECTIONS_KEY } from "./query-keys";

/** A workspace admin gives a collection another app manages back to ChemCellar, with a reason.
 *  POST /collections/{id}/release { reason } → the collection, no longer managed. */
export function useReleaseCollection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ collectionId, reason }: { collectionId: string } & ReleaseCollectionBody) =>
      customInstance<CollectionResponse>({
        url: `${API_V1}/collections/${collectionId}/release`,
        method: "POST",
        data: { reason },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: COLLECTIONS_KEY }),
  });
}

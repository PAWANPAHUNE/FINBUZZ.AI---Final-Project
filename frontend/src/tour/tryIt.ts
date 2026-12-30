import { api } from "../api/client";
import { answerAt } from "../page/answerAt";

/** Starts the example of a feature with all it needs, and gives the address where its answer will stand.
 *  What only a person can start is refused with the reason and the service to open (ApiError.opens). */
export async function tryIt(feature: string): Promise<string> {
  const { id, opens } = await api.tryFeature(feature);
  return answerAt(opens, id);
}

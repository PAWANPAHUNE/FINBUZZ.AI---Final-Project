// What core-features.yaml holds for each feature, as /api/tour gives it (web/tour.py).

/** A service a feature stands on. `there`: it is in this build. */
export interface Used {
  id: string;
  there: boolean;
  title: string;
  does: string;
  slow: boolean;
  writes: boolean;
}

export interface Feature {
  key: string;
  title: string;
  promise: string;
  /** The service whose saved answer is the picture, and which "Try it" opens. */
  example: string;
  /** What the example shows, and from which day. */
  example_note: string;
  /** What makes the record that the example reads: used once before it. */
  first: Used | null;
  services: Used[];
  give: string[];
  get: string[];
  how: string[];
  also: string[];
  built_with: { name: string; why: string }[];
  limits: string[];
}

/** A feature stands in the guide as soon as one of its services is in the build. */
export const isThere = (f: Feature) => f.services.some((s) => s.there);

import { Link, Navigate, useParams, useSearchParams } from "react-router";
import { nameOf, questionOf } from "../guide/names";
import { Trail } from "../guide/Trail";
import { Failed, Loading } from "../lib/States";
import { Behind } from "../page/Feature";
import { Page, Picture } from "../page/Page";
import { Lost } from "../shell/Broken";
import { Sheet } from "../shell/Sheet";
import { useFeatures } from "./api";
import { FeaturePage } from "./FeaturePage";
import { isThere, type Feature } from "./features";
import styles from "./tour.module.css";
import { Found, Subjects, useWant } from "./WantFinder";

/** The guide: from what a person wants, and through the features in the order of a day. */
export function TourPage({ feature: fixed }: { feature?: string }) {
  const { key = fixed } = useParams();
  const { data, error, refetch } = useFeatures();
  if (!key) return <Guide features={data} error={error} again={() => void refetch()} />;
  if (error) return <Sheet title="Guide"><Failed error={error} again={() => void refetch()} /></Sheet>;
  if (!data) return <Sheet title="Guide"><Loading what="Reading the guide" /></Sheet>;
  const here = data.filter(isThere), feature = data.find((f) => f.key === key);
  if (!feature) return <Lost />;
  return <FeaturePage key={key} feature={feature} next={here[here.indexOf(feature) + 1]} />;
}

function Guide({ features, error, again }: { features: Feature[] | undefined; error: Error | null; again: () => void }) {
  const sector = useSearchParams()[0].get("sector"), [asked, box] = useWant();
  // An address of before: a sector has its own page now.
  if (sector) return <Navigate to={`/app/research/sectors?sector=${encodeURIComponent(sector)}`} replace />;
  return (
    <Page question="What do you want to do?" title="Guide" close lead={box}>
      {asked ? <Found asked={asked} /> : <>
        {error ? <Failed error={error} again={again} /> : !features ? <Loading what="Drawing the map" /> : features.length > 0 && <Picture label="Everything that Finbuzz does, as one way through the day"><Trail features={features} /></Picture>}
        <Behind parts={[
          { name: "Everything by subject", show: () => <Subjects /> },
          ...(features?.length ? [{ name: "Every page as a list", show: () => <All features={features} /> }] : []),
          { name: "How to read the map", show: () => <p>Each hill is one page. The higher it is, the more services stand behind it. The way goes through them in the order of a day.</p> },
        ]} />
      </>}
    </Page>
  );
}

const All = ({ features }: { features: Feature[] }) => (
  <ul className="lines">
    {features.map((f) => (
      <li key={f.key}>
        <Link className={`line ${styles.service}`} to={`/app/tour/${f.key}`} viewTransition>
          <span><strong>{nameOf(f)}</strong><span className={styles.about}>{questionOf(f)}</span></span>
          <span className="when">{isThere(f) ? "" : "Not in this Finbuzz"}</span>
        </Link>
      </li>
    ))}
  </ul>
);

import { Block } from "../shell/Sheet";

/** The last section of a sheet with figures. */
export function Legend() {
  return (
    <Block margin={<p>The same marks on every sheet.</p>}>
      <div className="legend">
        <b>How to read a figure</b>
        <span><span className="n">₹1,234</span> known</span><span><span className="n partial">₹1,234</span> partial</span>
        <span><span className="n stale">₹1,234</span> old</span><span className="kept">kept back</span><span className="yours">yours</span>
      </div>
    </Block>
  );
}

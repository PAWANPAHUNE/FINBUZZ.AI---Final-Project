import { useState } from "react";
import { Swatch } from "../charts/Parts";
import { Core } from "../metal/Core";
import { Main, type Doing } from "../metal/Main";
import { MEANS, STATES } from "../metal/pose";
import { Field, Give, Next, Page, Picture, Rest, Says } from "./Page";

/** Every part of the look on one page, for whoever builds with it. Not in the menu: /app/parts */
export function PartsPage() {
  const [doing, setDoing] = useState<Doing>("rests"), [risk, setRisk] = useState(40), [mood, setMood] = useState(0);
  return (
    <Page question="What is Finbuzz made of?" lead="Silver works, amber is yours. This page shows every part in every state." mood={mood}>
      <Picture label="The Core in all its states">
        <div className="row" style={{ justifyContent: "center", gap: "2rem" }}>
          {STATES.map((s) => <div key={s} style={{ textAlign: "center", width: "9rem" }}><Core state={s} size={140} label={true} /><p><b>{s}</b></p><p className="small quiet">{MEANS[s]}</p></div>)}
        </div>
      </Picture>
      <Give button="Work it out" doing={doing} works="Working it out" sum="Filled in with an example" onRun={() => { setDoing("works"); setTimeout(() => setDoing("done"), 2500); }} more={<Field label="Your limit for one share">{(named) => <input className="input n" defaultValue="15" {...named} />}</Field>}>
        <Field label="The share" help="A symbol or a name">{(named) => <input className="input" defaultValue="INFY" {...named} />}</Field>
        <Field label="Where you would stop the loss">{(named) => <span className="with-unit"><span className="unit">₹</span><input className="input n" defaultValue="1,040" style={{ paddingLeft: "2.25rem" }} {...named} /></span>}</Field>
      </Give>
      <div className="row" style={{ justifyContent: "center", gap: "1.5rem" }}>
        <Main doing="rests">Rests</Main><Main doing="works">Works</Main><Main doing="done" done="Done">Done</Main><Main doing="refused">Refused</Main><Main disabled>Not possible</Main>
        <button className="button">Plain</button><button className="button second">Second</button><button className="button bare">Bare</button><button className="button yes">Yes, save it</button><button className="button danger">Stop it</button><button className="button" disabled>Off</button><button className="button second is-at-work">Working</button>
      </div>
      <Says>You could buy <b className="n">40 shares</b> and would lose <b className="n loss">₹1,718</b> at your stop.</Says>
      <div className="two">
        <div className="slab" style={{ padding: "1.5rem" }}>
          <h2>A slab of dark glass</h2>
          <p>With <span className="n gain">+2.31%</span>, <span className="n loss">−1.29%</span>, <span className="partial">partly known</span>, <span className="stale">old</span>, <span className="unknown">not known</span>, <span className="kept">kept back</span> and <span className="yours">your limit</span>.</p>
          <label className="field"><span className="label">The risk you accept: {risk / 20}% of your money</span><input type="range" className="slide" value={risk} style={{ "--at": `${risk}%` }} onChange={(e) => setRisk(+e.target.value)} /></label>
          <div className="either" role="group" aria-label="The day">{([["Falling", -1], ["Quiet", 0], ["Rising", 1]] as const).map(([name, m]) => <button key={name} type="button" aria-pressed={mood === m} onClick={() => setMood(m)}>{name}</button>)}</div>
        </div>
        <div className="slab over" style={{ padding: "1.5rem" }}>
          <h2>One that stands nearer</h2>
          <div className="row"><span className="chip">Changes nothing</span><span className="chip doubt">Something is missing</span><span className="chip made-up">Made-up</span><span className="chip loss">Failed</span><span className="chip gain">Kept</span><span className="chip yours-chip">Yours</span></div>
          <div className="row">{[["equity", "Shares"], ["etf", "Traded fund"], ["mutual_fund", "Fund"], ["gold_bond", "Gold"], ["government_bond", "Government bond"], ["bond", "Bond"], ["trust", "Property trust"], ["derivative", "Option"], ["cash", "Cash"], ["other", "Other"]].map(([kind, name]) => <span key={kind} className="asset" data-asset={kind}>{name}</span>)}</div>
          <ul className="legend" style={{ listStyle: "none" }}>{["Saffron", "Sapphire", "Lagoon", "Vermilion", "Ruby", "Amethyst", "Orchid", "Old gold"].map((name, n) => <li key={name} className="key"><Swatch row={n} square />{name}</li>)}</ul>
          <div className="loading"><div className="bone w2" /><div className="bone w3" /></div>
        </div>
      </div>
      <Next job={{ task: "Go through what I own and tell me the three things that could hurt me most" }} onExplain={() => undefined} steps={[
        { name: "See the whole bill", why: "Every charge of buying and selling these 40 shares", to: "/app/portfolio/size" },
        { name: "Write the idea down", why: "With your stop, so that you can look back at it", to: "/app/lab/journal" },
      ]} />
      <Rest name="Everything else in this answer"><p>Tables and further figures.</p></Rest>
    </Page>
  );
}

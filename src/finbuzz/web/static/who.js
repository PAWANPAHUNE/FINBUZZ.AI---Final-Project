// A page of a person who is no longer the one signed in goes away, with or without Finbuzz in reach.
const mine = document.currentScript.dataset.who;
const look = () => {
  if ((/(?:^|; )finbuzz_who=([^;]*)/.exec(document.cookie)?.[1] ?? "") === mine) return;
  document.body.textContent = "";
  location.reload();
};
for (const when of ["focus", "pageshow"]) addEventListener(when, look);
document.addEventListener("visibilitychange", look);
setInterval(look, 1000);
look();

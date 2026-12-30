// Shows a run while it works, by asking for the same page again.
const main = document.querySelector("main");
async function look() {
  try {
    const reply = await fetch(location.href);
    if (reply.redirected || !reply.ok) return location.reload();
    const fresh = new DOMParser().parseFromString(await reply.text(), "text/html");
    if (fresh.querySelector("main").innerHTML !== main.innerHTML && !main.querySelector("details[open]")) {
      main.replaceChildren(...fresh.querySelector("main").childNodes);
    }
  } catch {
    // Finbuzz may be restarting. Look again.
  }
  plan();
}
function plan() {
  const open = main.querySelector("[data-open]");
  if (open) setTimeout(look, Number(open.dataset.open));
}
plan();

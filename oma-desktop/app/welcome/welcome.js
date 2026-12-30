/* Shows one of three views: starting, the email for the account, or why OMA couldn't start. */
const byId = (id) => document.getElementById(id);
const form = byId("account"), email = byId("email"), submit = form.querySelector("button");

window.oma.onView((view) => {
  for (const id of ["starting", "account", "failed"]) byId(id).hidden = id !== view.name;
  if (view.name === "starting") byId("step").textContent = view.text;
  if (view.name === "failed") byId("reason").textContent = view.text;
  if (view.name === "account") {
    submit.disabled = false;
    email.focus();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  submit.disabled = true;
  byId("email-error").textContent = "";
  const problem = await window.oma.register(email.value.trim());
  if (!problem) return;
  byId("email-error").textContent = problem;
  submit.disabled = false;
  email.focus();
});

for (const button of document.querySelectorAll("[data-act]")) {
  button.addEventListener("click", () => window.oma.act(button.dataset.act));
}
window.oma.ready();

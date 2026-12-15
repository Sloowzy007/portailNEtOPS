/* NetOps - comportements côté navigateur.
 *
 * Confirmation avant une action destructive : ajouter l'attribut
 * data-confirm="Votre question ?" sur un <form> dans le HTML.
 * Si l'utilisateur répond « Annuler », le formulaire n'est pas envoyé.
 */
document.addEventListener("submit", (event) => {
  const message = event.target.dataset.confirm;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

/* Sur téléphone, le menu défile : la page courante doit rester visible. */
const nav = document.querySelector(".site-header nav");
const currentLink = nav && nav.querySelector('[aria-current="page"]');
if (currentLink) {
  const linkStart = currentLink.offsetLeft - nav.offsetLeft;
  if (linkStart + currentLink.offsetWidth > nav.clientWidth) {
    nav.scrollLeft = linkStart;
  }
}

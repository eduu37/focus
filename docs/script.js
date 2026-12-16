/* Focus · página de presentación para GitHub Pages.
 *
 * El repositorio se detecta solo cuando la página corre en GitHub Pages:
 *   https://<usuario>.github.io/<repositorio>/  ->  <usuario>/<repositorio>
 *   https://<usuario>.github.io/                ->  <usuario>/<usuario>.github.io
 *
 * Si publicas en otro dominio, escribe aquí "usuario/repositorio".
 */
const REPO_OVERRIDE = "";

(function () {
  "use strict";

  function detectRepo() {
    if (REPO_OVERRIDE) return REPO_OVERRIDE;
    const host = location.hostname.toLowerCase();
    if (!host.endsWith(".github.io")) return "";
    const owner = host.slice(0, -".github.io".length);
    const first = location.pathname.split("/").filter(Boolean)[0];
    const repo = first && !first.includes(".") ? first : owner + ".github.io";
    return owner + "/" + repo;
  }

  const repo = detectRepo();
  const downloadLinks = document.querySelectorAll("[data-download]");
  const repoLinks = document.querySelectorAll("[data-repo-link]");
  const note = document.querySelector("[data-download-note]");

  if (!repo) {
    // Vista local sin repositorio conocido: el botón lleva a la sección de descarga.
    downloadLinks.forEach(function (link) { link.setAttribute("href", "#descargar"); });
    repoLinks.forEach(function (link) { link.style.display = "none"; });
    return;
  }

  const repoUrl = "https://github.com/" + repo;
  // URL fija de GitHub para el archivo del último release: descarga directa.
  const downloadUrl = repoUrl + "/releases/latest/download/Focus.exe";

  downloadLinks.forEach(function (link) {
    link.setAttribute("href", downloadUrl);
    link.removeAttribute("target");
  });
  repoLinks.forEach(function (link) {
    link.setAttribute("href", repoUrl);
  });

  // Lee el último release solo para mostrar la versión en la nota.
  fetch("https://api.github.com/repos/" + repo + "/releases/latest")
    .then(function (response) { return response.ok ? response.json() : null; })
    .then(function (release) {
      if (!release) return;
      const assets = Array.isArray(release.assets) ? release.assets : [];
      const asset =
        assets.find(function (item) { return /\.(exe|msi)$/i.test(item.name); }) ||
        assets.find(function (item) { return /\.zip$/i.test(item.name); });
      if (asset && asset.browser_download_url) {
        downloadLinks.forEach(function (link) {
          link.setAttribute("href", asset.browser_download_url);
        });
      }
      if (note && release.tag_name) {
        note.textContent =
          "Última versión: " + release.tag_name + " · Windows 10 u 11 · Gratis · Tus datos quedan en tu equipo";
      }
    })
    .catch(function () {});
})();


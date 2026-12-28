// This page is shown at the address that could not be loaded, so loading it again leads there.
document.querySelector("#again").addEventListener("click", () => location.reload());
addEventListener("online", () => location.reload());

// Runway Ledger: where the repository of this page is, worked out from the page's own address.
//
// A project page on GitHub Pages lives at https://<account>.github.io/<repository>/... and its
// repository at https://github.com/<account>/<repository>. Anywhere else (a local server, a
// file on disk) there is no address to work out, and the answer is null: the link on the page
// then stays on the page, at the note that says where the code is.

export function repositoryAddress(place) {
  const host = String((place && place.hostname) || "").toLowerCase();
  const tail = ".github.io";
  if (!host.endsWith(tail)) return null;
  const account = host.slice(0, -tail.length);
  const name = String(place.pathname || "").split("/").filter(Boolean)[0];
  return account && name ? "https://github.com/" + account + "/" + name : null;
}

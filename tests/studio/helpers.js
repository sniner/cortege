// The modules of the studio register for events of the page when they are loaded.
globalThis.addEventListener ??= () => {};

export function equal(got, wanted, what) {
  const [a, b] = [got, wanted].map((v) => JSON.stringify(v));
  if (a !== b) throw new Error(`${what}: got ${a}, wanted ${b}`);
}

// What is worth a look in a playlist, and how much of it each artist has. Nothing here knows
// how that is shown. item(id) returns what a node plays, as in items.js.

const FULL = 0.15; // share of an artist in the playlist that fills the bar
const FEW = 3; // an artist with fewer tracks has no bar

// A rule goes through a playlist and yields the nodes that it finds, each with the reason.

/** The same artist twice in a row, unless one track goes on into the next on their album. */
function* artistInARow(graph, item) {
  for (const { s, t } of graph.edges) {
    const [one, two] = [item(s), item(t)];
    if (!one || !two || two.continues(one)) continue;
    const name = two.artists.find((artist) => one.artists.includes(artist));
    if (!name) continue;
    yield [s, `The next track is by ${name} too`];
    yield [t, `The track before is by ${name} too`];
  }
}

/** The same song twice in one round, also from another album. */
function* songAgain(graph, item) {
  const songs = Map.groupBy(Object.keys(graph.nodes).filter((id) => item(id)?.song), (id) => item(id).song);
  for (const ids of songs.values()) {
    for (const id of ids) {
      // On branches that exclude each other only one of them is played.
      const again = ids.some((other) => other !== id && (graph.reaches(id, other) || graph.reaches(other, id)));
      if (again) yield [id, "This song is in the playlist more than once"];
    }
  }
}

function* missingFile(graph, item) {
  for (const id of Object.keys(graph.nodes)) {
    if (item(id)?.missing ?? true) yield [id, "The file is missing"];
  }
}

/** Often there is a hidden track after it, and it may well be wanted. */
function* longSilence(graph, item) {
  for (const id of Object.keys(graph.nodes)) {
    const silence = item(id)?.silence;
    if (silence) yield [id, silence];
  }
}

const RULES = [artistInARow, songAgain, missingFile, longSilence];

/** The nodes to look at, each with a set of reasons. */
export function check(graph, item) {
  const found = new Map();
  for (const rule of RULES) {
    for (const [id, reason] of rule(graph, item)) found.set(id, (found.get(id) ?? new Set()).add(reason));
  }
  return found;
}

/** The first node of each place to look at. Nodes that are connected are one place. */
export function places(graph, found) {
  const firsts = new Set();
  const seen = new Set();
  for (const first of graph.layout().order) {
    if (!found.has(first) || seen.has(first)) continue;
    firsts.add(first);
    const todo = [first];
    while (todo.length) {
      const id = todo.pop();
      if (!found.has(id) || seen.has(id)) continue;
      seen.add(id);
      todo.push(...graph.before(id).map((e) => e.s), ...graph.after(id).map((e) => e.t));
    }
  }
  return firsts;
}

/** For the tracks of artists with several of them: { artist, tracks, of, fill }, where fill
 * is how much of the bar is filled, from 0 to 1. */
export function shares(graph, item) {
  const names = new Map(Object.keys(graph.nodes).map((id) => [id, item(id)?.artists ?? []]));
  const tracks = Object.keys(graph.nodes).filter((id) => item(id)?.song).length;
  const counts = new Map();
  for (const name of [...names.values()].flat()) counts.set(name, (counts.get(name) ?? 0) + 1);
  const result = new Map();
  for (const [id, artists] of names) {
    const [artist] = artists.toSorted((a, b) => counts.get(b) - counts.get(a));
    const own = counts.get(artist) ?? 0;
    if (own >= FEW) result.set(id, { artist, tracks: own, of: tracks, fill: Math.min(own / tracks / FULL, 1) });
  }
  return result;
}

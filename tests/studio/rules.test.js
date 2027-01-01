import { equal } from "./helpers.js";
const base = "../../src/cortege/web/studio";
const { END, Graph, START } = await import(`${base}/editor/graph.js`);
const { check, places, shares } = await import(`${base}/editor/rules.js`);
const { Playlist, Track } = await import(`${base}/items.js`);

const edge = (s, t, w = 1) => ({ s, t, w });
const track = (title, artist, album = title, position = 1, missing = false) =>
  new Track({ id: String(position), title, position, artist: [artist].flat(), missing, album: { id: album, title: album } });
/** A playlist of items one after the other, a, b, c and so on. */
function chain(...items) {
  const ids = items.map((_, i) => String.fromCharCode(97 + i));
  const way = [START, ...ids, END];
  const nodes = Object.fromEntries(ids.map((id, i) => [id, items[i]]));
  return [new Graph(nodes, way.slice(1).map((t, i) => edge(way[i], t))), (id) => nodes[id]];
}
const noted = ([graph, item]) => [...check(graph, item).keys()].sort();
const starts = ([graph, item]) => [...places(graph, check(graph, item))].sort();

// The same artist
let list = chain(track("One", "Ann"), track("Two", "Ann"), track("Three", "Bob"), track("Four", "Ann"));
equal(noted(list), ["a", "b"], "same artist in a row");
equal(starts(list), ["a"], "one place");
equal(noted(chain(track("One", ["Ann", "Bob"]), track("Two", ["Cid", "Bob"]))), ["a", "b"], "one artist in common");
equal(noted(chain(track("One", "Ann", "X", 3), track("Two", "Ann", "X", 4))), [], "goes on on the album");
equal(noted(chain(track("One", "Ann", "X", 4), track("Two", "Ann", "X", 3))), ["a", "b"], "backwards on the album");
equal(noted(chain(track("One", "Various Artists"), track("Two", "Various Artists"))), [], "compilations");
const inner = new Playlist({ id: 7, name: "Inner", tracks: 3 });
equal(noted(chain(track("One", "Ann"), inner, track("Two", "Ann"), inner)), [], "a playlist between them");

// The same song
equal(noted(chain(track("One", "Ann", "X"), track("Two", "Bob"), track("ONÉ", "Ann", "Best of", 9))), ["a", "c"], "same song");
equal(starts(chain(track("One", "Ann", "X"), track("Two", "Bob"), track("One", "Ann", "X"))), ["a", "c"], "two places");
equal(noted(chain(track("One", "Ann"), track("Two", "Bob"), track("One", "Cid"))), [], "a cover version");

// Branches: start, then a or b, then c
const song = track("One", "Ann");
const nodes = { a: song, b: song, c: track("Three", "Cid") };
const fork = new Graph(nodes, [edge(START, "a"), edge(START, "b"), edge("a", "c"), edge("b", "c"), edge("c", END)]);
equal([...check(fork, (id) => nodes[id]).keys()], [], "only one of two branches is played");

nodes.a = track("One", "Cid");
nodes.b = track("Two", "Cid");
let found = check(fork, (id) => nodes[id]);
equal([...found.keys()].sort(), ["a", "b", "c"], "both branches lead to the same artist");
equal([...places(fork, found)], ["a"], "where branches meet is one place");

// Missing files
equal(noted(chain(track("One", "Ann", "X", 1, true), track("Two", "Bob"))), ["a"], "missing");
equal(noted(chain(undefined, track("Two", "Bob"))), ["a"], "unknown track");
list = chain(track("One", "Ann", "X", 1, true), track("Two", "Ann"));
equal([...check(...list).get("a")].length, 2, "two reasons");

// Silence in the middle
const quiet = (start, length, title = "One") => new Track({ ...track(title, "Ann").data, silence: { start, length } });
found = check(...chain(quiet(258.3, 34.9), track("Two", "Bob"), quiet(10, 4.9, "Three")));
equal([...found].map(([id, reasons]) => [id, ...reasons]), [["a", "35 s of silence at 4:18"]], "long silence");
equal(quiet(3700, 125).silence, "2:05 min of silence at 1:01:40", "very long silence");

// Shares
const many = [...Array(17)].map((_, i) => track(`T${i}`, `N${i}`));
let part = shares(...chain(song, inner, song, song, ...many));
equal([...part.keys()], ["a", "c", "d"], "from three tracks on");
equal(part.get("a"), { artist: "Ann", tracks: 3, of: 20, fill: 1 }, "15% are full");
equal([...shares(...chain(song, song)).keys()], [], "two are too few");
part = shares(...chain(track("One", ["Bob", "Ann"]), song, song, ...many));
equal(part.get("a").artist, "Ann", "the artist with the most tracks");

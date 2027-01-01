import { equal } from "./helpers.js";
globalThis.document ??= { querySelector: () => null };
const { bars } = await import("../../src/cortege/web/studio/editor/overview.js");

const track = (lane = 0, mark = null, off = false) => ({ lane, mark, off });
const drawn = (tracks, height) => {
  const { bars: found, slots } = bars(tracks, height);
  return [found.map(({ slot, lane, mark, off }) => `${slot}/${lane}${mark ? ` ${mark}` : ""}${off ? " off" : ""}`).join(", "), slots];
};
equal(drawn([track(), track(1), track()], 100), ["0/0, 1/1, 2/0", 3], "a bar for each");
equal(drawn([track(), track(), track(1), track()], 6), ["0/0, 1/1, 1/0", 2], "two in a bar, but one for each lane");
equal(drawn([track(0, "noted"), track(0, "air"), track(0, "found"), track()], 6), ["0/0 air, 1/0 found", 2], "the most important mark");
equal(drawn([track(9)], 100), ["0/5", 1], "further to the right than there are columns");
equal(drawn([track(), track(), track()], 6)[1], 1.5, "the last bar has fewer");
equal(bars(Array.from({ length: 2777 }, () => track()), 611).bars.length, 199, "many tracks");
equal(drawn([track(0, "noted", true), track(), track(0, "noted"), track(0, "air", true)], 6), ["0/0, 1/0 noted", 2], "tracks that are off do not count beside others");
equal(drawn([track(0, null, true), track(0, "noted", true), track(1, null, true)], 6), ["0/0 noted off, 1/1 off", 1.5], "all of them off");

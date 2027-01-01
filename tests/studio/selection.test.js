import { equal } from "./helpers.js";
import { Selection } from "../../src/cortege/web/studio/editor/selection.js";

const order = ["a", "b", "c", "d", "e"];
const made = new Selection();
const click = (id, how = "only") => {
  made.choose(id, how, order);
  return [[...made.ids].sort().join(""), made.last];
};
equal(click("b", "range"), ["b", "b"], "a range without a beginning");
equal(click("d", "range"), ["bcd", "d"], "a range");
equal(click("a", "range"), ["ab", "a"], "a range upwards, from the same beginning");
equal(click("d", "toggle"), ["abd", "d"], "one more");
equal(click("e", "range"), ["de", "e"], "a range from there");
equal(click("e", "toggle"), ["d", "d"], "one less");
equal(click("d", "toggle"), ["", null], "none");
equal(click("c"), ["c", "c"], "only one");
made.set(["a", "c"]);
made.prune({ has: (id) => id === "a" });
equal([[...made.ids], made.last], [["a"], null], "gone from the graph");

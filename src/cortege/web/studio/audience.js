// How many people listen to a channel now and did during the last day, as a small chart.

import { count, el, get } from "./common.js";

const HOURS = 24;
const HEIGHT = 40;
const WIDTH = 1000; // stretched to the width of the page

const svg = (tag, attributes) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
};
const clock = (time) => new Date(time * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/** The chart; its line is flat if nobody listened. listeners is the number now. */
export async function audience({ id, listeners }) {
  const { end, changes } = await get(`/api/channels/${id}/audience?hours=${HOURS}`);
  // The service stores a change a few seconds after it knows of it.
  if (changes.at(-1).listeners !== listeners) changes.push({ time: end, listeners });
  const most = Math.max(...changes.map((c) => c.listeners));
  const start = end - HOURS * 3600;
  const x = (time) => ((time - start) / (end - start)) * WIDTH;
  const y = (n) => HEIGHT - 1 - (n / Math.max(most, 1)) * (HEIGHT - 3);
  // The number stays the same until it changes, so the line has steps.
  const line = changes.map((c, i) => (i ? `H${x(c.time)}V${y(c.listeners)}` : `M0 ${y(c.listeners)}`)).join("") + `H${WIDTH}`;
  const now = listeners ? `${count(listeners, "listener")} now` : "Nobody is listening now";
  const summary = most ? `${now} · at most ${most.toLocaleString("en")} in the last ${HOURS} hours` : `Nobody listened in the last ${HOURS} hours`;
  const chart = svg("svg", { viewBox: `0 0 ${WIDTH} ${HEIGHT}`, preserveAspectRatio: "none", role: "img",
    "aria-label": summary });
  const cursor = svg("line", { class: "cursor", y1: 0, y2: HEIGHT, visibility: "hidden" });
  chart.append(svg("path", { class: "area", d: `${line}V${HEIGHT}H0Z` }), svg("path", { class: "line", d: line }), cursor);

  const text = el("p", { class: "dim" }, summary);
  chart.addEventListener("pointermove", (e) => {
    const box = chart.getBoundingClientRect();
    const share = Math.min(Math.max((e.clientX - box.left) / box.width, 0), 1);
    const time = start + share * (end - start);
    cursor.setAttribute("x1", share * WIDTH);
    cursor.setAttribute("x2", share * WIDTH);
    cursor.setAttribute("visibility", "visible");
    text.textContent = `${clock(time)}, ${count(changes.findLast((c) => c.time <= time).listeners, "listener")}`;
  });
  chart.addEventListener("pointerleave", () => {
    cursor.setAttribute("visibility", "hidden");
    text.textContent = summary;
  });
  return el("div", { class: "audience" }, text, chart);
}

import { Fragment } from "react";
import { Link, NavLink } from "react-router-dom";
import { getLang, t } from "./core";

type Props = Record<string, unknown>;
const ATTRS = ["title", "aria-label", "placeholder", "alt"];
const LINKS = new Set<unknown>([Link, NavLink]);   // render <a> inside the library, out of reach of our factory
const SKIP = new Set(["code", "pre", "style", "script", "textarea"]);
const isText = (c: unknown): c is string | number => typeof c === "string" || typeof c === "number";
const isGap = (c: unknown) => c === null || c === undefined || typeof c === "boolean";

/** Joins neighbouring text such as ["Round ", 3, " is closed"] so that it is translated as one sentence. */
function children(c: unknown): unknown {
  if (typeof c === "string") return t(c);
  if (!Array.isArray(c)) return c;
  const out: unknown[] = c.map((x) => (Array.isArray(x) ? children(x) : x));
  for (let i = 0; i < out.length; i++) {
    if (!isText(out[i])) continue;
    const at = [i];
    let j = i + 1;
    for (; j < out.length && (isText(out[j]) || isGap(out[j])); j++) if (isText(out[j])) at.push(j);
    const whole = at.map((k) => String(out[k])).join("");
    const done = t(whole);
    if (done !== whole) at.forEach((k, n) => { out[k] = n ? null : done; });   // positions stay the same for React
    i = j - 1;
  }
  return out;
}

export function localize(type: unknown, props: Props): Props {
  if (getLang() === "en" || !props || !(typeof type === "string" || type === Fragment || LINKS.has(type)) || SKIP.has(type as string) || props.translate === "no") return props;
  const p: Props = { ...props };
  // an <option> without a value submits its text: keep the original
  if (type === "option" && p.value === undefined && isText(p.children)) p.value = p.children;
  for (const a of ATTRS) if (typeof p[a] === "string") p[a] = t(p[a] as string);
  if ("children" in p) p.children = children(p.children);
  return p;
}

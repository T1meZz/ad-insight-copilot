import { useSyncExternalStore } from "react";
import zh from "./zh.json";

/** English is the source language. Chinese is looked up by the English text; keys may hold {0}, {1} for changing parts. */
export type Lang = "en" | "zh";
const KEY = "adinsight.lang";
const DICT = zh as Record<string, string>;
const listeners = new Set<() => void>();
const stored = (): Lang => { try { return localStorage.getItem(KEY) === "zh" ? "zh" : "en"; } catch { return "en"; } };
let lang: Lang = stored();

export const getLang = () => lang;
export function setLang(l: Lang) {
  lang = l;
  try { localStorage.setItem(KEY, l); } catch { /* private mode: keep it for this visit */ }
  document.documentElement.lang = l === "zh" ? "zh-CN" : "en";
  listeners.forEach((f) => f());
}
export const useLang = () => useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f); }, getLang);
export const locale = () => (lang === "zh" ? "zh-CN" : "en-US");

/** {0} any text, {#0} a number, date or range only, [s] optional plural. */
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const TOKEN = /(\{#?\d\}|\[s\])/;
const ANY = "((?:(?![.!?]\\s| = ).)+?)";   // never runs across a sentence end
const NUM = "((?:[^A-Za-z]|x\\b|[KM]\\b|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)+?)";
const literal = (k: string) => k.replace(/\{#?\d\}|\[s\]/g, "").length;
const PATTERNS = Object.keys(DICT).filter((k) => TOKEN.test(k)).sort((a, b) => literal(b) - literal(a)).map((k) => ({
  rx: new RegExp(`^${k.split(TOKEN).map((p) => (p === "[s]" ? "s?" : /^\{#\d\}$/.test(p) ? NUM : /^\{\d\}$/.test(p) ? ANY : esc(p))).join("")}$`, "s"),
  ids: [...k.matchAll(/\{#?(\d)\}/g)].map((m) => m[1]), out: DICT[k].replace(/\{#/g, "{"),
}));
const MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec";
const DATE = new RegExp(`\\b(${MONTHS}) (\\d{1,2})(?:, (\\d{4}))?\\b`, "g");
const dates = (s: string) => s.replace(DATE, (_, m: string, d: string, y?: string) => `${y ? `${y}年` : ""}${MONTHS.split("|").indexOf(m) + 1}月${d}日`);
const plain = (s: string) => !/[A-Za-z]{2}/.test(s);
const memo = new Map<string, string>();
export const missing = new Set<string>();

const has = (s: string) => Object.prototype.hasOwnProperty.call(DICT, s);
/** No space after Chinese punctuation, one space between English sentences. */
const join = (p: string[]) => p.map((x, i) => (i === 0 || "。！？；".includes(p[i - 1].slice(-1)) ? x : ` ${x}`)).join("");

function match(s: string, depth: number): string | null {
  for (const p of PATTERNS) {
    const m = p.rx.exec(s);
    if (m) return p.out.replace(/\{(\d)\}/g, (_, i: string) => run(m[p.ids.indexOf(i) + 1], depth + 1));
  }
  return null;
}

function find(s: string, depth: number): string | null {
  const hit = has(s) ? DICT[s] : match(s, depth);
  if (hit !== null) return hit;
  const parts = s.split(/(?<=[.!?])\s+/);
  if (parts.length > 1) {
    const out: string[] = [];
    let any = false;
    for (let i = 0; i < parts.length; ) {      // longest known run of sentences first
      let j = Math.min(parts.length, i + 4);
      for (; j > i + 1 && !has(parts.slice(i, j).join(" ")); j--);
      const one = parts.slice(i, j).join(" "), done = j > i + 1 ? DICT[one] : find(one, depth + 1);
      any ||= done !== null;
      out.push(done ?? one);
      i = j;
    }
    if (any) return join(out);      // otherwise the full stop may belong to an abbreviation such as "est."
  }
  if (s.endsWith(".") && s.length > 1) { const t1 = find(s.slice(0, -1), depth + 1); if (t1) return `${t1}。`; }
  const tail = /^(.+) ([-+]?\$?\d[\d.,]*[%x]?)$/.exec(s);          // "Add-to-cart rate -23.8%"
  if (tail && has(tail[1])) return `${DICT[tail[1]]} ${tail[2]}`;
  for (const [sep, to] of [["; ", "；"], [", ", "，"], [" · ", " · "], [" → ", " → "], [": ", "："], [" = ", " = "]]) {
    const q = s.split(sep);
    if (q.length < 2 || s.length > 200) continue;
    const t = q.map((x) => (plain(x) ? x : find(x, depth + 1)));
    if (t.some((x, i) => x !== null && x !== q[i])) return t.map((x, i) => x ?? q[i]).join(to);
  }
  const d = dates(s);
  return d === s ? null : d;
}

function run(s: string, depth = 0): string {
  const core = s.trim();
  if (!core || depth > 6) return s;
  if (plain(core)) return has(core) ? DICT[core] : s;
  let hit = find(core, depth);
  const lead = /^([.,;:—·]) +(?=\S)/.exec(core);      // text that follows a bold label
  if (hit === null && lead) { const rest = core.slice(lead[0].length), done = run(rest, depth + 1); if (done !== rest || ".,;:".includes(lead[1])) hit = ({ ".": "。", ",": "，", ";": "；", ":": "：" }[lead[1]] ?? `${lead[1]} `) + done; }
  return hit === null ? s : s.replace(core, () => dates(hit));
}

/** Runs `fn` with translation off: for documents that must be shown exactly as written. */
export function untranslated<T>(fn: () => T): T {
  const was = lang;
  lang = "en";
  try { return fn(); } finally { lang = was; }
}

export function t(s: string): string {
  if (lang === "en" || /^\s*$/.test(s)) return s;
  let out = memo.get(s);
  if (out === undefined) {
    out = run(s).replace(/([A-Za-z])([\u4e00-\u9fff])/g, "$1 $2").replace(/([\u4e00-\u9fff])([A-Za-z])/g, "$1 $2");
    if (memo.size > 5000) memo.clear();
    memo.set(s, out);
    if (import.meta.env.DEV && /[A-Za-z]{3}/.test(out)) missing.add(s.trim());
  }
  return out;
}

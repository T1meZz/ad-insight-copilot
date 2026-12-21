/** JSX factory used by this app (see vite.config.ts): React's own, plus translation of visible text on HTML elements. */
import * as R from "react/jsx-runtime";
import { localize } from "./element";

export type { JSX } from "react/jsx-runtime";
export const Fragment = R.Fragment;
export const jsx = ((type: never, props: never, key: never) => R.jsx(type, localize(type, props) as never, key)) as typeof R.jsx;
export const jsxs = ((type: never, props: never, key: never) => R.jsxs(type, localize(type, props) as never, key)) as typeof R.jsxs;

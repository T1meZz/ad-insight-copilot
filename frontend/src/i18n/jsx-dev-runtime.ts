import * as Dev from "react/jsx-dev-runtime";
import { localize } from "./element";

export type { JSX } from "react/jsx-runtime";
type Factory = (type: unknown, props: Record<string, unknown>, ...rest: unknown[]) => unknown;
const base = (Dev as unknown as { jsxDEV: Factory }).jsxDEV;
export const Fragment = Dev.Fragment;
export const jsxDEV: Factory = (type, props, ...rest) => base(type, localize(type, props), ...rest);

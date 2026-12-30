import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// jsdom draws nothing, so nothing there ever changes its size.
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} };

afterEach(cleanup);

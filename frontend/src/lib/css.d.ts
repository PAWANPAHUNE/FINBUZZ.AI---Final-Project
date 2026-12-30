import "react";

// Our own CSS variables may be set from a component: style={{ "--n": 2 }}.
declare module "react" {
  interface CSSProperties {
    [name: `--${string}`]: string | number | undefined;
  }
}

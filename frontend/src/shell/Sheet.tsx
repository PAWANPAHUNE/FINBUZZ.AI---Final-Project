import { useEffect, type ReactNode } from "react";

/** The name of a page on its sheet and in the browser's tab. */
export function Sheet({ title, margin, children }: { title: string; margin?: ReactNode; children?: ReactNode }) {
  useTitle(title);
  return <Block margin={margin}><h1>{title}</h1>{children}</Block>;
}

/** One section of a sheet. The margin says where its figures come from: day, source, what is missing. */
export function Block({ margin, children, id }: { margin?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <section className="block" id={id}>
      <div className="main">{children}</div>
      {margin && <div className="margin">{margin}</div>}
    </section>
  );
}

export function useTitle(title: string): void {
  useEffect(() => {
    document.title = `${title} · Finbuzz`;
  }, [title]);
}

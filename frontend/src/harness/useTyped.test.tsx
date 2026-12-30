import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, Link, RouterProvider } from "react-router";
import { expect, test } from "vitest";
import { useTyped } from "./useTyped";

function Box() {
  const [typed, setTyped] = useTyped();
  return <><input value={typed} onChange={(e) => setTyped(e.target.value)} /><Link to="/there">There</Link></>;
}

test("the word goes into the address, but never calls back a page that is on its way", async () => {
  let arrive = () => {};
  const router = createMemoryRouter([{ path: "/", Component: Box }, { path: "/there", loader: () => new Promise((done) => { arrive = () => done(null); }), element: <h1>Arrived</h1> }]);
  render(<RouterProvider router={router} />);
  await userEvent.type(screen.getByRole("textbox"), "tax");
  await waitFor(() => expect(router.state.location.search).toBe("?q=tax"));

  await userEvent.type(screen.getByRole("textbox"), "es");
  await userEvent.click(screen.getByRole("link"));
  await act(() => new Promise((later) => setTimeout(later, 400)));
  await act(async () => arrive());
  expect(await screen.findByRole("heading", { name: "Arrived" })).toBeTruthy();
});

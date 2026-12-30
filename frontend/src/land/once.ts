// A land grows before one's eyes the first time in a day. At every other visit it stands there.
const thisDay = () => new Date().toDateString();

export function isFirstToday(name: string): boolean {
  try {
    return localStorage.getItem(name) !== thisDay();
  } catch {
    return false;
  }
}
export function wasShown(name: string): void {
  try {
    localStorage.setItem(name, thisDay());
  } catch {
    // A browser that keeps nothing shows the finished land.
  }
}

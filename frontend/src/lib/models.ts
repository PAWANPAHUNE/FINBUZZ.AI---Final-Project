/** "openai/gpt-oss-120b" as a person says it. The same as `called` in src/finbuzz/models/catalog.py. */
export function modelName(id: string): string {
  const name = /^(sonnet|opus|haiku)$/.exec(id)?.[1] ?? "", exact = /^claude-([a-z]+)-(\d+)-(\d+)(?:-\d+)?$/.exec(id);
  if (name || exact) return `Claude ${(name || exact![1]!).replace(/^./, (l) => l.toUpperCase())}${exact ? ` ${exact[2]}.${exact[3]}` : ""}`;
  return id.replace(/^.*\//, "").replace(/-(\d+)b$/i, " $1B").replace(/^gpt-oss/i, "GPT-OSS").replace(/^qwen/i, "Qwen ");
}

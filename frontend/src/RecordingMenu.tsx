import type { Context } from "./main";
import { Clock3, ChevronDown } from "lucide-react";
import { short } from "./api";
export function RecordingMenu({ ctx }: { ctx: Context }) {
  const s = ctx.session;
  return (
    <label>
      <Clock3 />
      <select
        aria-label="Capture time"
        value={s.recording || ""}
        disabled={ctx.blocked}
        onChange={(e) =>
          ctx.patch({
            recording: e.target.value || undefined,
            selected: e.target.value ? 0 : 5,
            cell: undefined,
            run: undefined,
            ranking: undefined,
          })
        }
      >
        {s.demo && <option value="">Demo signals</option>}
        {s.library?.map((r) => (
          <option key={r.id} value={r.id}>
            {r.date.replace("T", " ")} UTC · {short(r.id)}
          </option>
        ))}
      </select>
      <ChevronDown />
    </label>
  );
}

import { TYPES } from "./catalog";
import { ICONS } from "./icons";
import { add } from "./store";
import type { NodeType } from "./types";

export const MIME = "application/x-archsim";

export function Palette() {
  return (
    <aside className="palette" aria-label="Add resources">
      <h2>Add</h2>
      <ul>
        {(Object.keys(TYPES) as NodeType[]).map((type) => {
          const Icon = ICONS[type];
          return (
            <li key={type}>
              <button
                draggable data-type={type} onClick={() => add(type)}
                onDragStart={(event) => { event.dataTransfer.setData(MIME, type); event.dataTransfer.effectAllowed = "copy"; }}
              >
                <Icon size={18} aria-hidden />
                <span><b>{TYPES[type].label}</b><small>{TYPES[type].blurb}</small></span>
              </button>
            </li>
          );
        })}
      </ul>
      <p>Click to add, or drag onto the canvas. Pull a line from one resource to another to say who talks to whom.</p>
    </aside>
  );
}

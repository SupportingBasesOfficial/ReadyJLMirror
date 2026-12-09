import { useRef } from "react";
import { GripVertical } from "lucide-react";

interface DraggableThProps {
  index: number;
  onMove: (from: number, to: number) => void;
  children: React.ReactNode;
  className?: string;
  fixed?: boolean; // non-reorderable (e.g. actions column)
}

export function DraggableTh({ index, onMove, children, className = "", fixed = false }: DraggableThProps) {
  const dragOver = useRef<number | null>(null);

  if (fixed) {
    return (
      <th className={`px-4 py-2.5 font-medium ${className}`}>{children}</th>
    );
  }

  return (
    <th
      className={`px-4 py-2.5 font-medium group select-none ${className}`}
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData("text/plain", String(index));
        e.dataTransfer.effectAllowed = "move";
      }}
      onDragOver={(e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        dragOver.current = index;
      }}
      onDrop={(e) => {
        e.preventDefault();
        const from = Number(e.dataTransfer.getData("text/plain"));
        const to = dragOver.current ?? index;
        if (from !== to) onMove(from, to);
        dragOver.current = null;
      }}
      onDragLeave={() => { dragOver.current = null; }}
    >
      <span className="flex items-center gap-1">
        <GripVertical
          size={11}
          className="opacity-0 group-hover:opacity-40 cursor-grab text-[var(--text-muted)] flex-shrink-0"
        />
        {children}
      </span>
    </th>
  );
}

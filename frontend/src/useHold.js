import { useRef, useState } from "react";

// Hidden "press and hold" switch: true while a finger (or mouse) is down on the element.
// With a delay, it turns on only after that many ms; `cancel` turns it off (e.g. when a swipe starts).
export default function useHold(delay = 0) {
  const [held, setHeld] = useState(false);
  const timer = useRef();
  const off = () => {
    clearTimeout(timer.current);
    setHeld(false);
  };
  return [
    held,
    {
      onPointerDown: () => {
        if (delay) timer.current = setTimeout(() => setHeld(true), delay);
        else setHeld(true);
      },
      onPointerUp: off,
      onPointerCancel: off,
      onPointerLeave: off,
      onContextMenu: (e) => e.preventDefault(), // long press must not open a menu
    },
    off,
  ];
}

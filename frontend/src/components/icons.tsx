// Inline SVG icons drawn with the current text colour, so they match the
// theme in light and dark mode and never depend on a font's arrow glyphs.
// Directional icons flip automatically in right-to-left layouts (see the
// .icon--mirror rule in globals.css).

import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement> & { size?: number; mirror?: boolean };

function Svg({ size = 18, mirror, className, children, ...rest }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className={`icon${mirror ? " icon--mirror" : ""}${className ? ` ${className}` : ""}`}
      {...rest}
    >
      {children}
    </svg>
  );
}

// Chevrons are used for paging; the direction is already decided by the
// caller, so they never mirror.
export const ChevronLeft = (p: IconProps) => (
  <Svg {...p}><path d="M15 6l-6 6 6 6" /></Svg>
);
export const ChevronRight = (p: IconProps) => (
  <Svg {...p}><path d="M9 6l6 6-6 6" /></Svg>
);
export const ChevronDown = (p: IconProps) => (
  <Svg {...p}><path d="M6 9l6 6 6-6" /></Svg>
);
export const ChevronUp = (p: IconProps) => (
  <Svg {...p}><path d="M6 15l6-6 6 6" /></Svg>
);
// "Back" and "forward" arrows follow the reading direction.
export const ArrowBack = (p: IconProps) => (
  <Svg mirror {...p}><path d="M19 12H5" /><path d="M11 18l-6-6 6-6" /></Svg>
);
export const ArrowForward = (p: IconProps) => (
  <Svg mirror {...p}><path d="M5 12h14" /><path d="M13 6l6 6-6 6" /></Svg>
);
export const ArrowUp = (p: IconProps) => (
  <Svg {...p}><path d="M12 19V5" /><path d="M6 11l6-6 6 6" /></Svg>
);
export const ExternalLink = (p: IconProps) => (
  <Svg mirror {...p}><path d="M14 5h5v5" /><path d="M19 5l-9 9" /><path d="M17 13v5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1h5" /></Svg>
);
export const Check = (p: IconProps) => (
  <Svg {...p}><path d="M5 12.5l4.5 4.5L19 7.5" /></Svg>
);
export const Close = (p: IconProps) => (
  <Svg {...p}><path d="M6 6l12 12" /><path d="M18 6L6 18" /></Svg>
);
export const Copy = (p: IconProps) => (
  <Svg {...p}><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V5a1 1 0 0 1 1-1h10" /></Svg>
);

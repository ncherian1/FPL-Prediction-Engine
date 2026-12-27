import { useId } from "react";
import { kitFor } from "../teams";

// A generic football shirt drawn in the club's colours. Goalkeepers wear the club's keeper colour,
// as on the official FPL pitch view.
const SHIRT =
  "M36 6 Q50 16 64 6 L76 10 L96 26 L85 44 L74 37 L74 94 L26 94 L26 37 L15 44 L4 26 L24 10 Z";
const LEFT_SLEEVE = "M24 10 L4 26 L15 44 L26 37 L26 16 Z";
const RIGHT_SLEEVE = "M76 10 L96 26 L85 44 L74 37 L74 16 Z";

export function Jersey({ team, goalkeeper = false, size = 40 }: { team: string; goalkeeper?: boolean; size?: number }) {
  const kit = kitFor(team);
  const id = useId().replace(/:/g, "");
  const primary = goalkeeper ? kit.gk : kit.primary;
  const pattern = goalkeeper ? "solid" : kit.pattern;
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" role="img" aria-label={`${kit.name}${goalkeeper ? " goalkeeper" : ""} shirt`}>
      <defs>
        <clipPath id={`shirt-${id}`}>
          <path d={SHIRT} />
        </clipPath>
      </defs>
      <g clipPath={`url(#shirt-${id})`}>
        <path d={SHIRT} fill={primary} />
        {pattern === "stripes" &&
          [30, 46, 62].map((x) => <rect key={x} x={x} y={0} width={8} height={100} fill={kit.secondary} />)}
        {pattern === "hoops" &&
          [34, 54, 74].map((y) => <rect key={y} x={0} y={y} width={100} height={10} fill={kit.secondary} />)}
        {pattern === "sleeves" && (
          <>
            <path d={LEFT_SLEEVE} fill={kit.secondary} />
            <path d={RIGHT_SLEEVE} fill={kit.secondary} />
          </>
        )}
        {pattern === "stripes" && (
          <>
            <path d={LEFT_SLEEVE} fill={primary} />
            <path d={RIGHT_SLEEVE} fill={primary} />
          </>
        )}
      </g>
      {/* collar + outline keep light shirts visible on the dark background */}
      <path d="M36 6 Q50 16 64 6" fill="none" stroke={goalkeeper ? "#111" : kit.secondary} strokeWidth={4} />
      <path d={SHIRT} fill="none" stroke="rgba(255,255,255,0.28)" strokeWidth={2} strokeLinejoin="round" />
    </svg>
  );
}

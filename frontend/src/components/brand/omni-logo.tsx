"use client";

import { useId } from "react";
import type { SVGProps } from "react";

type OmniLogoProps = SVGProps<SVGSVGElement> & {
  size?: number;
  animated?: boolean;
};

export function OmniLogo({
  size = 48,
  animated = false,
  className = "",
  ...props
}: OmniLogoProps) {
  const rawId = useId();
  const id = rawId.replace(/:/g, "");
  const gradientId = `${id}-gradient`;
  const coreId = `${id}-core`;
  const glowId = `${id}-glow`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 128 104"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      role="img"
      aria-label="OmniAI"
      className={`omni-logo ${animated ? "omni-logo-animated" : ""} ${className}`}
      {...props}
    >
      <defs>
        <linearGradient id={gradientId} x1="12" y1="12" x2="116" y2="92" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#A78BFA" />
          <stop offset="0.48" stopColor="#8057F5" />
          <stop offset="1" stopColor="#36D9E8" />
        </linearGradient>

        <radialGradient id={coreId}>
          <stop stopColor="#FFFFFF" />
          <stop offset="0.35" stopColor="#A78BFA" />
          <stop offset="1" stopColor="#36D9E8" />
        </radialGradient>

        <filter id={glowId} x="-40%" y="-40%" width="180%" height="180%">
          <feGaussianBlur stdDeviation="5" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      <g
        stroke={`url(#${gradientId})`}
        strokeWidth="11"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M48 17C29 17 16 31 16 52S29 87 48 87 80 73 80 52 67 17 48 17Z" />
        <path d="M58 87L91 17L124 87" />
        <path d="M73 58H109" />
      </g>

      <circle
        cx="80"
        cy="52"
        r="5.5"
        fill={`url(#${coreId})`}
        filter={`url(#${glowId})`}
        className="omni-logo-core"
      />
    </svg>
  );
}

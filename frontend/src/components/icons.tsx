/** 표 안에서 쓰는 선 아이콘. 뜻은 옆의 글자가 전하므로 보조 기기에는 숨긴다. */

import type { ReactNode } from 'react'
import type { ApplyMethod } from '../api/types'

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg
      className="icon"
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {children}
    </svg>
  )
}

export function ApplyIcon({ apply }: { apply: ApplyMethod }) {
  switch (apply) {
    case 'restart':
      return (
        <Icon>
          <path d="M3 12a9 9 0 1 0 3-6.7" />
          <path d="M3 4v5h5" />
        </Icon>
      )
    case 'reconfigure':
      return (
        <Icon>
          <path d="M4 8h9M19 8h1M4 16h1M11 16h9" />
          <circle cx="16" cy="8" r="3" />
          <circle cx="8" cy="16" r="3" />
        </Icon>
      )
    case 'runtime':
      return (
        <Icon>
          <path d="M5 12.5l4.5 4.5L19 7.5" />
        </Icon>
      )
  }
}

export function LockIcon() {
  return (
    <Icon>
      <rect x="5" y="11" width="14" height="9" rx="2" />
      <path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </Icon>
  )
}

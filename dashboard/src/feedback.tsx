import { useEffect, useRef, useState, type ReactNode } from "react";
import { PLATFORM_NAMES } from "./api";

export function PlatformBadge({ platform }: { platform: string }) {
  return <span className={`badge ${platform}`}>{PLATFORM_NAMES[platform] ?? platform}</span>;
}

export function SkeletonBlock({ rows = 4, tall }: { rows?: number; tall?: boolean }) {
  return (
    <div className={`skeleton-stack${tall ? " tall" : ""}`} aria-hidden>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="skeleton-line" style={{ width: `${88 - i * 8}%` }} />
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <strong>{title}</strong>
      {hint ? <p>{hint}</p> : null}
      {action}
    </div>
  );
}

export function ErrorPanel({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="error-panel">
      <h2>加载失败</h2>
      <p>{message}</p>
      <p className="muted">
        请确认 API 已启动：<code>python -m api.main</code> 或{" "}
        <code>uvicorn api.main:app --port 8787</code>
      </p>
      <button type="button" className="btn" onClick={onRetry}>
        重试
      </button>
    </div>
  );
}

export function AnimatedNumber({ value, suffix = "" }: { value: number; suffix?: string }) {
  const [display, setDisplay] = useState(0);
  const prev = useRef(0);

  useEffect(() => {
    const from = prev.current;
    const to = value;
    prev.current = to;
    const start = performance.now();
    const dur = 480;
    let raf = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / dur);
      const eased = 1 - (1 - t) ** 3;
      setDisplay(Math.round(from + (to - from) * eased));
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value]);

  return (
    <span className="anim-num">
      {display.toLocaleString()}
      {suffix}
    </span>
  );
}

export function DetailDrawer({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <div className="drawer-root" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" className="drawer-backdrop" aria-label="关闭" onClick={onClose} />
      <aside className="drawer-panel">
        <header className="drawer-head">
          <h3>{title}</h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="关闭详情">
            ✕
          </button>
        </header>
        <div className="drawer-body">{children}</div>
      </aside>
    </div>
  );
}

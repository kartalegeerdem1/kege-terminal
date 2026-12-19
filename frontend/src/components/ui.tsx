import type { ButtonHTMLAttributes, ReactNode } from "react";

export const cx = (...a: (string | false | null | undefined)[]) => a.filter(Boolean).join(" ");

export function Card({ title, right, children, className, pad = true }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={cx("rounded-lg border border-line bg-surface", className)}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-2.5">
          <h2 className="text-[13px] font-semibold tracking-wide text-muted uppercase">{title}</h2>
          {right}
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: string }) {
  return (
    <div className="min-w-0">
      <div className="text-[11px] font-medium uppercase tracking-wider text-dim">{label}</div>
      <div className={cx("num mt-0.5 truncate text-lg font-semibold", tone)}>{value}</div>
      {sub && <div className="num mt-0.5 text-xs text-muted">{sub}</div>}
    </div>
  );
}

type Tone = "bull" | "bear" | "warn" | "muted" | "accent";
const toneCls: Record<Tone, string> = {
  bull: "bg-bull-soft text-bull border-bull/30",
  bear: "bg-bear-soft text-bear border-bear/30",
  warn: "bg-warn-soft text-warn border-warn/30",
  muted: "bg-surface-2 text-muted border-line",
  accent: "bg-accent/10 text-accent border-accent/30",
};
export function Badge({ tone = "muted", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return <span title={title} className={cx("inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap", toneCls[tone])}>{children}</span>;
}

export function DirBadge({ dir }: { dir: string }) {
  return dir === "LONG" ? <Badge tone="bull">LONG</Badge> : <Badge tone="bear">SHORT</Badge>;
}

export function ScoreBadge({ score }: { score: number | null | undefined }) {
  if (score === null || score === undefined) return <span className="text-dim">—</span>;
  const tone: Tone = score >= 85 ? "bull" : score >= 70 ? "accent" : score >= 50 ? "warn" : "muted";
  return <Badge tone={tone} title="Sezgisel teknik kalite puanı — kazanma olasılığı DEĞİLDİR">{score.toFixed(0)}/100</Badge>;
}

export function Button({ variant = "default", className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "default" | "primary" | "danger" | "ghost" }) {
  const v = {
    default: "border-line-strong bg-surface-2 hover:bg-line text-fg",
    primary: "border-bull/40 bg-bull/15 hover:bg-bull/25 text-bull",
    danger: "border-bear/40 bg-bear/10 hover:bg-bear/20 text-bear",
    ghost: "border-transparent hover:bg-surface-2 text-muted",
  }[variant];
  return <button {...p} className={cx("inline-flex min-h-9 items-center justify-center gap-1.5 rounded-md border px-3 text-sm font-medium transition-colors disabled:opacity-50", v, className)} />;
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { id: T; label: ReactNode }[] }) {
  return (
    <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-line">
      {items.map((it) => (
        <button key={it.id} role="tab" aria-selected={value === it.id} onClick={() => onChange(it.id)}
          className={cx("min-h-10 whitespace-nowrap border-b-2 px-3 text-sm font-medium", value === it.id ? "border-accent text-fg" : "border-transparent text-muted hover:text-fg")}>
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="py-8 text-center text-sm text-dim">{children}</div>;
}

export function ErrorBox({ error }: { error: string | null }) {
  if (!error) return null;
  return <div role="alert" className="rounded-md border border-bear/40 bg-bear-soft px-3 py-2 text-sm text-bear">{error}</div>;
}

export function Toggle({ checked, onChange, label, hint }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string }) {
  return (
    <label className="flex min-h-10 cursor-pointer items-center justify-between gap-4 py-1">
      <span>
        <span className="text-sm">{label}</span>
        {hint && <span className="block text-xs text-dim">{hint}</span>}
      </span>
      <button type="button" role="switch" aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)}
        className={cx("relative h-6 w-11 shrink-0 rounded-full border transition-colors", checked ? "border-bull/50 bg-bull/40" : "border-line-strong bg-surface-2")}>
        <span className={cx("absolute top-0.5 h-4.5 w-4.5 rounded-full bg-fg transition-all", checked ? "left-5.5" : "left-0.5")} />
      </button>
    </label>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-muted">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-dim">{hint}</span>}
    </label>
  );
}

export const inputCls = "w-full min-h-9 rounded-md border border-line-strong bg-bg px-2.5 text-fg placeholder:text-dim focus:border-accent outline-none num";

export function Table({ children }: { children: ReactNode }) {
  return <div className="overflow-x-auto"><table className="num w-full border-collapse text-sm">{children}</table></div>;
}
export const th = "sticky top-0 z-10 bg-surface px-2.5 py-2 text-left text-[11px] font-semibold uppercase tracking-wider text-dim border-b border-line whitespace-nowrap";
export const td = "px-2.5 py-2 border-b border-line/60 whitespace-nowrap";

export function PageTitle({ title, sub, right }: { title: string; sub?: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {sub && <p className="mt-0.5 text-sm text-muted">{sub}</p>}
      </div>
      {right}
    </div>
  );
}

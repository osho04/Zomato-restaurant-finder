import { CircleAlert, Info, LoaderCircle, TriangleAlert } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

import { cn } from "@/lib/cn";

// ---------------------------------------------------------------- Chip

export function Chip({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border border-border bg-surface-raised px-3 py-1 text-label-md font-medium text-on-surface-secondary [overflow-wrap:anywhere]",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function ChipList({ items, label }: { items: string[]; label?: string }) {
  return (
    <ul className="flex flex-wrap items-center gap-2" aria-label={label}>
      {items.map((item) => (
        <li key={item}>
          <Chip>{item}</Chip>
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- NoticeBanner

const banner = {
  info: { icon: Info, box: "border-info/30 bg-info-tint", iconColor: "text-info" },
  warning: { icon: TriangleAlert, box: "border-warning/30 bg-warning-tint", iconColor: "text-warning" },
  error: { icon: CircleAlert, box: "border-error/30 bg-error-tint", iconColor: "text-error" },
} as const;

export function NoticeBanner({
  variant,
  children,
  action,
}: {
  variant: keyof typeof banner;
  children: ReactNode;
  action?: ReactNode;
}) {
  const { icon: Icon, box, iconColor } = banner[variant];
  return (
    <div
      role={variant === "error" ? "alert" : "status"}
      className={cn("flex items-start gap-3 rounded-md border p-4 text-on-surface", box)}
    >
      <Icon className={cn("mt-0.5 size-5 shrink-0", iconColor)} aria-hidden />
      <div className="flex min-w-0 flex-1 flex-col gap-2 text-body-md">{children}</div>
      {action}
    </div>
  );
}

// ---------------------------------------------------------------- Button

export function PrimaryButton({
  loading,
  children,
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { loading?: boolean }) {
  return (
    <button
      {...props}
      aria-busy={loading || undefined}
      className={cn(
        "inline-flex min-h-11 w-full cursor-pointer items-center justify-center gap-2 rounded-md bg-accent px-6 py-3 text-label-lg font-semibold text-on-accent shadow-sm shadow-shade transition-[background-color,transform,box-shadow] duration-150 ease-(--ease-state) hover:-translate-y-px hover:bg-accent-hover hover:shadow-md active:translate-y-0 active:scale-[0.98] focus-visible:outline-offset-2 disabled:pointer-events-none disabled:opacity-60",
        className,
      )}
    >
      {loading ? <LoaderCircle className="size-4.5 animate-spin" aria-hidden /> : null}
      {children}
    </button>
  );
}

export function SecondaryButton({
  children,
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className={cn(
        "inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-full border border-border bg-surface-raised px-4 py-1.5 text-label-md font-medium text-on-surface transition-[border-color,transform] duration-150 ease-(--ease-state) hover:-translate-y-px hover:border-border-strong active:translate-y-0 active:scale-[0.97] sm:min-h-9",
        className,
      )}
    >
      {children}
    </button>
  );
}

// ---------------------------------------------------------------- Skeleton

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("skeleton rounded-sm", className)} aria-hidden />;
}

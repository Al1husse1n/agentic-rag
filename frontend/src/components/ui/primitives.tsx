import * as TooltipPrimitive from '@radix-ui/react-tooltip';
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  Ref,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react';

function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ');
}

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'destructive';
export type ButtonSize = 'sm' | 'md';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

/**
 * Calm UI Button: fills, not strokes; rounded-xl default; zero shadow.
 */
export function Button({
  variant = 'primary',
  size = 'md',
  className,
  type = 'button',
  ...props
}: ButtonProps) {
  const variantClasses: Record<ButtonVariant, string> = {
    primary: 'bg-primary text-primary-foreground hover:opacity-92 disabled:opacity-45',
    secondary: 'bg-secondary text-secondary-foreground hover:bg-muted disabled:opacity-45',
    ghost: 'bg-transparent text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-45',
    destructive:
      'bg-destructive-solid text-destructive-solid-foreground hover:opacity-92 disabled:opacity-45',
  };

  const sizeClasses: Record<ButtonSize, string> = {
    sm: 'h-8 px-3 text-xs rounded-lg',
    md: 'h-10 px-4 text-sm rounded-xl',
  };

  return (
    <button
      type={type}
      className={cx(
        'inline-flex items-center justify-center gap-2 transition-colors cursor-pointer disabled:cursor-not-allowed focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring',
        variantClasses[variant],
        sizeClasses[size],
        className,
      )}
      {...props}
    />
  );
}

/**
 * Calm UI Input: solid fill separating from background, full-strength border, readable placeholder.
 */
export function Input({
  className,
  ref,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { ref?: Ref<HTMLInputElement> }) {
  return (
    <input
      ref={ref}
      className={cx(
        'w-full h-10 px-3.5 text-sm rounded-xl bg-input-bg text-foreground border border-input-border placeholder:text-placeholder transition-colors focus:outline-none focus:border-focus-ring disabled:opacity-55',
        className,
      )}
      {...props}
    />
  );
}

export function Textarea({ className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cx(
        'w-full px-3.5 py-2.5 text-sm rounded-xl bg-input-bg text-foreground border border-input-border placeholder:text-placeholder transition-colors focus:outline-none focus:border-focus-ring disabled:opacity-55 resize-y',
        className,
      )}
      {...props}
    />
  );
}

export function Select({ className, children, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cx(
        'h-10 px-3 text-sm rounded-xl bg-input-bg text-foreground border border-input-border transition-colors focus:outline-none focus:border-focus-ring disabled:opacity-55',
        className,
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export type BadgeTone = 'neutral' | 'success' | 'warning' | 'destructive';

export function Badge({
  tone = 'neutral',
  className,
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: ReactNode;
}) {
  const tones: Record<BadgeTone, string> = {
    neutral: 'bg-secondary text-secondary-foreground',
    success: 'bg-success text-success-foreground',
    warning: 'bg-warning text-warning-foreground',
    destructive: 'bg-destructive text-destructive-foreground',
  };

  return (
    <span
      className={cx(
        'inline-flex items-center gap-1.5 px-2.5 py-0.5 text-xs rounded-md',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/**
 * Calm UI BandedCard:
 * Outer tinted band (`bg-band`) holds the quiet sentence-case header row;
 * inner `bg-card` panel sits full-bleed beneath with concentric corners
 * (`calc(var(--radius-xl) - 5px)`).
 */
export function BandedCard({
  icon,
  title,
  actions,
  children,
  className,
}: {
  icon?: ReactNode;
  title: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={cx(
        'rounded-xl bg-band border border-border p-1',
        className,
      )}
    >
      <div className="flex items-center justify-between gap-3 px-3 py-2 text-xs text-band-foreground">
        <div className="flex items-center gap-2 min-w-0">
          {icon && <span className="shrink-0 text-muted-foreground">{icon}</span>}
          <span className="truncate">{title}</span>
        </div>
        {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
      </div>
      <div
        className="bg-card text-card-foreground border border-border overflow-hidden"
        style={{ borderRadius: 'calc(var(--radius-xl) - 5px)' }}
      >
        {children}
      </div>
    </section>
  );
}

/**
 * Calm UI Tooltip: portal-rendered via Radix, border + bg-popover, zero shadow.
 */
export function Tooltip({
  content,
  children,
}: {
  content: string;
  children: ReactNode;
}) {
  return (
    <TooltipPrimitive.Provider delayDuration={250}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            sideOffset={6}
            className="z-50 rounded-lg bg-popover text-popover-foreground border border-border px-2.5 py-1.5 text-xs max-w-xs"
          >
            {content}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}

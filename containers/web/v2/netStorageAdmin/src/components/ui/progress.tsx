import * as React from "react"
import { cn } from "cn"
import { Progress as ProgressPrimitive } from "radix-ui"

function Progress({
  className,
  value,
  max = 100,
  ...props
}: React.ComponentProps<typeof ProgressPrimitive.Root>) {
  const percent = typeof value === "number" && max > 0 ? Math.min(Math.max((value / max) * 100, 0), 100) : 0

  return (
    <ProgressPrimitive.Root
      data-slot="progress"
      className={cn(
        "relative flex h-1 w-full items-center overflow-x-hidden rounded-full bg-muted",
        className
      )}
      {...props}
      value={value}
      max={max}
    >
      <ProgressPrimitive.Indicator
        data-slot="progress-indicator"
        className="size-full flex-1 bg-primary transition-transform motion-reduce:transition-none"
        style={{ transform: `translateX(${percent - 100}%)` }}
      />
    </ProgressPrimitive.Root>
  )
}

export { Progress }

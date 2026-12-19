import type { ComponentProps } from "react"
import { Slot } from "@radix-ui/react-slot"
import { cva, type VariantProps } from "class-variance-authority"

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-1 text-xs font-semibold",
  { variants: { variant: {
      default: "bg-emerald-50 text-emerald-800",
      secondary: "bg-stone-100 text-stone-700",
      warning: "bg-orange-50 text-orange-900",
    } },
    defaultVariants: { variant: "default" },
  }
)

export function Badge({ asChild = false, variant, className, ...props }:
  ComponentProps<"span"> & VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Component = asChild ? Slot : "span"
  return <Component data-slot="badge" className={badgeVariants({ variant, className })} {...props} />
}

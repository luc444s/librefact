import { HTMLAttributes } from "react";
import { cn } from "./cn";

type AlertProps = HTMLAttributes<HTMLDivElement> & {
  title: string;
};

export function Alert({ title, children, className, ...props }: AlertProps) {
  return (
    <div
      className={cn(
        "rounded-md border border-warning/40 bg-warning/10 p-4 text-sm text-warning",
        className
      )}
      {...props}
    >
      <p className="mb-1 font-medium">{title}</p>
      <div className="text-warning/90">{children}</div>
    </div>
  );
}

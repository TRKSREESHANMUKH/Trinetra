import type { ButtonHTMLAttributes } from "react";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
};

export function Button({
  variant = "primary",
  className = "",
  children,
  ...props
}: ButtonProps) {
  const base =
    "inline-flex items-center justify-center rounded-lg px-4 py-2 text-sm font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50";

  const variants = {
    primary:
      "bg-white text-black hover:bg-gray-200 focus:ring-white",
    secondary:
      "bg-[#18212c] text-[#f3f6f8] border border-[#26313d] hover:bg-[#202b38] focus:ring-[#9aa7b4]",
    ghost:
      "bg-transparent text-[#9aa7b4] hover:bg-[#18212c] hover:text-[#f3f6f8] focus:ring-[#9aa7b4]",
    danger:
      "bg-[#ef4444] text-white hover:bg-[#dc2626] focus:ring-[#ef4444]",
  };

  return (
    <button
      className={`${base} ${variants[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}
import type { InputHTMLAttributes } from "react";

type InputProps = InputHTMLAttributes<HTMLInputElement>;

export function Input({
  className = "",
  ...props
}: InputProps) {
  return (
    <input
      className={`
        w-full rounded-lg
        border border-[#26313d]
        bg-[#121821]
        px-3 py-2
        text-sm text-[#f3f6f8]
        placeholder:text-[#64717f]
        outline-none
        transition-colors
        focus:border-[#9aa7b4]
        focus:ring-1
        focus:ring-[#9aa7b4]
        ${className}
      `}
      {...props}
    />
  );
}
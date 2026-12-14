import { AlertCircle, CheckCircle2, Compass, Info, Layers, Sparkles } from "lucide-react";

interface StatusBadgeProps {
  tone: "green" | "amber" | "blue" | "neutral";
  label: string;
  iconKind?: "check" | "attention" | "info" | "compound" | "question" | "compass";
}

const TONE_CLASSES: Record<StatusBadgeProps["tone"], string> = {
  green: "bg-[#EBF8E8] text-deep border-[#B9E9B0]",
  amber: "bg-[#FEF6E6] text-[#7A4F0B] border-[#F0D39A]",
  blue: "bg-[#EBF3FA] text-[#1D4E89] border-[#BDD7F0]",
  neutral: "bg-paper text-ink border-line",
};

export function StatusBadge({ tone, label, iconKind = "info" }: StatusBadgeProps) {
  const Icon =
    iconKind === "check"
      ? CheckCircle2
      : iconKind === "attention"
        ? AlertCircle
        : iconKind === "compound"
          ? Layers
          : iconKind === "question"
            ? Sparkles
            : iconKind === "compass"
              ? Compass
              : Info;

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${TONE_CLASSES[tone]}`}
    >
      <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

import { cx } from "@/lib/cx";

/** Generated typographic cover used until a designed cover image is uploaded. */
export function Cover({ title, color, workspace, coverUrl, className, size = "md" }:
  { title: string; color: string; workspace?: string; coverUrl?: string | null; className?: string; size?: "sm" | "md" | "lg" }) {
  if (coverUrl) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={coverUrl} alt={`${title} cover`} className={cx("aspect-[4/5] w-full rounded-lg object-cover", className)} />;
  }
  const t = { sm: "text-sm", md: "text-lg", lg: "text-3xl" }[size];
  return (
    <div className={cx("relative flex aspect-[4/5] w-full flex-col justify-between overflow-hidden rounded-lg p-5 text-white", className)}
      style={{ background: `linear-gradient(150deg, ${color} 0%, #0b1220 120%)` }} aria-label={`${title} cover`}>
      <div className="absolute -right-10 -top-10 h-40 w-40 rounded-full border border-white/15" />
      <div className="absolute -right-4 top-16 h-24 w-24 rounded-full border border-white/10" />
      <span className="text-[10px] font-semibold uppercase tracking-[0.2em] text-white/70">{(workspace || "").replace(/_/g, " ")}</span>
      <div>
        <p className={cx("font-display font-semibold leading-tight", t)}>{title}</p>
        <div className="mt-3 h-0.5 w-10 bg-white/70" />
        <p className="mt-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-white/70">Nexora</p>
      </div>
    </div>
  );
}

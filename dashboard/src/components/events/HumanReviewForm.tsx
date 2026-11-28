import type { HumanReview } from "../../types/event";
import { Satellite, ShieldCheck, Clock3, BellRing } from "lucide-react";

interface HumanReviewFormProps {
  existingReviews?: HumanReview[];
  onSubmitReview?: (review: HumanReview) => Promise<void>;
  isSubmitting?: boolean;
}

export function HumanReviewForm({
  existingReviews = [],
  isSubmitting = false,
}: HumanReviewFormProps) {
  const latestReview = existingReviews[0];

  return (
    <div className="rounded-xl border border-emerald-500/30 bg-[#121821] p-5 shadow-lg space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <Satellite size={16} className="text-emerald-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              INSAT Monitoring Feed
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            Geostationary weather and hotspot monitoring for sustained thermal confirmation.
          </p>
        </div>

        <span className="rounded bg-emerald-500/10 px-2.5 py-1 text-[10px] font-bold text-emerald-400 border border-emerald-500/30">
          Live Feed Active
        </span>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            <Clock3 size={11} className="text-cyan-400" />
            <span>Last Refresh</span>
          </div>
          <div className="mt-2 text-lg font-black text-[#f3f6f8]">08:42 UTC</div>
        </div>
        <div className="rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3">
          <div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            <ShieldCheck size={11} className="text-emerald-400" />
            <span>Cloud Cover</span>
          </div>
          <div className="mt-2 text-lg font-black text-[#f3f6f8]">12%</div>
        </div>
      </div>

      <div className="rounded-lg border border-[#26313d] bg-[#0b0f14]/60 p-3.5 text-xs text-[#d8dee4]">
        <div className="flex items-center gap-2 text-[#f3f6f8] font-bold uppercase tracking-wider text-[10px]">
          <BellRing size={12} className="text-amber-400" />
          <span>Monitoring note</span>
        </div>
        <p className="mt-2 leading-relaxed text-[#9aa7b4]">
          Persistent thermal signature remains within the industrial corridor. Continue observing the hotspot and maintain a short-interval watch until the next confirmatory pass.
        </p>
      </div>

      <button
        type="button"
        disabled={isSubmitting}
        className="w-full rounded-lg bg-emerald-600 hover:bg-emerald-500 px-4 py-2.5 text-xs font-bold text-white transition shadow-lg shadow-emerald-600/20 disabled:opacity-50"
      >
        Monitor Hotspot
      </button>

      {latestReview && (
        <div className="border-t border-[#26313d] pt-3">
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">Latest validation</div>
          <div className="mt-2 rounded-lg border border-[#26313d] bg-[#0b0f14]/60 p-2.5 text-xs text-[#d8dee4]">
            <div className="font-bold text-emerald-400">{latestReview.decision}</div>
            <div className="mt-1 text-[#9aa7b4]">{latestReview.reviewer} · {latestReview.role}</div>
          </div>
        </div>
      )}
    </div>
  );
}

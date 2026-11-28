import { useState } from "react";
import { Modal } from "../common/Modal";
import type { ThermalAlert } from "../../types/alert";
import { useAuth } from "../../features/authentication/AuthContext";
import { ShieldCheck } from "lucide-react";

interface AcknowledgeModalProps {
  alert: ThermalAlert | null;
  isOpen: boolean;
  onClose: () => void;
  onConfirmAcknowledge: (alertId: string, notes: string) => Promise<void>;
}

export function AcknowledgeModal({
  alert,
  isOpen,
  onClose,
  onConfirmAcknowledge,
}: AcknowledgeModalProps) {
  const { user } = useAuth();
  const [notes, setNotes] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  if (!alert) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    try {
      await onConfirmAcknowledge(alert.id, notes);
      setNotes("");
      onClose();
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`Acknowledge Alert ${alert.id}`}
      description={`Operational confirmation for ${alert.facilityName} (${alert.district}, ${alert.state})`}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="rounded-lg border border-[#26313d] bg-[#0b0f14] p-3 text-xs space-y-1">
          <div className="text-[#9aa7b4]">
            Confirming Officer: <strong className="text-[#f3f6f8]">{user?.name}</strong>
          </div>
          <div className="text-[#9aa7b4]">
            Operational Role: <strong className="text-cyan-400">{user?.role} Command</strong>
          </div>
          <div className="text-[#9aa7b4]">
            Observed FRP Radiance: <strong className="text-orange-400">{alert.frp} MW</strong>
          </div>
        </div>

        <div>
          <label className="block text-xs font-semibold text-[#9aa7b4] mb-1.5">
            Officer Action Notes / Initial Verification
          </label>
          <textarea
            rows={3}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="E.g., Contacted plant control room; unit-4 flare procedure confirmed under inspection."
            className="w-full rounded-lg border border-[#26313d] bg-[#0b0f14] p-3 text-xs text-[#f3f6f8] placeholder:text-[#64717f] outline-none focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
          />
        </div>

        <div className="flex items-center justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-2 rounded-lg border border-[#26313d] text-xs font-semibold text-[#9aa7b4] hover:bg-[#18212c] hover:text-[#f3f6f8]"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting}
            className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-bold text-white transition disabled:opacity-50"
          >
            <ShieldCheck size={14} />
            <span>{isSubmitting ? "Submitting..." : "Confirm Acknowledgment"}</span>
          </button>
        </div>
      </form>
    </Modal>
  );
}

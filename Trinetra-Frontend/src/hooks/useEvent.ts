import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { getEventById, submitHumanReview } from "../api/events";
import type { HumanReview } from "../types/event";

export function useEvent(eventId: string) {
  const queryClient = useQueryClient();

  const eventQuery = useQuery({
    queryKey: ["event-detail", eventId],
    queryFn: () => getEventById(eventId),
    enabled: !!eventId,
  });

  const reviewMutation = useMutation({
    mutationFn: (review: HumanReview) => submitHumanReview(eventId, review),
    onSuccess: (updatedData) => {
      queryClient.setQueryData(["event-detail", eventId], updatedData);
    },
  });

  return {
    event: eventQuery.data ?? null,
    isLoading: eventQuery.isLoading,
    error: eventQuery.error,
    refetch: eventQuery.refetch,
    submitReview: reviewMutation.mutateAsync,
    isSubmittingReview: reviewMutation.isPending,
  };
}

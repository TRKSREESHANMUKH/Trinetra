import { useQuery } from "@tanstack/react-query";
import { getLiveMapEvents, getFacilities, type LiveMapFilters } from "../api/livemap";

export function useMapData(filters?: LiveMapFilters) {
  const eventsQuery = useQuery({
    queryKey: ["livemap-events", filters],
    queryFn: () => getLiveMapEvents(filters),
  });

  const facilitiesQuery = useQuery({
    queryKey: ["facilities"],
    queryFn: getFacilities,
  });

  return {
    events: eventsQuery.data ?? [],
    isLoadingEvents: eventsQuery.isLoading,
    facilities: facilitiesQuery.data ?? [],
    isLoadingFacilities: facilitiesQuery.isLoading,
    error: eventsQuery.error || facilitiesQuery.error,
    refetch: () => {
      eventsQuery.refetch();
      facilitiesQuery.refetch();
    },
  };
}

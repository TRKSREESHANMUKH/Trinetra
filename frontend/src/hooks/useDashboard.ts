import { useQuery } from "@tanstack/react-query";
import {
  getDashboardKPISummary,
  getThermalActivityTrend,
  getRiskTrend,
  getClassificationDistribution,
} from "../api/dashboard";

export function useDashboard(scope: string = "Telangana", timeRange: string = "24h") {
  const kpiQuery = useQuery({
    queryKey: ["dashboard-kpi", scope],
    queryFn: () => getDashboardKPISummary(scope),
  });

  const activityQuery = useQuery({
    queryKey: ["dashboard-activity", timeRange],
    queryFn: () => getThermalActivityTrend(timeRange),
  });

  const riskTrendQuery = useQuery({
    queryKey: ["dashboard-risk-trend"],
    queryFn: getRiskTrend,
  });

  const classificationQuery = useQuery({
    queryKey: ["dashboard-classification"],
    queryFn: getClassificationDistribution,
  });

  return {
    kpi: kpiQuery.data,
    isLoadingKpi: kpiQuery.isLoading,
    activityTrend: activityQuery.data ?? [],
    isLoadingActivity: activityQuery.isLoading,
    riskTrend: riskTrendQuery.data ?? [],
    isLoadingRisk: riskTrendQuery.isLoading,
    classificationDistribution: classificationQuery.data ?? [],
    isLoadingClassification: classificationQuery.isLoading,
    isLoading:
      kpiQuery.isLoading ||
      activityQuery.isLoading ||
      riskTrendQuery.isLoading ||
      classificationQuery.isLoading,
    refetchAll: () => {
      kpiQuery.refetch();
      activityQuery.refetch();
      riskTrendQuery.refetch();
      classificationQuery.refetch();
    },
  };
}

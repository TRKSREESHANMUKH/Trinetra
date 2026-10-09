import { createBrowserRouter, Navigate } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { ProtectedRoute } from "../features/authentication/ProtectedRoute";
import { LoginPage } from "../pages/LoginPage";
import { LiveMapPage } from "../pages/LiveMap";
import { DashboardPage } from "../pages/DashboardPage";
import { AlertsPage } from "../pages/AlertsPage";
import { EventAnalysisPage } from "../pages/EventAnalysis";

export const router = createBrowserRouter([
  {
    path: "/login",
    element: <LoginPage />,
  },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <AppShell />,
        children: [
          {
            path: "/",
            element: <Navigate to="/map" replace />,
          },
          {
            path: "/map",
            element: <LiveMapPage />,
          },
          {
            path: "/dashboard",
            element: <DashboardPage />,
          },
          {
            path: "/alerts",
            element: <AlertsPage />,
          },
          {
            path: "/events/:eventId",
            element: <EventAnalysisPage />,
          },
        ],
      },
    ],
  },
  {
    path: "*",
    element: <Navigate to="/map" replace />,
  },
]);

import { createBrowserRouter, Navigate } from "react-router";
import { AppShell } from "@/components/shell/AppShell";
import type { RouteHandle } from "@/components/shell/Header";
import { LoginPage } from "@/features/auth/LoginPage";
import { ForgotPasswordPage, ResetPasswordPage } from "@/features/auth/PasswordPages";
import { SignUpPage } from "@/features/auth/SignUpPage";
import { VerifyEmailPage } from "@/features/auth/VerifyEmailPage";
import { ApplicationsPage } from "@/features/applications/ApplicationsPage";
import { DiscoverPage } from "@/features/discover/DiscoverPage";
import { OverviewPage } from "@/features/overview/OverviewPage";
import { AutomationPage } from "@/features/automation/AutomationPage";
import { RunDetailPage } from "@/features/automation/RunDetailPage";
import { CompaniesPage } from "@/features/companies/CompaniesPage";
import { CompanyDetailPage } from "@/features/companies/CompanyDetailPage";
import { ResumeStudioPage } from "@/features/resumes/ResumeStudioPage";
import { SettingsPage } from "@/features/settings/SettingsPage";

const handle = (crumbs: RouteHandle["crumbs"]): RouteHandle => ({ crumbs });

export const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  { path: "/signup", element: <SignUpPage /> },
  { path: "/verify-email", element: <VerifyEmailPage /> },
  { path: "/forgot-password", element: <ForgotPasswordPage /> },
  { path: "/reset-password", element: <ResetPasswordPage /> },
  {
    element: <AppShell />,
    children: [
      { index: true, element: <OverviewPage />, handle: handle(() => [{ title: "Overview" }]) },
      { path: "jobs", element: <DiscoverPage />, handle: handle(() => [{ title: "Discover jobs" }]) },
      { path: "jobs/:jobId", element: <DiscoverPage />, handle: handle(() => [{ title: "Discover jobs" }]) },
      { path: "applications", element: <ApplicationsPage />, handle: handle(() => [{ title: "Applications" }]) },
      { path: "applications/inbox", element: <ApplicationsPage />, handle: handle(() => [{ title: "Applications", to: "/applications" }, { title: "Email updates" }]) },
      { path: "automation", element: <AutomationPage />, handle: handle(() => [{ title: "Automation" }]) },
      { path: "automation/runs", element: <AutomationPage />, handle: handle(() => [{ title: "Automation", to: "/automation" }, { title: "Run history" }]) },
      { path: "automation/sources", element: <AutomationPage />, handle: handle(() => [{ title: "Automation", to: "/automation" }, { title: "Sources" }]) },
      {
        path: "automation/runs/:runId",
        element: <RunDetailPage />,
        handle: handle(() => [{ title: "Automation", to: "/automation" }, { title: "Run history", to: "/automation/runs" }, { title: "Run" }]),
      },
      { path: "resumes", element: <ResumeStudioPage />, handle: handle(() => [{ title: "Resume Studio" }]) },
      { path: "companies", element: <CompaniesPage />, handle: handle(() => [{ title: "Companies" }]) },
      { path: "companies/:id", element: <CompanyDetailPage />, handle: handle(() => [{ title: "Companies", to: "/companies" }, { title: "Company" }]) },
      { path: "settings/:section?", element: <SettingsPage />, handle: handle(() => [{ title: "Settings" }]) },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);

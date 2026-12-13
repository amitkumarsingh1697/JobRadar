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
import { ProfilePage } from "@/features/profile/ProfilePage";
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
      { index: true, element: <OverviewPage />, handle: handle(() => [{ title: "Home" }]) },
      { path: "jobs", element: <DiscoverPage />, handle: handle(() => [{ title: "Jobs" }]) },
      { path: "jobs/:jobId", element: <DiscoverPage />, handle: handle(() => [{ title: "Jobs" }]) },
      { path: "applications", element: <ApplicationsPage />, handle: handle(() => [{ title: "Applications" }]) },
      { path: "applications/inbox", element: <ApplicationsPage />, handle: handle(() => [{ title: "Applications", to: "/applications" }, { title: "Email updates" }]) },
      { path: "automation", element: <AutomationPage />, handle: handle(() => [{ title: "Operations" }]) },
      { path: "automation/runs", element: <AutomationPage />, handle: handle(() => [{ title: "Operations", to: "/automation" }, { title: "Run history" }]) },
      { path: "automation/sources", element: <AutomationPage />, handle: handle(() => [{ title: "Operations", to: "/automation" }, { title: "Sources" }]) },
      { path: "automation/health", element: <AutomationPage />, handle: handle(() => [{ title: "Operations", to: "/automation" }, { title: "Health" }]) },
      { path: "automation/review", element: <AutomationPage />, handle: handle(() => [{ title: "Operations", to: "/automation" }, { title: "Review" }]) },
      {
        path: "automation/runs/:runId",
        element: <RunDetailPage />,
        handle: handle(() => [{ title: "Operations", to: "/automation" }, { title: "Run history", to: "/automation/runs" }, { title: "Run" }]),
      },
      { path: "profile", element: <ProfilePage />, handle: handle(() => [{ title: "Profile" }]) },
      { path: "resumes", element: <ResumeStudioPage />, handle: handle(() => [{ title: "Profile", to: "/profile" }, { title: "Tailored documents" }]) },
      { path: "companies", element: <CompaniesPage />, handle: handle(() => [{ title: "Companies" }]) },
      { path: "companies/:id", element: <CompanyDetailPage />, handle: handle(() => [{ title: "Companies", to: "/companies" }, { title: "Company" }]) },
      { path: "settings/:section?", element: <SettingsPage />, handle: handle(() => [{ title: "Settings" }]) },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);

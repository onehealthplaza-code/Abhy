"use client";
import { SecurityPanel } from "@/components/SecurityPanel";
import { PageHeader } from "@/components/ui";

export default function AdminSecurity() {
  return (
    <>
      <PageHeader title="My security" subtitle="Two-factor authentication and password for your staff account." />
      <SecurityPanel />
    </>
  );
}

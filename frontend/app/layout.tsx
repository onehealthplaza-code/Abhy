import type { Metadata } from "next";
import "./globals.css";
import { SessionProvider } from "@/lib/session";

export const metadata: Metadata = {
  title: { default: "NEXORA AI — Original digital products", template: "%s · NEXORA AI" },
  description: "Professional ebooks, toolkits, financial templates, research and courses, created by NEXORA AI and delivered instantly.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body><SessionProvider>{children}</SessionProvider></body>
    </html>
  );
}
